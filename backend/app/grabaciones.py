"""
Archivos de cada grabación (mismos nombres que el notebook) y reprocesamiento offline (celda 11).

    EMG_TestNN_crudo.csv     muestras crudas
    EMG_TestNN_bloques.csv   una fila por bloque de 1 s (COLUMNAS_BLOQUES)
    EMG_TestNN.csv           tendencias cada TREND_INTERVAL_S
    EMG_TestNN_resumen.png   gráfico del ensayo
    EMG_TestNN_resumen.json  (de la app) resumen, reposo, MVC y parámetros usados
"""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path

import numpy as np

from . import motor as m

SUFIJOS = {"crudo": "_crudo.csv", "bloques": "_bloques.csv", "tendencias": ".csv",
           "png": "_resumen.png", "json": "_resumen.json"}


def siguiente_prefijo(carpeta: Path, sobrescribir: bool):
    if sobrescribir:
        return "EMG_Test01"
    numeros = []
    for nombre in os.listdir(carpeta):
        if nombre.startswith("EMG_Test"):
            numero = nombre[len("EMG_Test"):].split("_", 1)[0].split(".", 1)[0].split("(", 1)[0]
            if numero.isdigit():
                numeros.append(int(numero))
    return f"EMG_Test{max(numeros, default=0) + 1:02d}"


def rutas(carpeta: Path, prefijo: str):
    return {k: Path(carpeta) / f"{prefijo}{s}" for k, s in SUFIJOS.items()}


def listar(carpeta: Path):
    salida = []
    for crudo in sorted(Path(carpeta).glob("EMG_Test*_crudo.csv"), key=lambda r: r.stat().st_mtime, reverse=True):
        prefijo = crudo.name[: -len("_crudo.csv")]
        archivos = {k: r.name for k, r in rutas(carpeta, prefijo).items() if r.exists()}
        resumen = None
        if "json" in archivos:
            try:
                datos = json.loads((Path(carpeta) / archivos["json"]).read_text(encoding="utf-8"))
                resumen = datos.get("resumen")
                resumen = {k: resumen.get(k) for k in
                           ("veredicto", "estado_max", "t_alerta", "s_contraccion", "duracion_s", "snr", "confiable",
                            "inicio", "simulado", "interrumpida")} if resumen else None
            except Exception:
                resumen = None
        salida.append({
            "prefijo": prefijo,
            "modificado": crudo.stat().st_mtime,
            "tamano": sum((Path(carpeta) / a).stat().st_size for a in archivos.values()),
            "archivos": archivos,
            "resumen": resumen,
        })
    return salida


def leer_crudo(ruta):
    with open(ruta, newline="", encoding="utf-8") as f:
        lector = csv.DictReader(f)
        columna = next(c for c in lector.fieldnames if c.startswith("EMG raw"))
        return np.array([float(fila[columna]) for fila in lector])


def reprocesar(carpeta: Path, prefijo: str, p, mvc_rms=None, segmento_reposo=None, rms_reposo=None):
    """Igual que reprocesar_crudo() del notebook. Devuelve (filas, motor, resumen, crudo)."""
    r = rutas(carpeta, prefijo)
    x = leer_crudo(r["crudo"])
    fs, n = p.FS, p.N
    if rms_reposo is None and r["json"].exists():
        try:
            info = json.loads(r["json"].read_text(encoding="utf-8"))
            rms_reposo = (info.get("reposo") or {}).get("mediana")
            mvc_rms = mvc_rms or info.get("mvc_rms")
        except Exception:
            pass
    reposo, umbral, exigir = None, None, True
    if segmento_reposo is not None:
        i0, i1 = int(segmento_reposo[0] * fs), int(segmento_reposo[1] * fs)
        reposo = m.calibrar_reposo(x[i0:i1], fs, p)
    else:
        proc = m.ProcesadorEMG(fs, p)
        rms_pre = [proc.procesar(x[i:i + n])[0] for i in range(0, len(x) - n + 1, n)]
        rms_pre = rms_pre[int(p.SETTLING_S * fs / n):]
        umbral = p.OFFLINE_ACTIVE_FRAC * float(np.percentile(rms_pre, 90)) if rms_pre else None
        if rms_reposo and umbral is not None:
            umbral = max(umbral, p.RMS_ACTIVE_MIN_RATIO * rms_reposo)
        exigir = False
    motor = m.MotorFatiga(p, reposo=reposo, mvc_rms=mvc_rms, umbral_actividad_fijo=umbral, exigir_reposo=exigir,
                          rms_reposo=rms_reposo)
    procesador = m.ProcesadorEMG(fs, p)
    filas = [m.procesar_bloque(p, procesador, motor, x[i:i + n], i / fs, fs)
             for i in range(0, len(x) - n + 1, n)]
    res = m.resumen_ensayo(p, filas, motor, prefijo)
    return filas, motor, res, x
