# RSI Monitor — App web con el algoritmo Ver 4.6

App local que detecta fatiga muscular del antebrazo con un BITalino (EMG de superficie),
usando el algoritmo del notebook **bitalino_codigo Ver 4.6**: filtros notch en cascada +
pasa-banda 25–400 Hz, RMS y MDF por bloque de 1 s, semáforo VERDE/AMARILLO/ROJO con la
recta robusta de la MDF y alerta de fatiga sostenida.

> Resultado experimental, no validado clínicamente. **No es un diagnóstico médico.**

- **Frontend:** Next.js 15 + React 19 + TypeScript (exportado como archivos estáticos).
- **Backend:** Python 3.10.11, FastAPI + Uvicorn, WebSocket para el tiempo real.
- **Empaquetado:** `compilar.ipynb` (compila y abre la app) y `Dockerfile`.

## Abrir la app

1. Instalen **Python 3.10.11** y **Node.js 20+** (https://nodejs.org).
2. Abran `compilar.ipynb` en Jupyter con el kernel de Python 3.10.11 y ejecuten las celdas en orden.
3. La app se abre en http://127.0.0.1:8000. La celda 5 la cierra.

Sin Node.js también funciona: la carpeta `backend/static` trae la interfaz ya compilada.

**A mano (desarrollo):**

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000      # API + interfaz compilada
# en otra terminal, para editar la interfaz con recarga automática:
cd frontend && npm install && npm run dev        # http://localhost:3000 (usa la API en :8000)
```

**Docker:** `docker compose up --build` → http://localhost:8000. Docker Desktop en Windows
y macOS no ve el Bluetooth del equipo, así que ahí sirve para el simulador. En Linux se puede
pasar el puerto con `--device /dev/rfcomm0`.

## Cómo se usa

1. **Conexión** (panel izquierdo): elijan *BITalino* y el puerto (COM5, `/dev/tty.bitalino`…),
   o *Buscar solo* para probar los puertos Bluetooth que encuentre. *Simulador* sirve para
   probar sin hardware. El punto verde late mientras el BITalino responde; si se corta, la
   app reintenta sola (se puede desactivar en Ajustes).
2. **Protocolo**, en orden:
   1. *Comprobar reposo*: 15 s con el antebrazo relajado. Da PASS/WARN y el umbral de actividad.
   2. *Calibrar MVC* (opcional): 3 contracciones máximas. Habilita el %MVC y la marca FUERA_OBJETIVO_MVC.
   3. *Iniciar grabación*: elijan la duración (1, 2, 5, 10, 30 min, un valor exacto o **sin límite**).
      Mientras graba se puede sumar 1 minuto o pasar a sin límite.
3. **Semáforo y lecturas**: el mismo estado y texto que el panel en vivo de la Ver 4.6
   (incluye "ALERTA: PAUSA ACTIVA" y "(señal no confiable)").
4. **Gráficos**: señal cruda (últimos 5 s), RMS por bloque con RMS0, MDF por bloque con MDF0,
   umbrales y recta robusta, e índice de fatiga (caída de MDF, P logística opcional) con la
   franja del semáforo y las alertas. *Todo* muestra la grabación completa.
5. **Aviso de fatiga**: un pop-up que queda encima de todo invita a tomar una pausa
   (5/10/15 min) o a posponer 5 min. Suena un aviso y, si se activan, llega una
   notificación del navegador. Durante la pausa la alerta no se dispara; al terminar se rearma.
6. **Resumen**: al terminar, el veredicto de `resumen_ensayo()` y los archivos para descargar.
7. **Grabaciones**: lista de ensayos, descarga de archivos y *Ver análisis* (reprocesa el
   `_crudo.csv` con los ajustes actuales, como la celda 11 del notebook).
8. **Pausas**: tomar una pausa cuando quieran, editar plantillas e historial.
9. **Ajustes**: todas las constantes de la celda de configuración de la Ver 4.6, agrupadas
   igual, con buscador, valores por defecto y *Restaurar valores del notebook*. Los cambios
   se aplican en la próxima medición.

## Archivos que se guardan (`datos/`)

| Archivo | Contenido |
|---|---|
| `grabaciones/EMG_TestNN_crudo.csv` | Muestras crudas (`Time (s), Seq, EMG raw (ADC), Settling`) |
| `grabaciones/EMG_TestNN_bloques.csv` | Una fila por bloque de 1 s (mismas columnas que la Ver 4.6) |
| `grabaciones/EMG_TestNN.csv` | Tendencias cada `TREND_INTERVAL_S` |
| `grabaciones/EMG_TestNN_resumen.png` | El gráfico de `graficar_ensayo()` |
| `grabaciones/EMG_TestNN_resumen.json` | Resumen, reposo, MVC y los parámetros usados |
| `config.json` | Ajustes |
| `descansos.json`, `uso_diario.json` | Historial de pausas y tiempo medido por día |

## Estructura

```
RSI_Monitor_v46/
├─ compilar.ipynb            instala, compila la interfaz, prueba y abre la app
├─ Dockerfile, docker-compose.yml
├─ referencia/               notebook Ver 4.6 original (lo usan las pruebas)
├─ backend/
│  ├─ app/
│  │  ├─ motor.py            procesamiento, MotorFatiga, resumen y gráfico (copia de la Ver 4.6)
│  │  ├─ parametros.py       constantes de la Ver 4.6 + descripción para Ajustes + config.json
│  │  ├─ dispositivo.py      BITalino con límite de tiempo, simulador de la Ver 4.6, puertos
│  │  ├─ servicio.py         conexión/latido/reconexión, reposo, MVC, grabación, alertas, pausas
│  │  ├─ grabaciones.py      nombres de archivo, listado y reprocesamiento offline
│  │  ├─ descansos.py        pausas y reloj de uso
│  │  ├─ hub.py              difusión por WebSocket
│  │  └─ main.py             rutas FastAPI
│  ├─ tests/                 equivalencia con el notebook y flujo completo con el simulador
│  └─ static/                interfaz compilada
└─ frontend/                 Next.js (app/, components/, lib/)
```

## Fidelidad con el notebook

`backend/app/motor.py` copia la matemática de las celdas 5–7. Las constantes se leen de los
Ajustes en vez de variables globales. Lo único agregado al motor es `pausado` (sin alerta
durante una pausa) y `rearmar()` (después de la pausa). Sin pausas, el resultado es idéntico:
`tests/test_equivalencia.py` ejecuta las celdas del notebook y compara bloque por bloque
(criterio `mdf` con `ajuste` y `mediana`, y `logistica`).

Nota: la celda de configuración del notebook dice `VERSION = "4.7"` en su encabezado. La app
usa sus valores tal cual y muestra "Ver 4.6", que es el nombre del archivo.

## Pruebas

```bash
cd backend && python -m pytest -q
```
