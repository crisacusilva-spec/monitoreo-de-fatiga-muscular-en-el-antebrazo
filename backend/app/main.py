"""
API de RSI Monitor (FastAPI + WebSocket).

    uvicorn app.main:app --host 127.0.0.1 --port 8000

- /ws                     tiempo real (estado, señal cruda, bloques, alertas, pausas)
- /api/...                acciones (conectar, reposo, MVC, grabar, pausas, ajustes, grabaciones)
- /                       la interfaz (Next.js exportado en backend/static)

Variables de entorno:
    RSI_DATOS   carpeta de datos (por defecto ../datos junto a backend/)
    RSI_STATIC  carpeta de la interfaz compilada (por defecto backend/static)
"""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import grabaciones as g
from .dispositivo import listar_puertos
from .hub import Hub, a_json, limpiar
from .parametros import CAMPOS_POR_CLAVE, VERSION_MOTOR, esquema
from .servicio import Conflicto, Servicio

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

BACKEND = Path(__file__).resolve().parents[1]
CARPETA_DATOS = Path(os.environ.get("RSI_DATOS", BACKEND.parent / "datos")).resolve()
CARPETA_STATIC = Path(os.environ.get("RSI_STATIC", BACKEND / "static")).resolve()

hub = Hub()
servicio = Servicio(CARPETA_DATOS, hub)


@asynccontextmanager
async def ciclo_de_vida(_app):
    hub.bucle = asyncio.get_running_loop()
    # Al abrir, intenta conectarse sola (BITalino o simulador, según Ajustes).
    try:
        servicio.conectar(manual=False)
    except Conflicto:
        pass
    yield
    servicio.apagar()


app = FastAPI(title="RSI Monitor", version=VERSION_MOTOR, lifespan=ciclo_de_vida)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_methods=["*"],
    allow_headers=["*"],
)


def ejecutar(funcion, *args, **kwargs):
    try:
        return funcion(*args, **kwargs)
    except Conflicto as error:
        raise HTTPException(409, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


# ------------------------------------------------------------------ tiempo real

@app.websocket("/ws")
async def ws(socket: WebSocket):
    await socket.accept()
    cola = hub.registrar()
    try:
        await socket.send_text(a_json({"tipo": "estado", "datos": servicio.estado()}))

        async def recibir():
            while True:
                texto = await socket.receive_text()
                if texto == "ping":
                    await socket.send_text('{"tipo":"pong"}')

        tarea = asyncio.create_task(recibir())
        try:
            while True:
                texto = await cola.get()
                await socket.send_text(texto)
        finally:
            tarea.cancel()
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        hub.quitar(cola)


# ------------------------------------------------------------------ estado y conexión

@app.get("/api/estado")
def api_estado():
    return JSONResponse(servicio.estado())


@app.get("/api/puertos")
def api_puertos():
    return {"puertos": listar_puertos(), "configurado": servicio.config.valores["PUERTO"]}


class PedidoConexion(BaseModel):
    puerto: str | None = None
    simulador: bool | None = None


@app.post("/api/conexion/conectar")
def api_conectar(pedido: PedidoConexion = Body(default=PedidoConexion())):
    if pedido.simulador is not None and pedido.simulador != servicio.config.valores["USAR_SIMULADOR"]:
        errores = servicio.config.actualizar({"USAR_SIMULADOR": pedido.simulador})
        if errores:
            raise HTTPException(422, str(errores))
        hub.publicar("config", servicio.config.valores)
    ejecutar(servicio.conectar, pedido.puerto or None, True)
    return {"ok": True}


@app.post("/api/conexion/desconectar")
def api_desconectar():
    servicio.desconectar()
    return {"ok": True}


# ------------------------------------------------------------------ protocolo

@app.post("/api/reposo/iniciar")
def api_reposo():
    ejecutar(servicio.iniciar_reposo)
    return {"ok": True}


@app.post("/api/reposo/borrar")
def api_reposo_borrar():
    servicio.borrar_reposo()
    return {"ok": True}


@app.post("/api/mvc/iniciar")
def api_mvc():
    ejecutar(servicio.iniciar_mvc)
    return {"ok": True}


@app.post("/api/mvc/borrar")
def api_mvc_borrar():
    servicio.borrar_mvc()
    return {"ok": True}


class PedidoDuracion(BaseModel):
    duracion_s: float | None = None
    ilimitada: bool = False


@app.post("/api/grabacion/iniciar")
def api_grabar(pedido: PedidoDuracion):
    ejecutar(servicio.iniciar_grabacion, pedido.duracion_s, pedido.ilimitada)
    return {"ok": True}


@app.post("/api/grabacion/duracion")
def api_duracion(pedido: PedidoDuracion):
    ejecutar(servicio.cambiar_duracion, pedido.duracion_s, pedido.ilimitada)
    return {"ok": True}


@app.post("/api/detener")
def api_detener():
    servicio.detener()
    return {"ok": True}


# ------------------------------------------------------------------ alertas y pausas

class PedidoMinutos(BaseModel):
    minutos: float | None = None
    nombre: str | None = None


@app.post("/api/alerta/aceptar")
def api_aceptar(pedido: PedidoMinutos = Body(default=PedidoMinutos())):
    ejecutar(servicio.aceptar_alerta, pedido.minutos)
    return {"ok": True}


@app.post("/api/alerta/posponer")
def api_posponer(pedido: PedidoMinutos = Body(default=PedidoMinutos())):
    ejecutar(servicio.posponer_alerta, pedido.minutos or 5)
    return {"ok": True}


@app.post("/api/descanso/iniciar")
def api_descanso(pedido: PedidoMinutos):
    if not pedido.minutos:
        raise HTTPException(422, "Falta la duración.")
    ejecutar(servicio.iniciar_descanso, pedido.nombre, pedido.minutos)
    return {"ok": True}


@app.post("/api/descanso/terminar")
def api_descanso_terminar():
    return {"registro": servicio.terminar_descanso()}


@app.get("/api/descansos")
def api_descansos():
    d = servicio.descansos
    return {"historial": list(reversed(d.historial[-200:])), "plantillas": servicio.config.descansos["plantillas"],
            "estado": d.estado()}


@app.put("/api/descansos/plantillas")
def api_plantillas(plantillas: list[dict] = Body(...)):
    limpias = []
    for p in plantillas:
        nombre = str(p.get("nombre", "")).strip()
        try:
            minutos = float(p.get("duracion_min"))
        except (TypeError, ValueError):
            raise HTTPException(422, f"Duración no válida en «{nombre}».")
        if not nombre or not 0.5 <= minutos <= 240:
            raise HTTPException(422, "Cada plantilla necesita nombre y entre 0.5 y 240 minutos.")
        limpias.append({"nombre": nombre, "duracion_min": minutos})
    servicio.config.descansos["plantillas"] = limpias
    servicio.config.guardar()
    hub.publicar("plantillas", limpias)
    return {"plantillas": limpias}


# ------------------------------------------------------------------ ajustes

@app.get("/api/config")
def api_config():
    return {"valores": servicio.config.valores, "esquema": esquema(), "version_motor": VERSION_MOTOR,
            "carpeta_datos": str(CARPETA_DATOS)}


@app.put("/api/config")
def api_config_guardar(cambios: dict = Body(...)):
    errores = servicio.actualizar_config(cambios)
    if errores:
        return JSONResponse({"errores": errores}, status_code=422)
    return {"valores": servicio.config.valores}


@app.post("/api/config/restaurar")
def api_config_restaurar(claves: list[str] | None = Body(default=None)):
    if claves:
        desconocidas = [c for c in claves if c not in CAMPOS_POR_CLAVE]
        if desconocidas:
            raise HTTPException(422, f"Parámetros desconocidos: {desconocidas}")
    servicio.restaurar_config(claves)
    return {"valores": servicio.config.valores}


# ------------------------------------------------------------------ grabaciones

@app.get("/api/grabaciones")
def api_grabaciones():
    return {"grabaciones": g.listar(servicio.carpeta_grab), "carpeta": str(servicio.carpeta_grab)}


def _revisar_prefijo(prefijo):
    if not prefijo.startswith("EMG_Test") or "/" in prefijo or "\\" in prefijo or ".." in prefijo:
        raise HTTPException(404, "Grabación no encontrada.")
    if not g.rutas(servicio.carpeta_grab, prefijo)["crudo"].exists():
        raise HTTPException(404, "Grabación no encontrada.")


@app.get("/api/grabaciones/{prefijo}/archivo/{tipo}")
def api_archivo(prefijo: str, tipo: str):
    _revisar_prefijo(prefijo)
    rutas = g.rutas(servicio.carpeta_grab, prefijo)
    if tipo not in rutas or not rutas[tipo].exists():
        raise HTTPException(404, "Archivo no encontrado.")
    return FileResponse(rutas[tipo], filename=rutas[tipo].name)


@app.post("/api/grabaciones/{prefijo}/reprocesar")
def api_reprocesar(prefijo: str):
    _revisar_prefijo(prefijo)
    if servicio.grab and not servicio.grab["terminada"] and servicio.grab["prefijo"] == prefijo:
        raise HTTPException(409, "Esa grabación todavía está en curso.")
    p = servicio.p()
    filas, motor, res, crudo = g.reprocesar(servicio.carpeta_grab, prefijo, p)
    paso = max(1, len(crudo) // 20000)
    return JSONResponse(limpiar({
        "prefijo": prefijo, "filas": filas, "motor": motor.instantanea(), "resumen": res,
        "crudo": {"fs": p.FS / paso, "v": crudo[::paso].tolist()},
    }))


# ------------------------------------------------------------------ interfaz

if CARPETA_STATIC.exists():
    app.mount("/", StaticFiles(directory=CARPETA_STATIC, html=True), name="interfaz")
else:
    @app.get("/")
    def sin_interfaz():
        return JSONResponse({
            "mensaje": "La API de RSI Monitor está funcionando, pero falta compilar la interfaz. "
                       "Ejecuta compilar.ipynb o, en frontend/, npm run build.",
            "api": "/docs",
        })
