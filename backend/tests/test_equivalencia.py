"""
Comprueba que el motor de la app da exactamente lo mismo que el notebook Ver 4.6.

Ejecuta las celdas de configuración, simulador, procesamiento, motor y resumen del
notebook (sin conectarse a nada) y procesa la misma señal simulada con ambos.

    cd backend && python -m pytest -q
"""

import json
import math
import sys
import types
from pathlib import Path

import numpy as np
import pytest

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "backend"))

from app import motor as m  # noqa: E402
from app.dispositivo import BITalinoSimulado  # noqa: E402
from app.parametros import Parametros, valores_por_defecto  # noqa: E402

NOTEBOOK = RAIZ / "referencia" / "bitalino_codigo (Ver 4.6).ipynb"


def cargar_notebook():
    celdas = json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]
    ipython = types.ModuleType("IPython")
    display_mod = types.ModuleType("IPython.display")
    display_mod.HTML = lambda *a, **k: None
    display_mod.display = lambda *a, **k: None
    ipython.display = display_mod
    sys.modules.setdefault("IPython", ipython)
    sys.modules.setdefault("IPython.display", display_mod)
    import matplotlib

    matplotlib.use("Agg")
    ns = {}
    for indice in (1, 2, 3, 4, 5, 6):
        fuente = "".join(celdas[indice]["source"])
        fuente = "\n".join(l for l in fuente.splitlines() if not l.lstrip().startswith("%"))
        if indice == 2:
            fuente = fuente.replace("USAR_SIMULADOR = False", "USAR_SIMULADOR = True")
            fuente = fuente.replace("SIMULADOR_TIEMPO_REAL = True", "SIMULADOR_TIEMPO_REAL = False")
        exec(compile(fuente, f"celda{indice}", "exec"), ns)
    return ns


def comparar(a, b):
    if isinstance(a, float) and isinstance(b, float):
        if math.isnan(a) and math.isnan(b):
            return True
        return a == pytest.approx(b, rel=1e-12, abs=1e-12)
    return a == b


@pytest.mark.parametrize("criterio,metodo", [("mdf", "ajuste"), ("mdf", "mediana"), ("logistica", "ajuste")])
def test_mismo_resultado_que_el_notebook(criterio, metodo):
    nb = cargar_notebook()
    nb["CRITERIO_ALERTA"] = criterio
    nb["CAIDA_METODO"] = metodo
    valores = valores_por_defecto()
    valores.update(CRITERIO_ALERTA=criterio, CAIDA_METODO=metodo)
    p = Parametros(valores)

    # Reposo de 15 s con el mismo simulador
    sim_nb, sim_app = nb["BITalinoSimulado"](), BITalinoSimulado(tiempo_real=False)
    sim_nb.perfil = sim_app.perfil = "reposo"
    sim_nb.start(1000, [0]); sim_app.start(1000, [0])
    crudo_nb = sim_nb.read(15000)[:, 5]
    crudo_app = sim_app.read(15000)[:, 5]
    assert np.array_equal(crudo_nb, crudo_app)
    reposo_nb = nb["calibrar_reposo"](crudo_nb, 1000)
    reposo_app = m.calibrar_reposo(crudo_app, 1000, p)
    assert reposo_nb["ok"] == reposo_app["ok"]
    assert reposo_nb["umbral"] == pytest.approx(reposo_app["umbral"], rel=1e-12)

    # Ensayo de fatiga de 120 s
    sim_nb.perfil = sim_app.perfil = "fatiga"
    sim_nb.start(1000, [0]); sim_app.start(1000, [0])
    motor_nb = nb["MotorFatiga"](reposo=reposo_nb)
    motor_app = m.MotorFatiga(p, reposo=reposo_app)
    proc_nb, proc_app = nb["ProcesadorEMG"](1000), m.ProcesadorEMG(1000, p)
    filas_nb, filas_app = [], []
    for k in range(120):
        bloque_nb = [int(x) for x in sim_nb.read(1000)[:, 5]]
        bloque_app = [int(x) for x in sim_app.read(1000)[:, 5]]
        filas_nb.append(nb["procesar_bloque"](proc_nb, motor_nb, bloque_nb, k, 1000))
        filas_app.append(m.procesar_bloque(p, proc_app, motor_app, bloque_app, k, 1000))
    for fa, fb in zip(filas_nb, filas_app):
        for clave in fa:
            assert comparar(fa[clave], fb[clave]), (clave, fa["t"], fa[clave], fb[clave])

    res_nb = nb["resumen_ensayo"](filas_nb, motor_nb, "x", imprimir=False)
    res_app = m.resumen_ensayo(p, filas_app, motor_app, "x")
    assert res_nb["veredicto"] == res_app["veredicto"]
    assert res_nb["t_alerta"] == res_app["t_alerta"]
    for clave in res_nb:
        assert comparar(res_nb[clave], res_app[clave]), clave


def test_pausa_y_rearme():
    """Durante la pausa no se dispara la alerta; después de rearmar, sí."""
    p = Parametros(valores_por_defecto())
    sim = BITalinoSimulado(tiempo_real=False)
    sim.perfil = "reposo"
    sim.start(1000, [0])
    reposo = m.calibrar_reposo(sim.read(15000)[:, 5], 1000, p)
    sim.perfil = "fatiga"
    sim.start(1000, [0])
    motor = m.MotorFatiga(p, reposo=reposo)
    proc = m.ProcesadorEMG(1000, p)
    alertas = []
    for k in range(240):
        fila = m.procesar_bloque(p, proc, motor, sim.read(1000)[:, 5], k, 1000)
        if fila["alerta_nueva"]:
            alertas.append(fila["t"])
            motor.pausado = True
        if motor.pausado and alertas and fila["t"] > alertas[-1] + 20:
            motor.pausado = False
            motor.rearmar()
    assert len(alertas) >= 2
