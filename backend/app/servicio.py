"""
El corazón del backend: conexión con el BITalino, las fases del protocolo de la Ver 4.6
(reposo → MVC opcional → grabación), las alertas y las pausas.

Cada fase corre en su propio hilo (las lecturas del BITalino bloquean) y publica lo que
pasa por el Hub (WebSocket). Un hilo "vigía" revisa cada segundo:
  - si terminó una pausa o un "posponer" → rearma la alerta;
  - con el BITalino en reposo, le pide la versión cada LATIDO_S (latido de conexión);
  - si se perdió la conexión y la reconexión automática está activa → reintenta.
"""

from __future__ import annotations

import csv
import json
import logging
import math
import statistics
import threading
import time
import traceback
from collections import deque
from datetime import datetime
from pathlib import Path

from . import grabaciones as g
from . import motor as m
from .descansos import NOMBRE_DESCANSO_FATIGA, ORIGEN_FATIGA, ORIGEN_MANUAL, Descansos, RelojUso
from .dispositivo import BITalinoSimulado, BitalinoConLimite, listar_puertos
from .hub import limpiar
from .parametros import VERSION_MOTOR, AlmacenConfig

log = logging.getLogger("rsi")

INACTIVO, REPOSO, MVC, GRABANDO = "inactivo", "reposo", "mvc", "grabando"
ESPERA_REINTENTO_INICIAL_S = 2
ESPERA_REINTENTO_MAX_S = 30


class Conflicto(Exception):
    """La acción no se puede hacer ahora (p. ej. ya hay una medición en curso)."""


class Detenido(Exception):
    pass


class Servicio:
    def __init__(self, carpeta_datos: Path, hub):
        self.carpeta = Path(carpeta_datos)
        self.carpeta.mkdir(parents=True, exist_ok=True)
        self.carpeta_grab = self.carpeta / "grabaciones"
        self.carpeta_grab.mkdir(exist_ok=True)
        self.hub = hub
        self.config = AlmacenConfig(self.carpeta)
        self.descansos = Descansos(self.carpeta)
        self.uso = RelojUso(self.carpeta)

        # --- conexión ---
        self.dispositivo = None
        self.con = {"estado": "desconectado", "puerto": None, "version": None, "simulado": False,
                    "mensaje": "Sin conectar", "ultimo_latido": None, "conectado_desde": None,
                    "intento": 0, "proximo_intento": None, "probando": None}
        self._usuario_desconecto = False
        self._hilo_conexion: threading.Thread | None = None
        self._cancelar_conexion = threading.Event()
        self._candado_disp = threading.RLock()
        self._ultimo_puerto_ok = None

        # --- fases ---
        self.fase = INACTIVO
        self.fase_detalle: dict = {}
        self._candado_fase = threading.Lock()
        self._detener = threading.Event()
        self.reposo = None
        self.reposo_info = None
        self.mvc_rms = None
        self.mvc_info = None
        self.grab: dict | None = None
        self._candado_grab = threading.Lock()
        self._motor: m.MotorFatiga | None = None
        self._n_total = None
        self.crudo = deque(maxlen=30_000)

        self._apagando = threading.Event()
        threading.Thread(target=self._vigia, name="vigia", daemon=True).start()

    # ================================================================== utilidades

    def p(self):
        return self.config.parametros()

    def aviso(self, texto, nivel="info"):
        log.info("%s: %s", nivel, texto)
        self.hub.publicar("aviso", {"nivel": nivel, "texto": texto, "hora": time.time()})

    def _pub_con(self):
        self.hub.publicar("conexion", self.con)

    def _pub_fase(self, detalle=None):
        if detalle is not None:
            self.fase_detalle = detalle
        self.hub.publicar("fase", {"fase": self.fase, "detalle": self.fase_detalle})

    def _pub_descanso(self):
        self.hub.publicar("descanso", self.descansos.estado())

    def estado(self):
        """Todo lo que una pestaña nueva necesita para dibujarse."""
        with self._candado_grab:
            grab = self._grab_publico(con_filas=True)
        p = self.p()
        crudo = list(self.crudo)[-int(p.RAW_WINDOW_S * p.FS):]
        return limpiar({
            "version_motor": VERSION_MOTOR,
            "conexion": self.con,
            "fase": {"fase": self.fase, "detalle": self.fase_detalle},
            "reposo": self.reposo_info,
            "mvc": self.mvc_info,
            "grabacion": grab,
            "crudo": {"t": [c[0] for c in crudo], "v": [c[1] for c in crudo]},
            "descanso": self.descansos.estado(),
            "uso": self.uso.estado(),
            "config": self.config.valores,
        })

    def _grab_publico(self, con_filas=False):
        if not self.grab:
            return None
        g_ = self.grab
        salida = {k: g_[k] for k in ("prefijo", "archivos", "duracion_s", "n", "n_total", "perdidas", "lentos",
                                     "inicio", "terminada", "resumen", "simulado", "fs", "interrumpida")}
        salida["motor"] = self._motor.instantanea() if self._motor else None
        salida["n_filas"] = len(g_["filas"])
        if con_filas:
            salida["filas"] = g_["filas"]
        return salida

    # ================================================================== conexión

    def conectar(self, puerto=None, manual=True):
        if self.fase != INACTIVO:
            raise Conflicto("Detén la medición en curso antes de reconectar.")
        self._usuario_desconecto = False
        self._cancelar_hilo_conexion()
        self._cerrar_dispositivo()
        self._cancelar_conexion = threading.Event()
        self._hilo_conexion = threading.Thread(
            target=self._conectar_hilo, args=(puerto, manual, self._cancelar_conexion), name="conexion", daemon=True)
        self._hilo_conexion.start()

    def desconectar(self):
        if self.fase != INACTIVO:
            self.detener()
            self._esperar_fase(5)
        self._usuario_desconecto = True
        self._cancelar_hilo_conexion()
        self._cerrar_dispositivo()
        self.con.update(estado="desconectado", mensaje="Desconectado por el usuario", ultimo_latido=None,
                        conectado_desde=None, proximo_intento=None, probando=None, intento=0)
        self._pub_con()

    def _cancelar_hilo_conexion(self):
        self._cancelar_conexion.set()
        if self._hilo_conexion and self._hilo_conexion.is_alive():
            self._hilo_conexion.join(1.5)

    def _cerrar_dispositivo(self):
        disp, self.dispositivo = self.dispositivo, None
        if disp is not None:
            try:
                disp.close()
            except Exception:
                pass

    def _candidatos(self, puerto):
        if puerto:
            return [puerto]
        p = self.p()
        lista = []
        for c in [self._ultimo_puerto_ok, p.PUERTO, *[x["puerto"] for x in listar_puertos() if x["bitalino"]]]:
            if c and c not in lista:
                lista.append(c)
        return lista

    def _conectar_hilo(self, puerto, manual, cancelar):
        p = self.p()
        if p.USAR_SIMULADOR:
            self.dispositivo = BITalinoSimulado(tiempo_real=p.SIMULADOR_TIEMPO_REAL)
            ahora = time.time()
            self.con.update(estado="conectado", puerto="simulador", version=self.dispositivo.version(),
                            simulado=True, mensaje="Simulador listo (los resultados no validan hardware)",
                            ultimo_latido=ahora, conectado_desde=ahora, intento=0, proximo_intento=None,
                            probando=None)
            self._pub_con()
            return
        candidatos = self._candidatos(puerto)
        self.con.update(estado="conectando", simulado=False, version=None, probando=None,
                        mensaje="Buscando el BITalino…", proximo_intento=None)
        self._pub_con()
        errores = []
        for cand in candidatos:
            if cancelar.is_set():
                return
            self.con.update(probando=cand, mensaje=f"Probando {cand}…")
            self._pub_con()
            try:
                disp = BitalinoConLimite(cand, p.TIMEOUT_CONEXION_S, cancelar)
            except InterruptedError:
                return
            except Exception as error:  # noqa: BLE001
                errores.append(f"{cand}: {error or type(error).__name__}")
                continue
            if cancelar.is_set():
                disp.close()
                return
            self.dispositivo = disp
            self._ultimo_puerto_ok = cand
            ahora = time.time()
            self.con.update(estado="conectado", puerto=cand, version=disp.texto_version, simulado=False,
                            mensaje=f"Conectado en {cand}", ultimo_latido=ahora, conectado_desde=ahora,
                            intento=0, proximo_intento=None, probando=None)
            self._pub_con()
            if cand != p.PUERTO:
                self.config.actualizar({"PUERTO": cand})
                self.hub.publicar("config", self.config.valores)
            self.aviso(f"BITalino conectado en {cand}", "ok")
            return
        motivo = "; ".join(errores) if errores else "no se encontró ningún puerto del BITalino"
        intento = self.con["intento"] + 1
        espera = min(ESPERA_REINTENTO_INICIAL_S * 2 ** (intento - 1), ESPERA_REINTENTO_MAX_S)
        auto = p.RECONEXION_AUTOMATICA and not self._usuario_desconecto
        self.con.update(estado="sin_conexion", probando=None, intento=intento,
                        mensaje=f"No se pudo conectar ({motivo})",
                        proximo_intento=(time.time() + espera) if auto else None)
        self._pub_con()

    def _conexion_perdida(self, error):
        self._cerrar_dispositivo()
        p = self.p()
        auto = p.RECONEXION_AUTOMATICA and not self._usuario_desconecto
        self.con.update(estado="perdido", mensaje=f"Se perdió la conexión: {error}", intento=0,
                        proximo_intento=(time.time() + ESPERA_REINTENTO_INICIAL_S) if auto else None,
                        conectado_desde=None)
        self._pub_con()
        self.aviso("Se perdió la conexión con el BITalino" + (". Reintentando…" if auto else "."), "error")

    # ================================================================== vigía

    def _vigia(self):
        while not self._apagando.wait(1.0):
            try:
                self._revisar_descanso()
                self._revisar_conexion()
                self.hub.publicar("uso", self.uso.estado())
            except Exception:  # noqa: BLE001
                log.exception("vigía")

    def _revisar_descanso(self):
        d = self.descansos
        if d.actual and d.restante_s() <= 0:
            registro = d.terminar(completado=True)
            self._fin_pausa()
            self.aviso(f"Terminó «{registro['nombre']}». Volvemos a vigilar la fatiga.", "ok")
            self._pub_descanso()
        if d.pospuesto_hasta and time.time() >= d.pospuesto_hasta:
            d.pospuesto_hasta = None
            self._fin_pausa()
            self._pub_descanso()

    def _revisar_conexion(self):
        c = self.con
        p = self.p()
        ahora = time.time()
        if c["estado"] == "conectado" and self.dispositivo is not None:
            if self.dispositivo.simulado:
                c["ultimo_latido"] = ahora
                self._pub_con()
            elif self.fase == INACTIVO and ahora - (c["ultimo_latido"] or 0) >= p.LATIDO_S:
                if self._candado_disp.acquire(blocking=False):
                    try:
                        if self.fase == INACTIVO and self.dispositivo is not None:
                            c["version"] = self.dispositivo.version()
                            c["ultimo_latido"] = time.time()
                            self._pub_con()
                    except Exception as error:  # noqa: BLE001
                        self._conexion_perdida(error)
                    finally:
                        self._candado_disp.release()
        elif (c["estado"] in ("perdido", "sin_conexion") and c["proximo_intento"]
              and ahora >= c["proximo_intento"] and not self._usuario_desconecto
              and not (self._hilo_conexion and self._hilo_conexion.is_alive())):
            try:
                self.conectar(manual=False)
            except Conflicto:
                pass

    # ================================================================== fases

    def _iniciar_fase(self, nombre, objetivo, *args):
        with self._candado_fase:
            if self.fase != INACTIVO:
                raise Conflicto("Ya hay una medición en curso.")
            if self.con["estado"] != "conectado" or self.dispositivo is None:
                raise Conflicto("Primero conecta el BITalino (o activa el simulador).")
            self._detener.clear()
            self.fase = nombre
            self.fase_detalle = {}
        self._pub_fase()
        threading.Thread(target=self._envolver_fase, args=(objetivo, *args), name=nombre, daemon=True).start()

    def _envolver_fase(self, objetivo, *args):
        try:
            with self._candado_disp:
                objetivo(*args)
        except Detenido:
            pass
        except ConnectionError as error:
            self._conexion_perdida(error)
        except Exception as error:  # noqa: BLE001
            log.error("Error en la fase %s:\n%s", self.fase, traceback.format_exc())
            if self.dispositivo is not None and not self.dispositivo.simulado:
                self._conexion_perdida(error)
            else:
                self.aviso(f"La medición se detuvo por un error: {error}", "error")
        finally:
            self.fase = INACTIVO
            self.fase_detalle = {}
            self._pub_fase()

    def detener(self):
        self._detener.set()

    def _esperar_fase(self, limite_s):
        fin = time.time() + limite_s
        while self.fase != INACTIVO and time.time() < fin:
            time.sleep(0.05)

    def _dormir(self, segundos):
        if self._detener.wait(segundos):
            raise Detenido()

    def _leer(self, disp, n):
        if self._detener.is_set():
            raise Detenido()
        try:
            tramas = disp.read(n)
        except Exception as error:  # noqa: BLE001
            if self._detener.is_set():
                raise Detenido() from error
            raise ConnectionError(error or type(error).__name__) from error
        self.con["ultimo_latido"] = time.time()
        return tramas

    def _empezar(self, disp, p):
        try:
            disp.start(p.FS, [p.CANAL])
        except Exception as error:  # noqa: BLE001
            raise ConnectionError(error or type(error).__name__) from error

    def _parar(self, disp):
        try:
            disp.stop()
        except Exception:
            pass

    def _publicar_crudo(self, t0, fs, valores):
        for i, v in enumerate(valores):
            self.crudo.append((round(t0 + i / fs, 4), v))
        self.hub.publicar("crudo", {"t0": t0, "fs": fs, "v": valores})

    # ------------------------------------------------------------------ 8) reposo

    def iniciar_reposo(self):
        self._iniciar_fase(REPOSO, self._fase_reposo)

    def _fase_reposo(self):
        p = self.p()
        disp, fs = self.dispositivo, p.FS
        if disp.simulado:
            disp.perfil = "reposo"
        total = int(round(p.REST_CHECK_S * fs))
        datos = []
        self.crudo.clear()
        proc = m.ProcesadorEMG(fs, p)
        self._pub_fase({"total_s": p.REST_CHECK_S, "transcurrido_s": 0, "rms": None})
        self._empezar(disp, p)
        try:
            restantes = total
            while restantes > 0:
                tramas = self._leer(disp, min(p.N, restantes))
                valores = [int(tr[5]) for tr in tramas]
                t0 = len(datos) / fs
                datos.extend(valores)
                restantes -= len(tramas)
                rms = proc.procesar(valores)[0] if len(valores) >= 64 else None
                self._publicar_crudo(t0, fs, valores)
                self._pub_fase({"total_s": p.REST_CHECK_S, "transcurrido_s": len(datos) / fs,
                                "rms": rms if t0 >= p.SETTLING_S else None})
        finally:
            self._parar(disp)
        self.reposo = m.calibrar_reposo(datos, fs, p)
        r = self.reposo
        cal = r["calidad"]
        self.reposo_info = limpiar({
            "ok": r["ok"], "motivos": r["motivos"], "mediana": r["mediana"], "sd": r["sd"],
            "mediana_uv": r["mediana"] * p.ADC_A_UV if r["mediana"] is not None else None,
            "razon_max_min": r["razon_max_min"], "umbral": r["umbral"], "fraccion_red": r["fraccion_red"],
            "clipped": cal["clipped"], "clipped_pct": cal["clipped_pct"],
            "lineas": [{"hz": hz, "rms": cal["line_rms"][hz]} for hz in p.MAINS_NOTCH_HZ],
            "hora": time.time(), "simulado": disp.simulado,
        })
        self.hub.publicar("reposo", self.reposo_info)
        self.aviso("Reposo PASS: umbral de actividad listo." if r["ok"]
                   else "Reposo WARN: " + "; ".join(r["motivos"]) + ". El índice de fatiga quedará suprimido.",
                   "ok" if r["ok"] else "advertencia")

    def borrar_reposo(self):
        self.reposo = None
        self.reposo_info = None
        self.hub.publicar("reposo", None)

    # ------------------------------------------------------------------ 9) MVC

    def iniciar_mvc(self):
        self._iniciar_fase(MVC, self._fase_mvc)

    def _fase_mvc(self):
        p = self.p()
        disp, fs = self.dispositivo, p.FS
        if disp.simulado:
            disp.perfil = "mvc"
        esperar = (not disp.simulado) or p.SIMULADOR_TIEMPO_REAL
        mejores = []
        self.crudo.clear()
        t_global = 0.0
        for ensayo in range(1, p.MVC_TRIALS + 1):
            for s in range(int(p.MVC_COUNTDOWN_S), 0, -1):
                self._pub_fase({"ensayo": ensayo, "ensayos": p.MVC_TRIALS, "etapa": "cuenta", "restante_s": s,
                                "mejores": mejores})
                self._dormir(1 if esperar else 0)
            self._pub_fase({"ensayo": ensayo, "ensayos": p.MVC_TRIALS, "etapa": "contraer",
                            "restante_s": p.MVC_S, "mejores": mejores, "rms": None})
            datos = []
            total = int(round(p.MVC_S * fs))
            proc_vivo = m.ProcesadorEMG(fs, p)
            self._empezar(disp, p)
            try:
                while len(datos) < total:
                    tramas = self._leer(disp, min(p.N, total - len(datos)))
                    valores = [int(tr[5]) for tr in tramas]
                    self._publicar_crudo(t_global + len(datos) / fs, fs, valores)
                    datos.extend(valores)
                    rms = proc_vivo.procesar(valores)[0] if len(valores) >= 64 else None
                    self._pub_fase({"ensayo": ensayo, "ensayos": p.MVC_TRIALS, "etapa": "contraer",
                                    "restante_s": (total - len(datos)) / fs, "mejores": mejores, "rms": rms})
            finally:
                self._parar(disp)
            t_global += len(datos) / fs
            proc = m.ProcesadorEMG(fs, p)
            valores_rms = []
            for inicio in range(0, len(datos) - 63, fs):
                rms, _ = proc.procesar(datos[inicio:inicio + fs])
                if inicio / fs >= p.SETTLING_S:
                    valores_rms.append(rms)
            if not valores_rms:
                raise RuntimeError("Sin bloques válidos para MVC (aumenta la duración de cada contracción).")
            mejores.append(max(valores_rms))
            if ensayo < p.MVC_TRIALS:
                fin = time.time() + (p.MVC_REST_S if esperar else 0)
                while time.time() < fin:
                    self._pub_fase({"ensayo": ensayo, "ensayos": p.MVC_TRIALS, "etapa": "descanso",
                                    "restante_s": fin - time.time(), "mejores": mejores})
                    self._dormir(min(1.0, max(0.0, fin - time.time())))
        self.mvc_rms = max(mejores)
        aviso_umbral = bool(self.reposo and self.reposo["umbral"] and self.mvc_rms <= self.reposo["umbral"])
        self.mvc_info = limpiar({
            "mvc_rms": self.mvc_rms, "mejores": mejores,
            "objetivo": [self.mvc_rms * p.MVC_OBJETIVO_PCT[0] / 100, self.mvc_rms * p.MVC_OBJETIVO_PCT[1] / 100],
            "objetivo_pct": list(p.MVC_OBJETIVO_PCT), "aviso_umbral": aviso_umbral, "hora": time.time(),
        })
        self.hub.publicar("mvc", self.mvc_info)
        self.aviso(f"MVC = {self.mvc_rms:.1f} ADC" + (" — no supera el umbral de actividad; revisa los electrodos."
                                                       if aviso_umbral else ""),
                   "advertencia" if aviso_umbral else "ok")

    def borrar_mvc(self):
        self.mvc_rms = None
        self.mvc_info = None
        self.hub.publicar("mvc", None)

    # ------------------------------------------------------------------ 10) grabación

    def iniciar_grabacion(self, duracion_s=None, ilimitada=False):
        cambios = {"DURACION_ILIMITADA": bool(ilimitada)}
        if duracion_s is not None and not ilimitada:
            cambios["DURACION"] = float(duracion_s)
        errores = self.config.actualizar(cambios)
        if errores:
            raise ValueError("; ".join(f"{k}: {v}" for k, v in errores.items()))
        self.hub.publicar("config", self.config.valores)
        self._iniciar_fase(GRABANDO, self._fase_grabacion)

    def cambiar_duracion(self, duracion_s=None, ilimitada=False):
        if self.fase != GRABANDO or not self.grab:
            raise Conflicto("No hay una grabación en curso.")
        fs = self.grab["fs"]
        if ilimitada:
            self._n_total = None
        else:
            nuevo = int(float(duracion_s) * fs)
            if nuevo <= self.grab["n"]:
                raise ValueError("La nueva duración ya pasó.")
            self._n_total = nuevo
        self.grab["n_total"] = self._n_total
        self.grab["duracion_s"] = None if self._n_total is None else self._n_total / fs
        self.hub.publicar("grabacion", {"evento": "duracion", **self._grab_publico()})

    def _fase_grabacion(self):
        p = self.p()
        disp, fs = self.dispositivo, p.FS
        if self.reposo is None:
            self.aviso("No se hizo la comprobación de reposo: el índice de fatiga quedará suprimido.", "advertencia")
        prefijo = g.siguiente_prefijo(self.carpeta_grab, p.SOBRESCRIBIR_ARCHIVOS)
        rutas = g.rutas(self.carpeta_grab, prefijo)
        if not p.SOBRESCRIBIR_ARCHIVOS:
            existentes = [r.name for k, r in rutas.items() if r.exists()]
            if existentes:
                raise RuntimeError(f"Ya existen {existentes}.")
        if disp.simulado:
            disp.perfil = "fatiga"

        motor = m.MotorFatiga(p, reposo=self.reposo, mvc_rms=self.mvc_rms)
        motor.pausado = self.descansos.en_descanso() or bool(self.descansos.pospuesto_hasta)
        procesador = m.ProcesadorEMG(fs, p)
        self._n_total = None if p.DURACION_ILIMITADA else int(p.DURACION * fs)
        filas, intervalo = [], []
        with self._candado_grab:
            self._motor = motor
            self.grab = {
                "prefijo": prefijo, "archivos": {k: r.name for k, r in rutas.items()},
                "duracion_s": None if self._n_total is None else p.DURACION, "n": 0, "n_total": self._n_total,
                "perdidas": 0, "lentos": 0, "inicio": time.time(), "terminada": False, "resumen": None,
                "simulado": disp.simulado, "fs": fs, "filas": filas, "interrumpida": False,
            }
        self.crudo.clear()
        self.hub.publicar("grabacion", {"evento": "inicio", **self._grab_publico()})
        self._pub_fase({"prefijo": prefijo})

        n = 0
        seq_prev, perdidas, lentos = None, 0, 0
        iniciado = False
        error_final = None
        with open(rutas["crudo"], "w", newline="", encoding="utf-8") as f_crudo, \
             open(rutas["bloques"], "w", newline="", encoding="utf-8") as f_bloques, \
             open(rutas["tendencias"], "w", newline="", encoding="utf-8") as f_tend:
            w_crudo, w_bloques, w_tend = csv.writer(f_crudo), csv.writer(f_bloques), csv.writer(f_tend)
            w_crudo.writerow(["Time (s)", "Seq", "EMG raw (ADC)", "Settling"])
            w_bloques.writerow([c for c, _ in m.COLUMNAS_BLOQUES])
            w_tend.writerow(["Time (s)", "Mean RMS active (ADC)", "Median MDF active (Hz)",
                             "Median MDF drop (%)", "Median logistic P (%)", "Worst state",
                             "Active seconds", "Quality flags"])

            def cerrar_intervalo():
                if not intervalo:
                    return
                act = [f for f in intervalo if f["activo"] and f["valido"]]
                caidas = [f["caida_pct"] for f in act if math.isfinite(f["caida_pct"])]
                plog = [f["p_logit"] for f in act if math.isfinite(f["p_logit"])]
                marcas = sorted({x.split(":")[0] for f in intervalo for x in f["calidad"].split(";") if x != "OK"})
                w_tend.writerow([
                    round(statistics.mean(f["t"] for f in intervalo), 3),
                    round(statistics.mean(f["rms"] for f in act), 3) if act else "nan",
                    round(statistics.median(f["mdf"] for f in act), 3) if act else "nan",
                    round(statistics.median(caidas), 2) if caidas else "nan",
                    round(statistics.median(plog), 1) if plog else "nan",
                    max((f["estado"] for f in intervalo), key=m.ORDEN_ESTADO.get),
                    sum(1 for f in intervalo if f["activo"]),
                    ";".join(marcas) or "OK",
                ])
                f_tend.flush()
                intervalo.clear()

            try:
                self._empezar(disp, p)
                iniciado = True
                while self._n_total is None or n < self._n_total:
                    pedir = p.N if self._n_total is None else min(p.N, self._n_total - n)
                    try:
                        tramas = self._leer(disp, pedir)
                    except Detenido:
                        break
                    t0_proc = time.perf_counter()
                    t_inicio = n / fs
                    valores, filas_crudo = [], []
                    for trama in tramas:
                        seq = int(trama[0])
                        if seq_prev is not None and n / fs >= p.SEQ_IGNORAR_S:
                            perdidas += (seq - seq_prev - 1) % 16
                        seq_prev = seq
                        valor = int(trama[5])
                        tiempo = n / fs
                        valores.append(valor)
                        filas_crudo.append([round(tiempo, 3), seq, valor, tiempo < p.SETTLING_S])
                        n += 1
                    if len(valores) < 64:
                        continue
                    w_crudo.writerows(filas_crudo)
                    f_crudo.flush()
                    motor.pausado = self.descansos.en_descanso() or bool(self.descansos.pospuesto_hasta)
                    fila = m.procesar_bloque(p, procesador, motor, valores, t_inicio, fs)
                    with self._candado_grab:
                        filas.append(fila)
                        self.grab.update(n=n, perdidas=perdidas, lentos=lentos)
                    w_bloques.writerow(m.fila_csv(fila))
                    f_bloques.flush()
                    if intervalo and int(t_inicio // p.TREND_INTERVAL_S) != int((intervalo[0]["t"] - 0.5)
                                                                                 // p.TREND_INTERVAL_S):
                        cerrar_intervalo()
                    intervalo.append(fila)
                    self.uso.sumar(len(valores) / fs)
                    self._publicar_crudo(t_inicio, fs, valores)
                    self.hub.publicar("bloque", {
                        "fila": fila, "motor": motor.instantanea(),
                        "progreso": {"n": n, "n_total": self._n_total, "perdidas": perdidas, "lentos": lentos,
                                     "fs": fs},
                    })
                    if fila["alerta_nueva"]:
                        datos_alerta = {"t": fila["t"], "caida_pct": fila["caida_pct"],
                                        "minutos": p.PAUSA_FATIGA_MIN, "prefijo": prefijo}
                        if self.descansos.recibir_alerta(datos_alerta):
                            self.hub.publicar("alerta", datos_alerta)
                            self._pub_descanso()
                    if time.perf_counter() - t0_proc > 0.5 * len(valores) / fs:
                        lentos += 1
                cerrar_intervalo()
            except ConnectionError as error:
                error_final = error
                cerrar_intervalo()
            finally:
                if iniciado:
                    self._parar(disp)

        self.uso.guardar()
        res = m.resumen_ensayo(p, filas, motor, prefijo, perdidas)
        res["duracion_s"] = n / fs
        res["inicio"] = self.grab["inicio"]
        res["simulado"] = disp.simulado
        res["interrumpida"] = error_final is not None
        res["lentos"] = lentos
        try:
            m.graficar_ensayo(p, filas, motor, res, prefijo, rutas["png"])
        except Exception:  # noqa: BLE001
            log.exception("No se pudo guardar el PNG")
        rutas["json"].write_text(json.dumps(limpiar({
            "version_motor": VERSION_MOTOR, "prefijo": prefijo,
            "fecha": datetime.fromtimestamp(self.grab["inicio"]).isoformat(timespec="seconds"),
            "resumen": res, "reposo": self.reposo_info and {k: v for k, v in self.reposo_info.items()},
            "mvc_rms": self.mvc_rms, "parametros": self.config.valores,
        }), ensure_ascii=False, indent=2), encoding="utf-8")
        with self._candado_grab:
            self.grab.update(terminada=True, resumen=limpiar(res), n=n, perdidas=perdidas, lentos=lentos,
                             interrumpida=error_final is not None,
                             archivos={k: r.name for k, r in rutas.items() if r.exists()})
        self.hub.publicar("grabacion", {"evento": "fin", **self._grab_publico()})
        if perdidas:
            self.aviso(f"Se perdieron al menos {perdidas} muestras (secuencia del BITalino).", "advertencia")
        if lentos:
            self.aviso(f"{lentos} bloques tardaron > 0.5 s en procesarse; sube «Refrescar el panel cada».",
                       "advertencia")
        if error_final is not None:
            raise error_final

    # ================================================================== alertas y pausas

    def _fin_pausa(self):
        if self._motor is not None:
            self._motor.pausado = False
            self._motor.rearmar()

    def aceptar_alerta(self, minutos=None):
        minutos = float(minutos or self.p().PAUSA_FATIGA_MIN)
        d = self.descansos.iniciar(NOMBRE_DESCANSO_FATIGA, ORIGEN_FATIGA, minutos)
        if d is None:
            raise Conflicto("Ya hay una pausa en curso.")
        if self._motor is not None:
            self._motor.pausado = True
        self._pub_descanso()

    def posponer_alerta(self, minutos=5):
        with self.descansos.candado:
            self.descansos.alerta_pendiente = None
            self.descansos.pospuesto_hasta = time.time() + float(minutos) * 60
        if self._motor is not None:
            self._motor.pausado = True
        self._pub_descanso()
        self.aviso(f"Aviso pospuesto {minutos:g} min.", "info")

    def iniciar_descanso(self, nombre, minutos):
        origen = ORIGEN_FATIGA if self.descansos.alerta_pendiente else ORIGEN_MANUAL
        d = self.descansos.iniciar(nombre or "Pausa libre", origen, minutos)
        if d is None:
            raise Conflicto("Ya hay una pausa en curso.")
        if self._motor is not None:
            self._motor.pausado = True
        self._pub_descanso()

    def terminar_descanso(self):
        registro = self.descansos.terminar(completado=False)
        self._fin_pausa()
        self._pub_descanso()
        return registro

    # ================================================================== ajustes

    def actualizar_config(self, cambios: dict):
        anterior = dict(self.config.valores)
        errores = self.config.actualizar(cambios)
        if errores:
            return errores
        self.hub.publicar("config", self.config.valores)
        reconectar = any(anterior.get(k) != self.config.valores.get(k)
                         for k in ("USAR_SIMULADOR", "SIMULADOR_TIEMPO_REAL"))
        if reconectar and self.fase == INACTIVO:
            self.conectar(manual=True)
        return {}

    def restaurar_config(self, claves=None):
        anterior = dict(self.config.valores)
        self.config.restaurar(claves)
        self.hub.publicar("config", self.config.valores)
        if anterior.get("USAR_SIMULADOR") != self.config.valores.get("USAR_SIMULADOR") and self.fase == INACTIVO:
            self.conectar(manual=True)

    # ================================================================== cierre

    def apagar(self):
        self._apagando.set()
        self.detener()
        self._esperar_fase(4)
        self._cancelar_hilo_conexion()
        self._cerrar_dispositivo()
        if self.descansos.actual:
            self.descansos.terminar(completado=False)
        self.uso.guardar()
