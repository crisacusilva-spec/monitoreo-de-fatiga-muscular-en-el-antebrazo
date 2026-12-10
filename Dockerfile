# RSI Monitor (motor Ver 4.6) — interfaz Next.js + backend FastAPI en un solo contenedor.
#
#   docker build -t rsi-monitor .
#   docker run --rm -p 8000:8000 -v "$(pwd)/datos:/datos" rsi-monitor
#   → http://localhost:8000
#
# Docker Desktop (Windows/macOS) no puede ver los puertos COM/Bluetooth del equipo:
# ahí el contenedor sirve para el simulador. En Linux se puede pasar el puerto:
#   docker run --rm -p 8000:8000 --device /dev/rfcomm0 -v "$(pwd)/datos:/datos" rsi-monitor
# Con el BITalino real en Windows/macOS, usen compilar.ipynb (corre directo en el equipo).

# ---------- 1) interfaz ----------
FROM node:22-slim AS interfaz
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------- 2) backend ----------
FROM python:3.10.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg \
    RSI_DATOS=/datos \
    RSI_STATIC=/app/static
# libbluetooth-dev y gcc: el paquete bitalino depende de PyBluez-bitalino, que se compila.
RUN apt-get update \
 && apt-get install -y --no-install-recommends gcc libbluetooth-dev \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt .
# Si PyBluez no compila, se instala todo lo demás: el simulador funciona igual.
RUN pip install --no-cache-dir -r requirements.txt \
 || (grep -v '^bitalino' requirements.txt > sin_bitalino.txt && pip install --no-cache-dir -r sin_bitalino.txt)
COPY backend/app ./app
COPY --from=interfaz /frontend/out ./static
VOLUME /datos
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/estado')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
