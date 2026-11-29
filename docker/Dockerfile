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

# ---- 2. the app (on top of the chat engine) ----
FROM ${LLAMA_IMAGE}
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_RETRIES=10 PIP_DEFAULT_TIMEOUT=120
# Ubuntu's package servers over https (some networks block plain http on port 80), with retries and timeouts so a
# flaky connection doesn't fail the whole update. The base image already has the certificates https needs.
RUN set -e; \
    for f in /etc/apt/sources.list /etc/apt/sources.list.d/*.sources /etc/apt/sources.list.d/*.list; do \
      if [ -f "$f" ]; then sed -i 's#http://\(archive\|security\)\.ubuntu\.com#https://\1.ubuntu.com#g' "$f"; fi; \
    done; \
    printf 'Acquire::Retries "5";\nAcquire::http::Timeout "30";\nAcquire::https::Timeout "30";\n' \
      > /etc/apt/apt.conf.d/80-burrow-retries; \
    ok=""; \
    for try in 1 2 3; do \
      if apt-get update && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates curl; then \
        ok=1; break; \
      fi; \
      echo "Downloading Ubuntu packages failed (try $try of 3). Trying again in 20 seconds..."; sleep 20; \
    done; \
    rm -rf /var/lib/apt/lists/*; \
    if [ -z "$ok" ]; then echo "Couldn't reach Ubuntu's package servers. Check your internet connection and try again."; exit 1; fi

# ---- 3. the image engine: ComfyUI, hidden (Burrow starts it only when you make pictures) ----
# PyTorch built for CUDA 12.8 works with any recent NVIDIA driver (same family as the chat engine).
# These layers rarely change, so updates of Burrow itself stay quick.
ARG COMFY_VERSION=0.46.0
ARG TORCH_INDEX=https://download.pytorch.org/whl/cu128
RUN python3 -m venv /opt/comfy-venv \
    && /opt/comfy-venv/bin/pip install --no-cache-dir torch torchvision --index-url ${TORCH_INDEX} \
    && /opt/comfy-venv/bin/pip freeze | grep -iE '^(torch|torchvision)==' > /opt/comfy-torch.txt
RUN curl -fsSL --retry 5 --retry-delay 10 --retry-all-errors "https://github.com/comfyanonymous/ComfyUI/archive/refs/tags/v${COMFY_VERSION}.tar.gz" | tar -xz -C /opt \
    && mv "/opt/ComfyUI-${COMFY_VERSION}" /opt/comfyui \
    && /opt/comfy-venv/bin/pip install --no-cache-dir -r /opt/comfyui/requirements.txt -c /opt/comfy-torch.txt \
    && /opt/comfy-venv/bin/python -c "import torch, torchvision; print('torch', torch.__version__, 'cuda', torch.version.cuda)"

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
    BURROW_COMFY_DIR=/opt/comfyui \
    BURROW_COMFY_PYTHON=/opt/comfy-venv/bin/python \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility
WORKDIR /opt/burrow
EXPOSE 7700
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7700/api/health')"
ENTRYPOINT ["python3", "-m", "burrow"]
