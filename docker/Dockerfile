# Burrow app image.
# Built on top of llama.cpp's official CUDA server image, so the chat engine is ready to go.
ARG LLAMA_IMAGE=ghcr.io/ggml-org/llama.cpp:server-cuda12-b12843

# ---- 1. build the web UI ----
FROM node:22-alpine AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- 2. the app ----
FROM ${LLAMA_IMAGE}
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv /opt/venv
COPY backend/requirements.txt /tmp/requirements.txt
RUN /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt

COPY backend/burrow /opt/burrow/burrow
COPY --from=ui /ui/dist /opt/burrow/static

ENV PATH=/opt/venv/bin:$PATH \
    BURROW_STATIC_DIR=/opt/burrow/static \
    BURROW_DATA_DIR=/data \
    BURROW_MODELS_DIR=/models \
    BURROW_PORT=7700 \
    LLAMA_SERVER_BIN=/app/llama-server \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility
WORKDIR /opt/burrow
EXPOSE 7700
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7700/api/health')"
ENTRYPOINT ["python3", "-m", "burrow"]
