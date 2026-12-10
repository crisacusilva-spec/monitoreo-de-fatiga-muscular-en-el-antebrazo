"""
Parámetros del algoritmo (Ver 4.6) y de la app, con su descripción para la pantalla de Ajustes.

Cada constante de la celda "Configuración" del notebook bitalino_codigo Ver 4.6 está
aquí con el mismo nombre y el mismo valor por defecto. La app guarda los cambios en
datos/config.json; el botón "Restaurar" de Ajustes vuelve a estos valores.

Valores derivados (no se editan): FS = 1 / PERIODO y MAINS_NOTCH_HZ = armónicas de MAINS_HZ.
"""

from __future__ import annotations

import copy
import json
import sys
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

VERSION_MOTOR = "4.6"

PUERTO_POR_DEFECTO = "COM5" if sys.platform == "win32" else "/dev/tty.bitalino"


@dataclass
class Campo:
    clave: str
    seccion: str
    etiqueta: str
    tipo: str  # texto | entero | decimal | porcentaje | bool | opcion | rango | vector
    defecto: Any
    ayuda: str = ""
    unidad: str = ""
    minimo: float | None = None
    maximo: float | None = None
    paso: float | None = None
    opciones: list | None = None
    etiquetas_opciones: list | None = None
    avanzado: bool = False
    nombres: list | None = None  # para rango / vector


# Orden y agrupación iguales a la celda de configuración del notebook.
CAMPOS: list[Campo] = [
    # ---------------- Conexión ----------------
    Campo("PUERTO", "Conexión", "Puerto del BITalino", "texto", PUERTO_POR_DEFECTO,
          "Puerto Bluetooth del BITalino. En Windows, p. ej. COM5; en macOS, /dev/tty.bitalino."),
    Campo("CANAL", "Conexión", "Canal analógico", "entero", 0,
          "A1 = 0, A2 = 1, …", minimo=0, maximo=5, paso=1),
    Campo("USAR_SIMULADOR", "Conexión", "Usar simulador", "bool", False,
          "Prueba sin hardware: señal sintética con fatiga progresiva y ruido de red."),
    Campo("SIMULADOR_TIEMPO_REAL", "Conexión", "Simulador en tiempo real", "bool", True,
          "Si se desactiva, el simulador entrega los datos sin esperar (pruebas rápidas)."),
    Campo("TIMEOUT_CONEXION_S", "Conexión", "Tiempo máximo de conexión", "decimal", 10.0,
          "Si el BITalino no responde en este tiempo, se cancela el intento.", "s", 2, 60, 1),
    Campo("RECONEXION_AUTOMATICA", "Conexión", "Reconexión automática", "bool", True,
          "Si se pierde el Bluetooth, la app vuelve a intentar conectarse sola."),
    Campo("LATIDO_S", "Conexión", "Comprobar conexión cada", "decimal", 5.0,
          "Con el BITalino en reposo, cada cuánto se le pide la versión para confirmar que sigue conectado.",
          "s", 1, 60, 1, avanzado=True),

    # ---------------- Adquisición ----------------
    Campo("PERIODO", "Adquisición", "Período de muestreo", "opcion", 0.001,
          "Segundos entre muestras. La banda 25–400 Hz exige 1000 Hz, la frecuencia máxima del BITalino.",
          "s", opciones=[0.001], etiquetas_opciones=["0.001 s (1000 Hz)"], avanzado=True),
    Campo("N", "Adquisición", "Muestras por bloque", "entero", 1000,
          "Tamaño del bloque de análisis (1000 muestras = 1 s a 1000 Hz).", "muestras", 100, 5000, 100,
          avanzado=True),
    Campo("DURACION", "Adquisición", "Duración de la grabación", "decimal", 120.0,
          "Protocolo: bolsa sostenida con los dedos 2 min. También se cambia en el panel de grabación.",
          "s", 10, 36000, 5),
    Campo("DURACION_ILIMITADA", "Adquisición", "Grabar sin límite", "bool", False,
          "La grabación sigue hasta que se aprieta Detener (modo monitor)."),
    Campo("SOBRESCRIBIR_ARCHIVOS", "Adquisición", "Sobrescribir archivos", "bool", False,
          "Si está desactivado, cada grabación usa el siguiente EMG_TestNN libre."),

    # ---------------- Filtrado ----------------
    Campo("MAINS_HZ", "Filtrado", "Frecuencia de la red eléctrica", "opcion", 50.0,
          "50 Hz en Chile. Se filtran sus armónicas 1×…9× por debajo de Nyquist.", "Hz",
          opciones=[50.0, 60.0], etiquetas_opciones=["50 Hz (Chile, Europa)", "60 Hz (EE. UU.)"]),
    Campo("NOTCH_Q", "Filtrado", "Factor Q de los notch", "decimal", 30.0, "", "", 1, 200, 1, avanzado=True),
    Campo("NOTCH_CASCADA", "Filtrado", "Notch en cascada por frecuencia", "entero", 2,
          "Notches idénticos encadenados por cada armónica.", "", 1, 4, 1, avanzado=True),
    Campo("BANDA_EMG_HZ", "Filtrado", "Banda EMG (pasa-banda Butterworth orden 4)", "rango", [25.0, 400.0],
          "", "Hz", 1, 499, 1, nombres=["Desde", "Hasta"]),
    Campo("SETTLING_S", "Filtrado", "Asentamiento del filtro", "decimal", 2.0,
          "Transitorio inicial del filtro que no se analiza.", "s", 0, 10, 0.5),
    Campo("MDF_WELCH_NPERSEG", "Filtrado", "Ventana Welch para la MDF", "entero", 500,
          "Muestras por segmento Welch dentro de cada bloque.", "muestras", 64, 2000, 1, avanzado=True),

    # ---------------- Calidad de señal ----------------
    Campo("ADC_CLIP_MIN", "Calidad de señal", "ADC mínimo (saturación)", "entero", 0, "", "ADC", 0, 1023, 1,
          avanzado=True),
    Campo("ADC_CLIP_MAX", "Calidad de señal", "ADC máximo (saturación)", "entero", 1023, "", "ADC", 0, 1023, 1,
          avanzado=True),
    Campo("QUALITY_LINE_HALF_BAND_HZ", "Calidad de señal", "Semi-banda de cada línea de red", "decimal", 2.0,
          "", "Hz", 0.5, 10, 0.5, avanzado=True),
    Campo("QUALITY_FLOOR_BAND_HZ", "Calidad de señal", "Banda del piso de ruido", "rango", [3.0, 10.0],
          "Distancia a la línea de red usada para estimar el piso local.", "Hz", 0, 50, 0.5,
          nombres=["Desde", "Hasta"], avanzado=True),
    Campo("MAINS_AMPLITUDE_LIMIT_COUNTS", "Calidad de señal", "Límite de ruido de red", "decimal", 100.0,
          "PROVISIONAL: RMS crudo máximo permitido en una línea de red.", "ADC", 1, 1000, 1),
    Campo("MDF_HIGH_CAUTION_HZ", "Calidad de señal", "MDF máxima plausible", "decimal", 200.0,
          "MDF de contracción mayor a este valor en el FDS = artefacto probable → bloque inválido.", "Hz",
          50, 450, 5),
    Campo("INVALID_BLOCKS_MAX_PCT", "Calidad de señal", "Máximo de bloques inválidos", "decimal", 20.0,
          "Si se supera, el ensayo no es válido.", "%", 0, 100, 1),

    # ---------------- Reposo y detección de actividad ----------------
    Campo("REST_CHECK_S", "Reposo y actividad", "Duración de la comprobación de reposo", "decimal", 15.0,
          "", "s", 5, 120, 1),
    Campo("REST_MAX_MIN_RATIO", "Reposo y actividad", "Razón máx/mín del RMS en reposo", "decimal", 4.0,
          "Si se supera, el reposo no es estable.", "×", 1, 20, 0.5),
    Campo("RMS_ACTIVE_K", "Reposo y actividad", "K del umbral de actividad", "decimal", 1.5,
          "Umbral activo = máx(mediana + K·SD, RATIO × mediana) del reposo.", "", 0, 10, 0.1),
    Campo("RMS_ACTIVE_MIN_RATIO", "Reposo y actividad", "RATIO mínimo del umbral de actividad", "decimal", 1.5,
          "", "×", 1, 10, 0.1),
    Campo("RMS_FALLBACK_INIT_S", "Reposo y actividad", "Inicio sin reposo (respaldo)", "decimal", 5.0,
          "Solo si no hubo comprobación de reposo.", "s", 1, 30, 1, avanzado=True),
    Campo("OFFLINE_ACTIVE_FRAC", "Reposo y actividad", "Fracción de actividad offline", "decimal", 0.3,
          "Reprocesamiento sin reposo: activo si RMS > fracción × percentil 90 del RMS.", "", 0.05, 1, 0.05,
          avanzado=True),

    # ---------------- Línea base ----------------
    Campo("BASELINE_SKIP_S", "Línea base", "Descartar al inicio de la contracción", "decimal", 2.0,
          "", "s", 0, 20, 0.5),
    Campo("BASELINE_ACTIVE_S", "Línea base", "Duración de la línea base", "decimal", 8.0,
          "Bloques activos, válidos y contiguos.", "s", 2, 60, 1),
    Campo("EPISODE_RESET_S", "Línea base", "Reposo que cierra un episodio", "decimal", 10.0,
          "Reposo continuo que cierra un episodio de contracción.", "s", 1, 120, 1),

    # ---------------- Criterio de fatiga ----------------
    Campo("SMOOTH_BLOCKS", "Criterio de fatiga", "Mediana móvil", "entero", 5,
          "Bloques de la mediana móvil de RMS y MDF.", "bloques", 1, 30, 1),
    Campo("CAIDA_METODO", "Criterio de fatiga", "Método de caída de MDF", "opcion", "ajuste",
          "", opciones=["ajuste", "mediana"],
          etiquetas_opciones=["Ajuste: recta robusta desde el inicio (4.6)", "Mediana de 5 bloques vs MDF0 (4.5)"]),
    Campo("AJUSTE_MIN_S", "Criterio de fatiga", "Datos mínimos para ROJO (ajuste)", "decimal", 30.0,
          "Con «ajuste», ROJO solo con al menos este tiempo de contracción ajustada.", "s", 5, 300, 1),
    Campo("MDF_DROP_AMARILLO", "Criterio de fatiga", "Caída de MDF para AMARILLO", "porcentaje", 0.04,
          "", "%", 0, 0.5, 0.005),
    Campo("MDF_DROP_ROJO", "Criterio de fatiga", "Caída de MDF para ROJO", "porcentaje", 0.05,
          "Debe confirmarse con pendiente significativa.", "%", 0, 0.5, 0.005),
    Campo("PROTOCOLO_CARGA_FIJA", "Criterio de fatiga", "Protocolo de carga fija", "bool", True,
          "Bolsa/pesa: un cambio de RMS no es cambio de fuerza sino de agarre o reparto de carga."),
    Campo("SLOPE_WINDOW_S", "Criterio de fatiga", "Ventana de la prueba de pendiente", "decimal", 20.0,
          "", "s", 5, 120, 1),
    Campo("SLOPE_MIN_BLOCKS", "Criterio de fatiga", "Bloques mínimos para la pendiente", "entero", 10,
          "", "bloques", 3, 60, 1),
    Campo("SLOPE_P", "Criterio de fatiga", "Significancia de la pendiente (p)", "decimal", 0.03,
          "", "", 0.001, 0.2, 0.001),
    Campo("ROJO_PERSIST_S", "Criterio de fatiga", "Persistencia de la caída para ROJO", "decimal", 7.0,
          "Método «mediana»: ROJO también si la caída se mantiene este tiempo.", "s", 1, 60, 1),
    Campo("ALERT_PERSIST_S", "Criterio de fatiga", "ROJO sostenido que dispara la alerta", "decimal", 3.0,
          "Producto: 30 s; ensayo de 1 min: 5 s.", "s", 0, 120, 1),
    Campo("FORCE_TOL", "Criterio de fatiga", "Tolerancia de fuerza", "porcentaje", 0.5,
          "|RMS/RMS0 − 1| mayor que esto marca RMS/FUERZA VARIABLE.", "%", 0, 2, 0.05),

    # ---------------- Regresión logística ----------------
    Campo("LOGIT_THETA", "Regresión logística (experimental)", "Coeficientes θ", "vector",
          [-3.672285, 10.495459, 16.193485], "P = σ(θ0 + θ1·(RMS/RMS0−1) + θ2·(1−MDF/MDF0)).", "",
          nombres=["θ0", "θ RMS", "θ MDF"], avanzado=True),
    Campo("LOGIT_UMBRAL", "Regresión logística (experimental)", "Umbral de P para ROJO", "decimal", 50.0,
          "AMARILLO con la mitad.", "%", 1, 99, 1),
    Campo("CRITERIO_ALERTA", "Regresión logística (experimental)", "Criterio de alerta", "opcion", "mdf",
          "", opciones=["mdf", "logistica"],
          etiquetas_opciones=["MDF (recomendado)", "Logística (no validada)"]),

    # ---------------- MVC ----------------
    Campo("MVC_S", "MVC", "Duración de cada contracción máxima", "decimal", 5.0, "", "s", 3, 30, 1),
    Campo("MVC_TRIALS", "MVC", "Número de ensayos", "entero", 3, "", "", 1, 10, 1),
    Campo("MVC_REST_S", "MVC", "Descanso entre ensayos", "decimal", 30.0, "", "s", 0, 300, 5),
    Campo("MVC_COUNTDOWN_S", "MVC", "Cuenta regresiva", "entero", 3, "", "s", 0, 10, 1),
    Campo("MVC_OBJETIVO_PCT", "MVC", "Fuerza objetivo durante el ensayo", "rango", [40.0, 60.0],
          "", "% MVC", 0, 100, 1, nombres=["Desde", "Hasta"]),

    # ---------------- Visualización ----------------
    Campo("TREND_INTERVAL_S", "Visualización", "Intervalo de tendencias (CSV)", "decimal", 5.0,
          "", "s", 1, 60, 1),
    Campo("RAW_WINDOW_S", "Visualización", "Ventana de la señal cruda", "entero", 5, "", "s", 1, 30, 1),
    Campo("BLOCK_WINDOW_S", "Visualización", "Ventana de RMS, MDF e índice", "entero", 60, "", "s", 10, 600, 5),
    Campo("PANEL_REFRESH_BLOCKS", "Visualización", "Refrescar el panel cada", "entero", 1,
          "Subir a 2–3 si el procesamiento es lento.", "bloques", 1, 10, 1, avanzado=True),
    Campo("MOSTRAR_LOGISTICA", "Visualización", "Mostrar P logística", "bool", False,
          "Sigue en los CSV aunque no se grafique (no validada)."),

    # ---------------- Confiabilidad ----------------
    Campo("ADC_A_UV", "Confiabilidad de la medición", "Conversión ADC → µV", "decimal", 3.3 / 1009 / 1024 * 1e6,
          "Sensor EMG BITalino: G = 1009, VCC = 3.3 V.", "µV/cuenta", 0.01, 100, 0.0001, avanzado=True),
    Campo("SNR_MIN", "Confiabilidad de la medición", "SNR mínima", "decimal", 10.0,
          "RMS0 / RMS de reposo mínimo para confiar en la MDF; con menos, la alerta se bloquea.", "×", 1, 100, 1),
    Campo("BASELINE_CV_MAX", "Confiabilidad de la medición", "CV máximo de la MDF en la línea base", "decimal", 10.0,
          "Si es mayor, la ventana se desliza.", "%", 1, 50, 0.5),
    Campo("BASELINE_MAX_WAIT_S", "Confiabilidad de la medición", "Espera máxima por una línea base estable",
          "decimal", 12.0, "Luego se acepta como RUIDOSA (sin alerta).", "s", 0, 120, 1),
    Campo("SEQ_IGNORAR_S", "Confiabilidad de la medición", "Ignorar saltos de secuencia iniciales", "decimal", 0.2,
          "Buffer residual del BITalino; no es pérdida.", "s", 0, 2, 0.1, avanzado=True),

    # ---------------- Pausas (de la app) ----------------
    Campo("PAUSA_FATIGA_MIN", "Pausas", "Duración de la pausa por fatiga", "decimal", 10.0,
          "Minutos que propone el aviso de fatiga.", "min", 1, 240, 1),
    Campo("SONIDO_ALERTA", "Pausas", "Sonido en el aviso de fatiga", "bool", True, ""),
    Campo("NOTIFICACION_ALERTA", "Pausas", "Notificación del navegador", "bool", True,
          "Avisa aunque la pestaña esté en segundo plano (el navegador pide permiso)."),
]

CAMPOS_POR_CLAVE = {c.clave: c for c in CAMPOS}

DESCANSOS_POR_DEFECTO = {
    "plantillas": [
        {"nombre": "Pausa activa", "duracion_min": 5},
        {"nombre": "Estiramiento", "duracion_min": 2},
        {"nombre": "Café", "duracion_min": 15},
    ]
}


def valores_por_defecto() -> dict:
    return {c.clave: copy.deepcopy(c.defecto) for c in CAMPOS}


def esquema() -> list[dict]:
    return [asdict(c) for c in CAMPOS]


def _a_numero(valor, entero=False):
    if isinstance(valor, bool):
        raise ValueError("se esperaba un número")
    numero = float(valor)
    if numero != numero:  # NaN
        raise ValueError("se esperaba un número")
    if entero:
        if abs(numero - round(numero)) > 1e-9:
            raise ValueError("se esperaba un número entero")
        return int(round(numero))
    return numero


def validar_valor(campo: Campo, valor):
    """Convierte y revisa un valor que llega desde la pantalla de Ajustes."""
    t = campo.tipo
    if t == "bool":
        if not isinstance(valor, bool):
            raise ValueError("se esperaba sí o no")
        return valor
    if t == "texto":
        texto = str(valor).strip()
        if not texto:
            raise ValueError("no puede quedar vacío")
        return texto
    if t == "opcion":
        for opcion in campo.opciones or []:
            if valor == opcion or (isinstance(opcion, float) and not isinstance(valor, str) and float(valor) == opcion):
                return opcion
        raise ValueError(f"opción no válida: {valor}")
    if t in ("rango", "vector"):
        if not isinstance(valor, (list, tuple)) or len(valor) != len(campo.defecto):
            raise ValueError(f"se esperaban {len(campo.defecto)} números")
        numeros = [_a_numero(v) for v in valor]
        if t == "rango":
            for n in numeros:
                _revisar_limites(campo, n)
            if numeros[0] >= numeros[1]:
                raise ValueError("el primer valor debe ser menor que el segundo")
        return numeros
    numero = _a_numero(valor, entero=(t == "entero"))
    _revisar_limites(campo, numero)
    return numero


def _revisar_limites(campo, numero):
    if campo.minimo is not None and numero < campo.minimo - 1e-12:
        raise ValueError(f"debe ser ≥ {campo.minimo:g}")
    if campo.maximo is not None and numero > campo.maximo + 1e-12:
        raise ValueError(f"debe ser ≤ {campo.maximo:g}")


def validar_conjunto(v: dict):
    """Reglas que dependen de varios parámetros (las mismas comprobaciones del notebook y algunas obvias)."""
    fs = int(round(1 / v["PERIODO"]))
    if v["CRITERIO_ALERTA"] not in ("mdf", "logistica"):
        raise ValueError("CRITERIO_ALERTA debe ser 'mdf' o 'logistica'.")
    if fs <= 2 * v["BANDA_EMG_HZ"][1]:
        raise ValueError(f"La banda {v['BANDA_EMG_HZ'][0]:g}–{v['BANDA_EMG_HZ'][1]:g} Hz requiere muestrear a "
                         f"más de {2 * v['BANDA_EMG_HZ'][1]:g} Hz.")
    if v["ADC_CLIP_MIN"] >= v["ADC_CLIP_MAX"]:
        raise ValueError("ADC mínimo debe ser menor que ADC máximo.")
    if v["MDF_DROP_AMARILLO"] > v["MDF_DROP_ROJO"]:
        raise ValueError("La caída para AMARILLO no puede ser mayor que la de ROJO.")
    if v["N"] < 64:
        raise ValueError("El bloque necesita al menos 64 muestras.")


class Parametros:
    """Vista de solo lectura de los parámetros, con los mismos nombres que el notebook."""

    def __init__(self, valores: dict):
        base = valores_por_defecto()
        base.update(valores)
        self._v = base
        self._v["BANDA_EMG_HZ"] = tuple(self._v["BANDA_EMG_HZ"])
        self._v["QUALITY_FLOOR_BAND_HZ"] = tuple(self._v["QUALITY_FLOOR_BAND_HZ"])
        self._v["MVC_OBJETIVO_PCT"] = tuple(self._v["MVC_OBJETIVO_PCT"])
        self._v["LOGIT_THETA"] = tuple(self._v["LOGIT_THETA"])
        self._v["FS"] = int(round(1 / self._v["PERIODO"]))
        self._v["MAINS_NOTCH_HZ"] = tuple(self._v["MAINS_HZ"] * k for k in range(1, 10))
        self._v["VERSION"] = VERSION_MOTOR

    def __getattr__(self, nombre):
        try:
            return self._v[nombre]
        except KeyError:
            raise AttributeError(nombre) from None

    def como_dict(self):
        return dict(self._v)


class AlmacenConfig:
    """config.json en la carpeta de datos: parámetros + plantillas de descanso."""

    def __init__(self, carpeta: Path):
        self.ruta = Path(carpeta) / "config.json"
        self._candado = threading.Lock()
        self.valores = valores_por_defecto()
        self.descansos = copy.deepcopy(DESCANSOS_POR_DEFECTO)
        self._leer()

    def _leer(self):
        if not self.ruta.exists():
            self.guardar()
            return
        try:
            datos = json.loads(self.ruta.read_text(encoding="utf-8"))
        except Exception:
            # Un config.json dañado no debe impedir abrir la app: se respalda y se empieza de cero.
            self.ruta.replace(self.ruta.with_suffix(".danado.json"))
            self.guardar()
            return
        for clave, valor in (datos.get("parametros") or {}).items():
            campo = CAMPOS_POR_CLAVE.get(clave)
            if campo is None:
                continue
            try:
                self.valores[clave] = validar_valor(campo, valor)
            except ValueError:
                pass
        if isinstance(datos.get("descansos"), dict):
            plantillas = datos["descansos"].get("plantillas")
            if isinstance(plantillas, list):
                self.descansos["plantillas"] = [
                    {"nombre": str(p["nombre"]), "duracion_min": float(p["duracion_min"])}
                    for p in plantillas if isinstance(p, dict) and "nombre" in p and "duracion_min" in p
                ]

    def guardar(self):
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        datos = {
            "_ayuda": "Ajustes de RSI Monitor (motor Ver 4.6). Se editan desde la app: Ajustes.",
            "parametros": self.valores,
            "descansos": self.descansos,
        }
        temporal = self.ruta.with_suffix(".tmp")
        temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
        temporal.replace(self.ruta)

    def actualizar(self, cambios: dict) -> dict:
        """Aplica cambios validados. Devuelve {clave: error} si alguno no es válido (y no guarda nada)."""
        with self._candado:
            nuevos = dict(self.valores)
            errores = {}
            for clave, valor in cambios.items():
                campo = CAMPOS_POR_CLAVE.get(clave)
                if campo is None:
                    errores[clave] = "parámetro desconocido"
                    continue
                try:
                    nuevos[clave] = validar_valor(campo, valor)
                except (ValueError, TypeError) as error:
                    errores[clave] = str(error)
            if not errores:
                try:
                    validar_conjunto(nuevos)
                except ValueError as error:
                    errores["_general"] = str(error)
            if errores:
                return errores
            self.valores = nuevos
            self.guardar()
            return {}

    def restaurar(self, claves: list[str] | None = None):
        with self._candado:
            defecto = valores_por_defecto()
            for clave in claves or list(defecto):
                if clave in defecto:
                    self.valores[clave] = defecto[clave]
            self.guardar()

    def parametros(self) -> Parametros:
        with self._candado:
            return Parametros(copy.deepcopy(self.valores))
