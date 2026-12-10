"""
Motor de procesamiento y de fatiga — copia de bitalino_codigo Ver 4.6 (celdas 5, 6 y 7).

La matemática es la del notebook, línea por línea. Lo único que cambia:
  * las constantes se leen de `p` (app.parametros.Parametros) en lugar de variables globales,
    para que se puedan editar desde Ajustes;
  * MotorFatiga tiene `pausado` (durante un descanso no se dispara la alerta) y `rearmar()`
    (después del descanso la alerta vuelve a estar disponible). Con pausado=False y sin
    rearmar, el comportamiento es idéntico al del notebook (ver tests/test_equivalencia.py).
"""

from __future__ import annotations

import math
import statistics
from collections import deque

import numpy as np
from scipy.signal import butter, iirnotch, sosfilt, sosfilt_zi, tf2sos, welch
from scipy.stats import linregress, theilslopes, t as t_student

# ---------------------------------------------------------------- celda 5: procesamiento


class ProcesadorEMG:
    """Cascada de notches (todas las armónicas de red) + pasa-banda 25–400 Hz.
    El estado del filtro se conserva entre bloques."""

    def __init__(self, fs, p):
        self.p = p
        self.fs = float(fs)
        nyquist = self.fs / 2
        secciones = [
            tf2sos(*iirnotch(f, Q=p.NOTCH_Q, fs=self.fs))
            for f in p.MAINS_NOTCH_HZ if f < nyquist
            for _ in range(p.NOTCH_CASCADA)
        ]
        pasa_banda = butter(4, p.BANDA_EMG_HZ, btype="bandpass", fs=self.fs, output="sos")
        self.sos = np.vstack((*secciones, pasa_banda))
        self.estado = None
        self.ultima_filtrada = np.array([], dtype=float)

    def procesar(self, valores):
        x = np.asarray(valores, dtype=float)
        if x.size < 64:
            raise ValueError("Bloque demasiado corto para análisis espectral.")
        if self.estado is None:
            self.estado = sosfilt_zi(self.sos) * x[0]
        y, self.estado = sosfilt(self.sos, x, zi=self.estado)
        self.ultima_filtrada = y
        rms = float(np.sqrt(np.mean(y ** 2)))
        return rms, frecuencia_mediana(y, self.fs, self.p)


def frecuencia_mediana(y, fs, p):
    nperseg = min(len(y), p.MDF_WELCH_NPERSEG)
    f, pot = welch(y, fs=fs, window="hann", nperseg=nperseg,
                   noverlap=nperseg // 2, detrend="constant", scaling="density")
    banda = (f >= p.BANDA_EMG_HZ[0]) & (f <= p.BANDA_EMG_HZ[1])
    f, pot = f[banda], pot[banda]
    total = float(np.sum(pot))
    if total <= 0 or f.size == 0:
        return float("nan")
    acumulada = np.cumsum(pot)
    i = min(int(np.searchsorted(acumulada, total / 2)), f.size - 1)
    if i == 0:
        return float(f[0])
    fraccion = (total / 2 - acumulada[i - 1]) / pot[i] if pot[i] > 0 else 0.0
    return float(f[i - 1] + fraccion * (f[i] - f[i - 1]))


def evaluar_calidad(valores, fs, p):
    """Clipping y amplitud de las líneas de red en la señal cruda."""
    x = np.asarray(valores, dtype=float)
    clipped = int(np.count_nonzero((x <= p.ADC_CLIP_MIN) | (x >= p.ADC_CLIP_MAX)))
    nperseg = min(x.size, max(64, int(round(fs))))
    f, pot = welch(x, fs=fs, nperseg=nperseg, noverlap=nperseg // 2,
                   detrend="constant", scaling="density")
    paso = f[1] - f[0]
    lineas, razones = {}, {}
    for hz in p.MAINS_NOTCH_HZ:
        d = np.abs(f - hz)
        cerca = d <= max(p.QUALITY_LINE_HALF_BAND_HZ, paso)
        piso = (d >= p.QUALITY_FLOOR_BAND_HZ[0]) & (d <= p.QUALITY_FLOOR_BAND_HZ[1])
        lineas[hz] = float(np.sqrt(np.sum(pot[cerca]) * paso)) if np.any(cerca) else 0.0
        piso_local = float(np.median(pot[piso])) if np.any(piso) else 0.0
        razones[hz] = float(np.max(pot[cerca])) / piso_local if piso_local > 0 and np.any(cerca) else float("nan")
    return {
        "clipped": clipped,
        "clipped_pct": 100.0 * clipped / x.size,
        "line_rms": lineas,
        "peak_ratio": razones,
        "mains_max": max(lineas.values()) if lineas else 0.0,
    }


def robust_sd(valores):
    if not valores:
        return float("nan")
    mediana = statistics.median(valores)
    return 1.4826 * statistics.median([abs(v - mediana) for v in valores])


def umbral_actividad(mediana, sd, p):
    return max(mediana + p.RMS_ACTIVE_K * sd, p.RMS_ACTIVE_MIN_RATIO * mediana)


def calibrar_reposo(valores, fs, p):
    """Calcula RMS de reposo por bloques de 1 s (tras SETTLING_S) y decide PASS/WARN."""
    valores = np.asarray(valores, dtype=float)
    proc = ProcesadorEMG(fs, p)
    tam = int(round(fs))
    rms_bloques, filtrada = [], []
    for inicio in range(0, len(valores) - 63, tam):
        bloque = valores[inicio:inicio + tam]
        rms, _ = proc.procesar(bloque)
        if inicio / fs >= p.SETTLING_S:
            rms_bloques.append(rms)
            filtrada.extend(proc.ultima_filtrada.tolist())
    cal = evaluar_calidad(valores, fs, p)
    mediana = statistics.median(rms_bloques) if rms_bloques else None
    sd = robust_sd(rms_bloques) if rms_bloques else None
    razon = (max(rms_bloques) / min(rms_bloques)
             if rms_bloques and min(rms_bloques) > 0 else float("inf"))
    lineas_ok = cal["mains_max"] <= p.MAINS_AMPLITUDE_LIMIT_COUNTS
    estable = bool(rms_bloques) and razon <= p.REST_MAX_MIN_RATIO
    motivos = []
    if cal["clipped"]:
        motivos.append("hay muestras saturadas (clipping)")
    if not lineas_ok:
        motivos.append("ruido de red supera el límite provisional")
    if not estable:
        motivos.append("el reposo no es estable (¿se movió o contrajo el músculo?)")
    if mediana is None:
        motivos.append("no hubo bloques válidos")
    fraccion_red = float("nan")
    if len(filtrada) >= 64:
        f, pot = welch(np.asarray(filtrada), fs=fs, nperseg=min(len(filtrada), tam))
        en_banda = (f >= p.BANDA_EMG_HZ[0]) & (f <= p.BANDA_EMG_HZ[1])
        cerca = np.zeros_like(en_banda)
        for hz in p.MAINS_NOTCH_HZ:
            cerca |= np.abs(f - hz) <= 5.0
        if pot[en_banda].sum() > 0:
            fraccion_red = float(pot[en_banda & cerca].sum() / pot[en_banda].sum())
    return {
        "ok": not motivos, "motivos": motivos, "mediana": mediana, "sd": sd,
        "razon_max_min": razon, "calidad": cal, "fraccion_red": fraccion_red,
        "umbral": umbral_actividad(mediana, sd, p) if mediana is not None else None,
    }


# ---------------------------------------------------------------- celda 6: motor de fatiga


def sigmoide(z):
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


def pendiente_relativa(puntos, referencia, p):
    """Regresión lineal valor~tiempo. Devuelve (pendiente %/min respecto a referencia, p, error estándar %/min)."""
    if len(puntos) < p.SLOPE_MIN_BLOCKS or not referencia:
        return float("nan"), float("nan"), float("nan")
    tiempos, valores = zip(*puntos)
    if max(tiempos) - min(tiempos) <= 0:
        return float("nan"), float("nan"), float("nan")
    lr = linregress(tiempos, valores)
    escala = 60.0 / referencia * 100.0
    return lr.slope * escala, lr.pvalue, lr.stderr * escala


class MotorFatiga:
    """Procesa los bloques de 1 s y mantiene el estado del semáforo (ver docstring del notebook)."""

    def __init__(self, p, reposo=None, mvc_rms=None, umbral_actividad_fijo=None, exigir_reposo=True,
                 rms_reposo=None):
        self.p = p
        self.reposo = reposo
        self.mvc_rms = mvc_rms
        self.umbral_fijo = umbral_actividad_fijo
        self.exigir_reposo = exigir_reposo
        self.fallback = []
        self.rms0 = None
        self.mdf0 = None
        self.base = deque()             # (rms, mdf) de bloques activos contiguos
        self.base_busqueda_t = 0.0
        self.base_cv_mdf = float("nan")
        self.base_ruidosa = False
        if rms_reposo is None and reposo is not None:
            rms_reposo = reposo.get("mediana")
        self.rms_reposo = rms_reposo
        self.snr = float("nan")
        self.confiable = True
        self.motivos_no_confiable = []
        self.contraccion_t = 0.0
        self.inactivo_t = 0.0
        self.recientes = deque(maxlen=p.SMOOTH_BLOCKS)
        self.ventana = deque()
        self.episodio = []
        self.serie = []                 # (t, MDF) desde el inicio de la contracción (incluye línea base)
        self.ajuste = None              # (pendiente, intercepto, t_inicio) de la última recta robusta
        self.rojo_t = 0.0
        self.critico_t = 0.0
        self.alerta = False
        self.t_alerta = None
        self.estado = "—"
        self.n_episodios = 1
        # --- agregado por la app ---
        self.pausado = False            # durante un descanso no se dispara la alerta
        self.t_alertas = []             # todas las alertas de la sesión

    # --- agregado por la app ---
    def rearmar(self):
        """Después de un descanso, la alerta vuelve a estar disponible (la línea base se mantiene)."""
        self.alerta = False
        self.critico_t = 0.0

    @property
    def reposo_ok(self):
        return (not self.exigir_reposo) or (self.reposo is not None and self.reposo["ok"])

    def umbral(self):
        if self.umbral_fijo is not None:
            return self.umbral_fijo
        if self.reposo is not None and self.reposo.get("umbral") is not None:
            return self.reposo["umbral"]
        return None

    def _actividad(self, rms):
        p = self.p
        u = self.umbral()
        if u is not None:
            return rms > u
        n_init = max(1, math.ceil(p.RMS_FALLBACK_INIT_S))
        if len(self.fallback) < n_init:
            self.fallback.append(rms)
            return False
        u = umbral_actividad(statistics.median(self.fallback), robust_sd(self.fallback), p)
        activo = rms > u
        if not activo:
            self.fallback = (self.fallback + [rms])[-60:]
        return activo

    def _nuevo_episodio(self):
        self.contraccion_t = 0.0
        self.recientes.clear()
        self.ventana.clear()
        self.episodio = []
        self.serie = []
        self.ajuste = None
        self.rojo_t = 0.0
        self.critico_t = 0.0
        self.n_episodios += 1

    def actualizar(self, t, rms, mdf, asentamiento, valido, duracion):
        p = self.p
        nan = float("nan")
        r = {"activo": False, "rms_rel": nan, "caida_mdf": nan, "pend_ventana": nan,
             "p_ventana": nan, "pend_episodio": nan, "p_episodio": nan,
             "p_logit": nan, "estado": "—", "alerta_nueva": False, "motivo": "", "marcas": []}
        if asentamiento:
            r["motivo"] = "asentamiento del filtro"
            return r
        activo = bool(math.isfinite(rms) and self._actividad(rms))
        r["activo"] = activo
        if not activo:
            self.inactivo_t += duracion
            self.critico_t = 0.0
            if self.rms0 is None:
                self.base.clear()       # la línea base debe ser contigua
            if self.inactivo_t >= p.EPISODE_RESET_S and self.contraccion_t > 0:
                self._nuevo_episodio()
            r["motivo"] = "reposo / músculo inactivo"
            return r
        self.inactivo_t = 0.0
        self.contraccion_t += duracion
        if not self.reposo_ok:
            r["motivo"] = "comprobación de reposo no PASS: índice suprimido"
            return r
        if not valido or not (math.isfinite(mdf) and rms > 0 and mdf > 0):
            r["motivo"] = "bloque inválido (clipping / artefacto)"
            r["estado"] = self.estado
            return r
        if self.contraccion_t <= p.BASELINE_SKIP_S + 1e-9:
            r["motivo"] = "inicio de contracción (descartado)"
            return r
        self.serie.append((t, mdf))
        if self.rms0 is None:
            n_base = max(1, int(round(p.BASELINE_ACTIVE_S / duracion)))
            self.base.append((rms, mdf))
            while len(self.base) > n_base:
                self.base.popleft()
            self.base_busqueda_t += duracion
            if len(self.base) < n_base:
                r["motivo"] = f"línea base {len(self.base)}/{n_base} s"
                return r
            mdfs = [m for _, m in self.base]
            cv = 100 * statistics.pstdev(mdfs) / statistics.mean(mdfs)
            if cv > p.BASELINE_CV_MAX and self.base_busqueda_t < p.BASELINE_ACTIVE_S + p.BASELINE_MAX_WAIT_S - 1e-9:
                r["motivo"] = f"línea base inestable (CV MDF {cv:.0f} %): buscando ventana estable"
                return r
            self.rms0 = statistics.median(r_ for r_, _ in self.base)
            self.mdf0 = statistics.median(mdfs)
            self.base_cv_mdf = cv
            self.base_ruidosa = cv > p.BASELINE_CV_MAX
            if self.rms_reposo:
                self.snr = self.rms0 / self.rms_reposo
            self.motivos_no_confiable = []
            if self.base_ruidosa:
                self.motivos_no_confiable.append(f"línea base ruidosa (CV MDF {cv:.0f} %)")
            if math.isfinite(self.snr) and self.snr < p.SNR_MIN:
                self.motivos_no_confiable.append(
                    f"señal débil (RMS0 {self.rms0 * p.ADC_A_UV:.0f} µV = {self.snr:.1f}× reposo)")
            self.confiable = not self.motivos_no_confiable
            self.estado = "VERDE"
            r["estado"] = "VERDE"
            r["motivo"] = (f"línea base lista: RMS0={self.rms0:.1f}, MDF0={self.mdf0:.1f} Hz"
                           + ("" if self.confiable else " — NO CONFIABLE: " + "; ".join(self.motivos_no_confiable)))
            return r

        # --- Métricas tras la línea base ---
        self.recientes.append((rms, mdf))
        self.ventana.append((t, mdf))
        while self.ventana and t - self.ventana[0][0] > p.SLOPE_WINDOW_S:
            self.ventana.popleft()
        self.episodio.append((t, mdf))
        rms_s = statistics.median(v[0] for v in self.recientes)
        mdf_s = statistics.median(v[1] for v in self.recientes)
        rms_rel = rms_s / self.rms0 - 1.0
        caida = 1.0 - mdf_s / self.mdf0
        ajuste_listo = False
        if p.CAIDA_METODO == "ajuste" and len(self.serie) >= p.SLOPE_MIN_BLOCKS:
            # Recta robusta (Theil-Sen) de la MDF desde el inicio de la contracción.
            xs, ys = zip(*self.serie)
            pendiente, intercepto, _, _ = theilslopes(ys, xs)
            mdf_ini = intercepto + pendiente * xs[0]
            if mdf_ini > 0:
                caida = 1.0 - (intercepto + pendiente * t) / mdf_ini
                self.ajuste = (pendiente, intercepto, xs[0])
                ajuste_listo = (xs[-1] - xs[0]) >= p.AJUSTE_MIN_S - 1e-9
        serie_pend = self.serie if p.CAIDA_METODO == "ajuste" else self.episodio
        pv, pv_p, _ = pendiente_relativa(list(self.ventana), self.mdf0, p)
        pe, pe_p, _ = pendiente_relativa(serie_pend, self.mdf0, p)
        sig_v = math.isfinite(pv) and pv < 0 and pv_p < p.SLOPE_P
        sig_e = math.isfinite(pe) and pe < 0 and pe_p < p.SLOPE_P
        p_logit = 100.0 * sigmoide(p.LOGIT_THETA[0] + p.LOGIT_THETA[1] * rms_rel + p.LOGIT_THETA[2] * caida)

        self.rojo_t = self.rojo_t + duracion if caida >= p.MDF_DROP_ROJO else 0.0
        if p.CAIDA_METODO == "ajuste":
            rojo_ok = ajuste_listo and sig_e
        else:
            rojo_ok = sig_v or sig_e or self.rojo_t >= p.ROJO_PERSIST_S
        if caida >= p.MDF_DROP_ROJO and rojo_ok:
            estado_mdf = "ROJO"
        elif caida >= p.MDF_DROP_AMARILLO or (sig_e if p.CAIDA_METODO == "ajuste" else sig_v):
            estado_mdf = "AMARILLO"
        else:
            estado_mdf = "VERDE"
        estado_logit = ("ROJO" if p_logit >= p.LOGIT_UMBRAL
                        else "AMARILLO" if p_logit >= p.LOGIT_UMBRAL / 2 else "VERDE")
        estado = estado_mdf if p.CRITERIO_ALERTA == "mdf" else estado_logit
        if not self.confiable:
            if estado == "ROJO":
                estado = "AMARILLO"     # sin medición confiable no se declara fatiga crítica
            r["marcas"].append("NO_CONFIABLE")

        self.critico_t = self.critico_t + duracion if estado == "ROJO" else 0.0
        if (self.confiable and not self.alerta and not self.pausado
                and self.critico_t >= p.ALERT_PERSIST_S - 1e-9):
            self.alerta = True
            self.t_alerta = t if self.t_alerta is None else self.t_alerta
            self.t_alertas.append(t)
            r["alerta_nueva"] = True

        if abs(rms_rel) > p.FORCE_TOL:
            r["marcas"].append("RMS_VARIABLE" if p.PROTOCOLO_CARGA_FIJA else "FUERZA_VARIABLE")
        if self.mvc_rms:
            pct = 100 * rms / self.mvc_rms
            if not p.MVC_OBJETIVO_PCT[0] <= pct <= p.MVC_OBJETIVO_PCT[1]:
                r["marcas"].append("FUERA_OBJETIVO_MVC")

        self.estado = estado
        r.update(rms_rel=rms_rel, caida_mdf=caida, pend_ventana=pv, p_ventana=pv_p,
                 pend_episodio=pe, p_episodio=pe_p, p_logit=p_logit, estado=estado,
                 motivo=f"criterio {p.CRITERIO_ALERTA}" + (
                     "" if self.confiable else " (no confiable: " + "; ".join(self.motivos_no_confiable) + ")"))
        return r

    def instantanea(self):
        """Estado del motor para la interfaz."""
        return {
            "rms0": self.rms0, "mdf0": self.mdf0, "snr": self.snr, "confiable": self.confiable,
            "motivos_no_confiable": list(self.motivos_no_confiable), "reposo_ok": self.reposo_ok,
            "alerta": self.alerta, "t_alerta": self.t_alerta, "t_alertas": list(self.t_alertas),
            "ajuste": list(self.ajuste) if self.ajuste else None, "estado": self.estado,
            "base_cv_mdf": self.base_cv_mdf, "base_ruidosa": self.base_ruidosa,
            "n_episodios": self.n_episodios, "pausado": self.pausado, "mvc_rms": self.mvc_rms,
            "umbral": self.umbral(),
        }


COLUMNAS_BLOQUES = [
    ("Time (s)", "t"), ("RMS (ADC)", "rms"), ("MDF (Hz)", "mdf"), ("Settling", "asentamiento"),
    ("Active", "activo"), ("Valid", "valido"), ("RMS rel. baseline (%)", "rms_rel_pct"),
    ("MDF drop (%)", "caida_pct"), ("MDF slope 20s (%/min)", "pend_ventana"),
    ("MDF slope 20s p", "p_ventana"), ("MDF slope episode (%/min)", "pend_episodio"),
    ("MDF slope episode p", "p_episodio"), ("Logistic P fatigue (%)", "p_logit"),
    ("State", "estado"), ("Alert", "alerta"), ("RMS (%MVC)", "mvc_pct"),
    ("Quality flag", "calidad"), ("Reason", "motivo"),
]


def procesar_bloque(p, procesador, motor, valores, t_inicio, fs):
    """Procesa un bloque crudo y devuelve un diccionario con todas las columnas."""
    rms, mdf = procesador.procesar(valores)
    cal = evaluar_calidad(valores, fs, p)
    marcas = []
    if cal["clipped"]:
        marcas.append(f"CLIPPED:{cal['clipped']}")
    if cal["mains_max"] > p.MAINS_AMPLITUDE_LIMIT_COUNTS:
        marcas.append("MAINS_WARN")
    asentamiento = t_inicio < p.SETTLING_S
    if math.isfinite(mdf) and mdf >= p.MDF_HIGH_CAUTION_HZ and not asentamiento:
        marcas.append("MDF_HIGH")
    valido = cal["clipped"] == 0 and "MDF_HIGH" not in marcas
    duracion = len(valores) / fs
    t = t_inicio + duracion / 2
    r = motor.actualizar(t, rms, mdf, asentamiento, valido, duracion)
    if r["activo"]:
        marcas.extend(r["marcas"])
    else:
        marcas = [m for m in marcas if m != "MDF_HIGH"]  # MDF alta en reposo no tiene significado
    return {
        "t": t, "rms": rms, "mdf": mdf, "asentamiento": asentamiento, "activo": r["activo"],
        "valido": valido, "rms_rel_pct": 100 * r["rms_rel"], "caida_pct": 100 * r["caida_mdf"],
        "pend_ventana": r["pend_ventana"], "p_ventana": r["p_ventana"],
        "pend_episodio": r["pend_episodio"], "p_episodio": r["p_episodio"],
        "p_logit": r["p_logit"], "estado": r["estado"], "alerta": motor.alerta,
        "alerta_nueva": r["alerta_nueva"],
        "mvc_pct": 100 * rms / motor.mvc_rms if motor.mvc_rms else float("nan"),
        "calidad": ";".join(marcas) if marcas else "OK", "motivo": r["motivo"],
        "mains_max": cal["mains_max"],
    }


def fila_csv(fila):
    salida = []
    for _, clave in COLUMNAS_BLOQUES:
        v = fila[clave]
        salida.append(round(v, 4) if isinstance(v, float) and math.isfinite(v) else v)
    return salida


# ---------------------------------------------------------------- celda 7: resumen y gráfico

ORDEN_ESTADO = {"—": 0, "VERDE": 1, "AMARILLO": 2, "ROJO": 3}
COLOR_ESTADO = {"—": "#d1d5db", "VERDE": "#16a34a", "AMARILLO": "#eab308", "ROJO": "#dc2626"}


def resumen_ensayo(p, filas, motor, nombre="", perdidas=0):
    contraccion = [f for f in filas if f["activo"] and not f["asentamiento"]]
    invalidos = [f for f in contraccion if not f["valido"]]
    post = [f for f in filas if math.isfinite(f["caida_pct"])]
    pct_invalidos = 100 * len(invalidos) / len(contraccion) if contraccion else float("nan")
    res = {
        "nombre": nombre, "s_contraccion": len(contraccion), "pct_invalidos": pct_invalidos,
        "rms0": motor.rms0, "mdf0": motor.mdf0, "cv_mdf_base": motor.base_cv_mdf,
        "pend_mdf": float("nan"), "ic_mdf": float("nan"), "p_mdf": float("nan"),
        "pend_rms": float("nan"), "p_rms": float("nan"),
        "caida_final": float("nan"), "rms_final": float("nan"),
        "estado_max": max((f["estado"] for f in filas), key=ORDEN_ESTADO.get, default="—"),
        "t_alerta": motor.t_alerta, "p_logit_final": float("nan"), "perdidas": perdidas,
        "snr": motor.snr, "confiable": motor.confiable, "base_ruidosa": motor.base_ruidosa,
        "caida_ajuste": float("nan"), "t_alertas": list(motor.t_alertas),
        "motivos_no_confiable": list(motor.motivos_no_confiable),
    }
    if motor.mdf0 and len(post) >= p.SLOPE_MIN_BLOCKS:
        pm, pp, se = pendiente_relativa([(f["t"], f["mdf"]) for f in post], motor.mdf0, p)
        pr, prp, _ = pendiente_relativa([(f["t"], f["rms"]) for f in post], motor.rms0, p)
        tcrit = t_student.ppf(0.975, len(post) - 2)
        res.update(pend_mdf=pm, p_mdf=pp, ic_mdf=tcrit * se, pend_rms=pr, p_rms=prp)
    if post:
        ult = post[-p.SMOOTH_BLOCKS:]
        res["caida_final"] = statistics.median(f["caida_pct"] for f in ult)
        res["rms_final"] = statistics.median(f["rms_rel_pct"] for f in ult)
        res["p_logit_final"] = statistics.median(f["p_logit"] for f in ult)

    fuerza_variable = (math.isfinite(res["pend_rms"]) and res["p_rms"] < p.SLOPE_P
                       and abs(res["pend_rms"]) > 25) or (
        math.isfinite(res["rms_final"]) and abs(res["rms_final"]) > 100 * p.FORCE_TOL)
    sentido_fuerza = ("bajó" if math.isfinite(res["pend_rms"]) and res["pend_rms"] < 0 else "subió")
    if motor.ajuste and p.CAIDA_METODO == "ajuste":
        pend_a, int_a, t0_a = motor.ajuste
        t_fin = filas[-1]["t"] if filas else t0_a
        ini_a = int_a + pend_a * t0_a
        res["caida_ajuste"] = 100 * (1 - (int_a + pend_a * t_fin) / ini_a) if ini_a > 0 else float("nan")
    nota_rms = ""
    if p.PROTOCOLO_CARGA_FIJA:
        nota_rms = (f"; el RMS {sentido_fuerza} ({res['pend_rms']:+.0f} %/min) con carga fija: "
                    "posible cambio de agarre o reparto de carga a otros músculos")
    pend_sig = (math.isfinite(res["pend_mdf"]) and res["pend_mdf"] < 0 and res["p_mdf"] < p.SLOPE_P)
    if len(contraccion) < p.BASELINE_SKIP_S + p.BASELINE_ACTIVE_S:
        veredicto = (f"NO VÁLIDO: no se detectó una contracción sostenida "
                     f"({len(contraccion)} s activos). Normal en un ensayo de control.")
    elif pct_invalidos > p.INVALID_BLOCKS_MAX_PCT:
        veredicto = (f"NO VÁLIDO: {pct_invalidos:.0f}% de bloques con clipping/artefacto "
                     "(revisar contacto de electrodos y ganancia).")
    elif motor.mdf0 is None:
        veredicto = "NO CONCLUYENTE: no se completó la línea base."
    elif math.isfinite(res["snr"]) and res["snr"] < 2.0:
        veredicto = (f"NO VÁLIDO: no se detectó contracción (RMS0 = {res['snr']:.1f}× el reposo). "
                     "Normal en un ensayo de control.")
    elif math.isfinite(res["snr"]) and res["snr"] < p.SNR_MIN:
        veredicto = (f"NO CONCLUYENTE: señal débil (RMS0 = {motor.rms0 * p.ADC_A_UV:.0f} µV, "
                     f"{res['snr']:.1f}× el reposo; mínimo {p.SNR_MIN:g}×). Revisar colocación sobre el FDS.")
    elif motor.base_ruidosa:
        veredicto = (f"NO CONCLUYENTE: línea base inestable (CV MDF {res['cv_mdf_base']:.0f} %); "
                     "revisar electrodos y mantener la fuerza estable al inicio.")
    elif not math.isfinite(res["pend_mdf"]):
        veredicto = "NO CONCLUYENTE: contracción demasiado corta tras la línea base."
    elif pend_sig and res["caida_final"] >= 100 * p.MDF_DROP_AMARILLO:
        veredicto = "FATIGA: caída significativa de la MDF"
        if p.PROTOCOLO_CARGA_FIJA:
            veredicto += (nota_rms + "." if fuerza_variable else " con RMS estable.")
        else:
            veredicto += (f" — ATENCIÓN: la fuerza también {sentido_fuerza}, confirmar." if fuerza_variable
                          else " sin cambio relevante de fuerza.")
    elif pend_sig:
        veredicto = (f"POSIBLE FATIGA INCIPIENTE: la MDF baja {res['pend_mdf']:+.1f} %/min (p = {res['p_mdf']:.3g}) "
                     f"pero la caída final es {res['caida_final']:.1f} % (< {100 * p.MDF_DROP_AMARILLO:g} %)")
        if p.PROTOCOLO_CARGA_FIJA:
            veredicto += (nota_rms + "." if fuerza_variable else ".")
        else:
            veredicto += (f"; la fuerza {sentido_fuerza} (RMS {res['pend_rms']:+.0f} %/min), confirmar."
                          if fuerza_variable else ".")
    elif fuerza_variable and p.PROTOCOLO_CARGA_FIJA:
        veredicto = (f"SIN FATIGA DETECTABLE en la MDF{nota_rms}.")
    elif fuerza_variable:
        veredicto = (f"NO CONCLUYENTE: la fuerza {sentido_fuerza} (RMS "
                     f"{res['pend_rms']:+.0f} %/min) sin caída de MDF; repetir con fuerza constante.")
    else:
        veredicto = "SIN FATIGA DETECTABLE en este ensayo."
    res["veredicto"] = veredicto
    return res


def graficar_ensayo(p, filas, motor, res, titulo, archivo_png):
    """Mismo gráfico que graficar_ensayo() del notebook, guardado como PNG (sin mostrarlo)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    if not filas:
        return
    t = np.array([f["t"] for f in filas])
    rms = np.array([f["rms"] for f in filas])
    mdf = np.array([f["mdf"] for f in filas])
    activo = np.array([f["activo"] and f["valido"] for f in filas])
    fig, ejes = plt.subplots(3, 1, figsize=(11, 8), sharex=True, constrained_layout=True)
    ax1, ax2, ax3 = ejes
    ax1.plot(t, rms, color="#9ca3af", lw=1, label="todos")
    ax1.plot(np.where(activo, t, np.nan), np.where(activo, rms, np.nan), "o-", ms=3, color="#2563eb",
             label="activos válidos")
    if motor.rms0:
        ax1.axhline(motor.rms0, ls="--", color="#2563eb", lw=1, label="RMS0")
    ax1.set_ylabel("RMS (ADC)")
    ax1.legend(fontsize=8, loc="upper left")
    ax2.plot(np.where(activo, t, np.nan), np.where(activo, mdf, np.nan), "o-", ms=3, color="#7c3aed")
    if motor.mdf0:
        ax2.axhline(motor.mdf0, ls="--", color="#7c3aed", lw=1, label="MDF0")
        ax2.axhline(motor.mdf0 * (1 - p.MDF_DROP_AMARILLO), ls=":", color=COLOR_ESTADO["AMARILLO"],
                    label=f"−{100 * p.MDF_DROP_AMARILLO:g} %")
        ax2.axhline(motor.mdf0 * (1 - p.MDF_DROP_ROJO), ls=":", color=COLOR_ESTADO["ROJO"],
                    label=f"−{100 * p.MDF_DROP_ROJO:g} %")
    if motor.ajuste and p.CAIDA_METODO == "ajuste":
        pend_a, int_a, t0_a = motor.ajuste
        tx = np.array([t0_a, t[-1]])
        ax2.plot(tx, int_a + pend_a * tx, color="#111827", lw=1.5, label="recta robusta")
    if motor.mdf0:
        ax2.legend(fontsize=8, loc="upper left")
    ax2.set_ylabel("MDF (Hz)")
    for f in filas:
        ax3.axvspan(f["t"] - 0.5, f["t"] + 0.5, ymin=0, ymax=0.12, color=COLOR_ESTADO.get(f["estado"], "#d1d5db"),
                    lw=0)
    if p.MOSTRAR_LOGISTICA:
        ax3.plot(t, [f["p_logit"] for f in filas], color="#111827", lw=1.2, label="P logística (%, no validada)")
        ax3.axhline(p.LOGIT_UMBRAL, color="#6b7280", ls=":", lw=1)
    ax3.plot(t, [f["caida_pct"] for f in filas], color="#7c3aed", lw=1.2,
             label="caída MDF (%, recta robusta)" if p.CAIDA_METODO == "ajuste" else "caída MDF (%)")
    ax3.axhline(100 * p.MDF_DROP_ROJO, color=COLOR_ESTADO["ROJO"], ls=":", lw=1)
    ax3.axhline(100 * p.MDF_DROP_AMARILLO, color=COLOR_ESTADO["AMARILLO"], ls=":", lw=1)
    for t_al in res.get("t_alertas") or ([res["t_alerta"]] if res.get("t_alerta") is not None else []):
        for ax in ejes:
            ax.axvline(t_al, color=COLOR_ESTADO["ROJO"], lw=1.5)
    ax3.set_ylim(-20, 100 if p.MOSTRAR_LOGISTICA else 50)
    ax3.set_ylabel("%")
    ax3.set_xlabel("Tiempo (s)  — franja inferior: semáforo")
    ax3.legend(fontsize=8, loc="upper left")
    for ax in ejes:
        ax.grid(alpha=0.3)
    fig.suptitle(f"{titulo}  [Ver {p.VERSION}]\n{res['veredicto']}", fontsize=10)
    fig.savefig(archivo_png, dpi=110)
    plt.close(fig)
