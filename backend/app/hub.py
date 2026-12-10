"""
Reparte los mensajes en tiempo real a todas las pestañas abiertas (WebSocket).

Los hilos de medición llaman a publicar() desde fuera del bucle asyncio; aquí se pasan
al bucle con call_soon_threadsafe. Si un cliente se atrasa, se descartan sus mensajes
de señal (crudo/bloque) antes que los de estado.
"""

from __future__ import annotations

import asyncio
import json
import math
from typing import Any

import numpy as np

DESCARTABLES = {"crudo", "fase_progreso"}
MAX_COLA = 400


def limpiar(valor: Any):
    """Convierte a algo que JSON entiende: NaN/inf → None, numpy → Python, tuplas → listas."""
    if isinstance(valor, dict):
        return {str(k): limpiar(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple, set)):
        return [limpiar(v) for v in valor]
    if isinstance(valor, np.ndarray):
        return limpiar(valor.tolist())
    if isinstance(valor, (np.bool_,)):
        return bool(valor)
    if isinstance(valor, np.integer):
        return int(valor)
    if isinstance(valor, (float, np.floating)):
        valor = float(valor)
        return valor if math.isfinite(valor) else None
    return valor


def a_json(valor: Any) -> str:
    return json.dumps(limpiar(valor), ensure_ascii=False, separators=(",", ":"))


class Hub:
    def __init__(self):
        self.clientes: set[asyncio.Queue] = set()
        self.bucle: asyncio.AbstractEventLoop | None = None

    def registrar(self) -> asyncio.Queue:
        cola: asyncio.Queue = asyncio.Queue(maxsize=MAX_COLA)
        self.clientes.add(cola)
        return cola

    def quitar(self, cola):
        self.clientes.discard(cola)

    def _entregar(self, tipo, texto):
        for cola in list(self.clientes):
            if cola.full():
                if tipo in DESCARTABLES:
                    continue
                try:
                    cola.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            cola.put_nowait(texto)

    def publicar(self, tipo: str, datos: Any = None):
        if self.bucle is None or not self.clientes:
            return
        texto = a_json({"tipo": tipo, "datos": datos})
        try:
            self.bucle.call_soon_threadsafe(self._entregar, tipo, texto)
        except RuntimeError:
            pass  # el bucle ya se cerró (apagando la app)
