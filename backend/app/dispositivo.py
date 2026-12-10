"""
El BITalino (real o simulado) y la búsqueda de puertos.

- BITalinoSimulado: copia del simulador de la Ver 4.6 (celda 4), con perfiles 'reposo',
  'mvc' y 'fatiga' y armónicas de red para probar los notches.
- BitalinoConLimite: el BITalino real con un tiempo máximo en cada operación. El paquete
  bitalino espera para siempre si el equipo no responde; aquí cada operación corre en un
  hilo auxiliar y, si se pasa del límite, se cierra el puerto (idea de la app anterior).
- listar_puertos(): los puertos serie que se ven, marcando los que parecen del BITalino.
"""

from __future__ import annotations

import glob
import sys
import threading
import time

import numpy as np
from scipy.signal import butter, sosfilt

LIMITE_DETENER_S = 2
REVISION_S = 0.1


class BITalinoSimulado:
    """Imita la interfaz start/read/stop de bitalino.BITalino (copia de la Ver 4.6)."""

    simulado = True

    def __init__(self, puerto=None, semilla=1, tiempo_real=True):
        self.rng = np.random.default_rng(semilla)
        self.perfil = "fatiga"
        self.fs = 1000
        self.n = 0
        self.seq = 0
        self.tiempo_real = tiempo_real
        self.puerto = "simulador"

    def version(self):
        return "BITalino simulado (Ver 4.6)"

    def start(self, fs, canales):
        self.fs = int(fs)
        self.n = 0

    def stop(self):
        pass

    def close(self):
        pass

    def read(self, n):
        if self.tiempo_real:
            time.sleep(n / self.fs)
        t = (self.n + np.arange(n)) / self.fs
        t_bloque = self.n / self.fs
        self.n += n
        senal = self.rng.normal(0, 1.2, n)
        for hz, amp in ((50, 25), (150, 6), (200, 5), (300, 4)):
            senal += amp * np.sin(2 * np.pi * hz * t)
        if self.perfil in ("fatiga", "mvc") and (self.perfil == "mvc" or t_bloque >= 3):
            if self.perfil == "mvc":
                escala, amplitud = 1.0, 110.0
            else:
                avance = min(1.0, (t_bloque - 3) / 57)
                escala, amplitud = 1.0 - 0.25 * avance, 45.0 * (1 + 0.2 * avance)
            sos = butter(4, [30 * escala, 220 * escala], btype="bandpass", fs=self.fs, output="sos")
            emg = sosfilt(sos, self.rng.normal(0, 1, n + 200))[200:]
            senal += amplitud * emg / np.std(emg)
        valores = np.clip(np.round(470 + senal), 0, 1023).astype(int)
        seqs = (self.seq + np.arange(n)) % 16
        self.seq = (self.seq + n) % 16
        ceros = np.zeros(n, dtype=int)
        return np.column_stack([seqs, ceros, ceros, ceros, ceros, valores])


def ejecutar_con_limite(funcion, limite_s, detener=None):
    """Ejecuta funcion() en un hilo auxiliar y espera como máximo limite_s segundos."""
    resultado = {}

    def trabajar():
        try:
            resultado["valor"] = funcion()
        except BaseException as error:  # noqa: BLE001 - se relanza abajo
            resultado["error"] = error

    hilo = threading.Thread(target=trabajar, daemon=True)
    hilo.start()
    fin = time.monotonic() + limite_s
    while hilo.is_alive():
        if detener is not None and detener.is_set():
            raise InterruptedError("se pidió detener")
        restante = fin - time.monotonic()
        if restante <= 0:
            raise TimeoutError(f"el BITalino no respondió en {limite_s:g} s")
        hilo.join(min(restante, REVISION_S))
    if "error" in resultado:
        raise resultado["error"]
    return resultado.get("valor")


def _cerrar_socket(dispositivo):
    puerto = getattr(dispositivo, "socket", None)
    if puerto is not None:
        try:
            puerto.close()
        except Exception:
            pass


class BitalinoConLimite:
    """El BITalino real con límite de tiempo en cada operación."""

    simulado = False

    def __init__(self, puerto, limite_s, detener=None):
        try:
            from bitalino import BITalino
        except ImportError as error:
            raise RuntimeError("La librería 'bitalino' no está instalada (pip install bitalino).") from error
        self.puerto = puerto
        self.limite_s = limite_s
        self.detener = detener
        self.fs = 1000
        self._candado = threading.Lock()
        self.dispositivo = BITalino.__new__(BITalino)
        self._con_limite(lambda: BITalino.__init__(self.dispositivo, puerto))
        self.texto_version = str(self._con_limite(self.dispositivo.version)).strip()

    def _con_limite(self, funcion, limite_s=None, interrumpible=True):
        try:
            return ejecutar_con_limite(funcion, limite_s or self.limite_s, self.detener if interrumpible else None)
        except Exception:
            _cerrar_socket(self.dispositivo)
            raise

    def version(self):
        # Se usa como "latido": si el BITalino no contesta, se considera desconectado.
        with self._candado:
            return str(self._con_limite(self.dispositivo.version, interrumpible=False)).strip()

    def start(self, fs, canales):
        self.fs = fs
        with self._candado:
            self._con_limite(lambda: self.dispositivo.start(fs, canales), interrumpible=False)

    def read(self, n):
        return self._con_limite(lambda: self.dispositivo.read(n), n / self.fs + self.limite_s, interrumpible=False)

    def stop(self):
        with self._candado:
            self._con_limite(self.dispositivo.stop, LIMITE_DETENER_S, interrumpible=False)

    def close(self):
        try:
            self.dispositivo.close()
        except Exception:
            pass
        _cerrar_socket(self.dispositivo)


PUERTO_ENTRANTE_WINDOWS = "LOCALMFG&0000"


def listar_puertos():
    """Puertos serie visibles. 'bitalino' = True si parece un puerto Bluetooth del BITalino."""
    salida = []
    vistos = set()
    try:
        from serial.tools import list_ports

        for puerto in list_ports.comports():
            hwid = (puerto.hwid or "").upper()
            desc = puerto.description or ""
            es_bt = "BTHENUM" in hwid or "bitalino" in (puerto.device + desc).lower()
            entrante = PUERTO_ENTRANTE_WINDOWS in hwid
            salida.append({
                "puerto": puerto.device,
                "descripcion": desc if desc and desc != "n/a" else "",
                "bitalino": bool(es_bt and not entrante),
                "nota": "Bluetooth entrante (suele no servir)" if entrante else "",
            })
            vistos.add(puerto.device)
    except Exception:
        pass
    patrones = ["/dev/tty.*bitalino*", "/dev/tty.BITalino*", "/dev/rfcomm*"] if sys.platform != "win32" else []
    for patron in patrones:
        for ruta in glob.glob(patron):
            if ruta not in vistos:
                salida.append({"puerto": ruta, "descripcion": "", "bitalino": True, "nota": ""})
                vistos.add(ruta)
    salida.sort(key=lambda p: (not p["bitalino"], p["puerto"]))
    return salida
