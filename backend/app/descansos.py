"""
Pausas y reloj de uso (de la app anterior, adaptados a la web).

Flujo de la alerta:  alerta → pop-up → "Tomar pausa" → descanso → fin → la alerta se rearma.
- Mientras la alerta está pendiente no se abre otra.
- Durante cualquier descanso no se dispara la alerta (el semáforo se sigue calculando).
- "Posponer" cierra el pop-up y vuelve a vigilar después de unos minutos.
"""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from pathlib import Path

ORIGEN_FATIGA = "fatiga"
ORIGEN_MANUAL = "manual"
NOMBRE_DESCANSO_FATIGA = "Pausa por fatiga"
FORMATO_FECHA = "%Y-%m-%dT%H:%M:%S"


def leer_json(ruta: Path, defecto):
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except Exception:
        return defecto


def guardar_json(ruta: Path, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    temporal.replace(ruta)


class Descansos:
    def __init__(self, carpeta: Path):
        self.ruta = Path(carpeta) / "descansos.json"
        self.historial: list = leer_json(self.ruta, [])
        self.alerta_pendiente: dict | None = None
        self.actual: dict | None = None  # {nombre, origen, inicio (epoch), duracion_s}
        self.pospuesto_hasta: float | None = None
        self.candado = threading.RLock()

    def en_descanso(self):
        return self.actual is not None

    def recibir_alerta(self, datos) -> bool:
        with self.candado:
            if self.alerta_pendiente or self.actual:
                return False
            self.alerta_pendiente = {**datos, "desde": time.time()}
            return True

    def iniciar(self, nombre, origen, minutos):
        with self.candado:
            if self.actual:
                return None
            if not 0.1 <= float(minutos) <= 240:
                raise ValueError("La pausa debe durar entre 0.1 y 240 minutos.")
            self.alerta_pendiente = None
            self.pospuesto_hasta = None
            self.actual = {"nombre": nombre, "origen": origen, "inicio": time.time(),
                           "duracion_s": float(minutos) * 60}
            return self.actual

    def restante_s(self):
        if not self.actual:
            return 0.0
        return max(0.0, self.actual["inicio"] + self.actual["duracion_s"] - time.time())

    def terminar(self, completado: bool):
        with self.candado:
            d = self.actual
            if not d:
                return None
            self.actual = None
            fin = time.time()
            registro = {
                "nombre": d["nombre"], "origen": d["origen"],
                "inicio": datetime.fromtimestamp(d["inicio"]).strftime(FORMATO_FECHA),
                "fin": datetime.fromtimestamp(fin).strftime(FORMATO_FECHA),
                "duracion_planeada_min": round(d["duracion_s"] / 60, 2),
                "duracion_real_min": round((fin - d["inicio"]) / 60, 2),
                "completado": completado,
            }
            self.historial.append(registro)
            guardar_json(self.ruta, self.historial)
            return registro

    def del_dia(self, dia=None):
        dia = (dia or datetime.now().date()).isoformat()
        return [d for d in self.historial if d["inicio"].startswith(dia)]

    def estado(self):
        with self.candado:
            hoy = self.del_dia()
            return {
                "actual": ({**self.actual, "restante_s": self.restante_s()} if self.actual else None),
                "alerta_pendiente": self.alerta_pendiente,
                "pospuesto_restante_s": (max(0.0, self.pospuesto_hasta - time.time())
                                         if self.pospuesto_hasta else None),
                "hoy": {"cantidad": len(hoy), "minutos": round(sum(d["duracion_real_min"] for d in hoy), 1)},
            }


class RelojUso:
    """Segundos medidos por día (datos/uso_diario.json)."""

    def __init__(self, carpeta: Path):
        self.ruta = Path(carpeta) / "uso_diario.json"
        self.dias: dict = leer_json(self.ruta, {})
        self.sesion_s = 0.0
        self._sin_guardar = 0.0
        self.candado = threading.Lock()

    def sumar(self, segundos):
        with self.candado:
            hoy = datetime.now().date().isoformat()
            self.dias[hoy] = self.dias.get(hoy, 0.0) + segundos
            self.sesion_s += segundos
            self._sin_guardar += segundos
            if self._sin_guardar >= 30:
                self.guardar()

    def guardar(self):
        self._sin_guardar = 0.0
        guardar_json(self.ruta, {k: round(v, 1) for k, v in self.dias.items()})

    def estado(self):
        hoy = datetime.now().date().isoformat()
        return {"hoy_s": self.dias.get(hoy, 0.0), "sesion_s": self.sesion_s}
