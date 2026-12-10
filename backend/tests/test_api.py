"""
Flujo completo con el simulador: reposo → grabación → alerta → pausa → archivos.

    cd backend && python -m pytest -q
"""

import json
import os
import sys
import time
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "backend"))


@pytest.fixture()
def cliente(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps(
        {"parametros": {"USAR_SIMULADOR": True, "SIMULADOR_TIEMPO_REAL": False}}), encoding="utf-8")
    os.environ["RSI_DATOS"] = str(tmp_path)
    for nombre in [m for m in sys.modules if m.startswith("app")]:
        del sys.modules[nombre]
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


def esperar(c, condicion, limite=60):
    fin = time.time() + limite
    while time.time() < fin:
        estado = c.get("/api/estado").json()
        if condicion(estado):
            return estado
        time.sleep(0.1)
    raise AssertionError("tiempo agotado")


def test_flujo_completo(cliente):
    c = cliente
    esperar(c, lambda e: e["conexion"]["estado"] == "conectado")
    assert c.post("/api/reposo/iniciar").status_code == 200
    e = esperar(c, lambda e: e["fase"]["fase"] == "inactivo" and e["reposo"])
    assert e["reposo"]["ok"]

    assert c.post("/api/grabacion/iniciar", json={"duracion_s": 90}).status_code == 200
    # No se puede iniciar otra fase mientras se graba
    assert c.post("/api/reposo/iniciar").status_code == 409
    e = esperar(c, lambda e: e["descanso"]["alerta_pendiente"] or e["fase"]["fase"] == "inactivo")
    assert e["descanso"]["alerta_pendiente"], "el simulador de fatiga debería disparar la alerta"
    assert c.post("/api/alerta/aceptar", json={"minutos": 1}).status_code == 200
    assert c.get("/api/estado").json()["descanso"]["actual"]["origen"] == "fatiga"
    c.post("/api/descanso/terminar")

    e = esperar(c, lambda e: e["fase"]["fase"] == "inactivo" and e["grabacion"]["terminada"])
    g = e["grabacion"]
    assert g["resumen"]["veredicto"].startswith("FATIGA")
    assert set(g["archivos"]) == {"crudo", "bloques", "tendencias", "png", "json"}
    assert len(g["filas"]) == 90

    lista = c.get("/api/grabaciones").json()["grabaciones"]
    assert lista[0]["prefijo"] == "EMG_Test01"
    r = c.get("/api/grabaciones/EMG_Test01/archivo/bloques")
    assert r.status_code == 200 and r.text.startswith("Time (s),RMS (ADC),MDF (Hz)")
    assert c.get("/api/grabaciones/..%2Fconfig/archivo/json").status_code == 404
    rep = c.post("/api/grabaciones/EMG_Test01/reprocesar").json()
    assert len(rep["filas"]) == 90

    historial = c.get("/api/descansos").json()["historial"]
    assert historial[0]["origen"] == "fatiga"


def test_ajustes(cliente):
    c = cliente
    r = c.put("/api/config", json={"MDF_DROP_ROJO": 0.08, "DURACION": 300})
    assert r.status_code == 200 and r.json()["valores"]["MDF_DROP_ROJO"] == 0.08
    r = c.put("/api/config", json={"MDF_DROP_AMARILLO": 0.2})  # mayor que ROJO
    assert r.status_code == 422
    r = c.put("/api/config", json={"BANDA_EMG_HZ": [25, 600]})
    assert r.status_code == 422
    c.post("/api/config/restaurar", json=["MDF_DROP_ROJO"])
    assert c.get("/api/config").json()["valores"]["MDF_DROP_ROJO"] == 0.05
