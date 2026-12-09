# Burrow app image.
# Built on top of llama.cpp's official CUDA server image, so the chat engine is ready to go.
ARG LLAMA_IMAGE=ghcr.io/ggml-org/llama.cpp:server-cuda12-b12973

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
# Ubuntu packages, tolerant of bad connections: https instead of plain http, retries and timeouts, and if the main
# Ubuntu server can't be reached, backup mirrors (some networks can't reach archive.ubuntu.com at all).
# The base image already has the certificates https needs.
RUN set -e; \
    printf 'Acquire::Retries "3";\nAcquire::http::Timeout "20";\nAcquire::https::Timeout "20";\n' \
      > /etc/apt/apt.conf.d/80-burrow-retries; \
    srcs=""; \
    for f in /etc/apt/sources.list /etc/apt/sources.list.d/*.sources /etc/apt/sources.list.d/*.list; do \
      if [ -f "$f" ] && grep -q 'ubuntu\.com' "$f"; then cp "$f" "$f.orig"; srcs="$srcs $f"; fi; \
    done; \
    ok=""; \
    for mirror in https://archive.ubuntu.com https://mirrors.edge.kernel.org http://mirror.math.princeton.edu/pub \
                  http://archive.ubuntu.com; do \
      echo "Getting Ubuntu packages from $mirror ..."; \
      for f in $srcs; do \
        sed -e "s#http://\(archive\|security\)\.ubuntu\.com#$mirror#g" "$f.orig" > "$f"; \
      done; \
      if apt-get update && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates curl; then \
        ok=1; break; \
      fi; \
      echo "That didn't work, trying the next server."; \
    done; \
    for f in $srcs; do mv "$f.orig" "$f"; done; \
    rm -rf /var/lib/apt/lists/*; \
    if [ -z "$ok" ]; then echo "Couldn't reach any Ubuntu package server. Check your internet connection and try again."; exit 1; fi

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

# ---- 4. the LoRA trainer: kohya-ss sd-scripts (LoRA training tab). Its own venv, but it borrows ComfyUI's PyTorch
# (a .pth file adds ComfyUI's packages after its own), so it doesn't download 3 GB of PyTorch again. If it can't be
# installed, Burrow still builds and works; the training page then says the trainer is missing.
ARG SD_SCRIPTS_VERSIONS="v0.13.1 v0.13.0 v0.12.3 v0.11.1"
RUN set -e; ok=""; \
    for v in ${SD_SCRIPTS_VERSIONS}; do \
      if curl -fsSL --retry 5 --retry-delay 10 --retry-all-errors -o /tmp/sd-scripts.tgz \
           "https://github.com/kohya-ss/sd-scripts/archive/refs/tags/${v}.tar.gz"; then ok="$v"; break; fi; \
      echo "sd-scripts $v isn't there, trying the next version."; \
    done; \
    if [ -z "$ok" ]; then echo "Couldn't download the LoRA trainer. Burrow works without it."; exit 0; fi; \
    mkdir -p /opt/sd-scripts && tar -xzf /tmp/sd-scripts.tgz -C /opt/sd-scripts --strip-components=1 && rm /tmp/sd-scripts.tgz; \
    echo "$ok" > /opt/sd-scripts/BURROW_VERSION; \
    cd /opt/sd-scripts; \
    sed -i 's/^opencv-python==/opencv-python-headless==/' requirements.txt; \
    if python3 -m venv /opt/train-venv \
       && site="$(/opt/train-venv/bin/python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')" \
       && /opt/comfy-venv/bin/python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])' > "$site/zz-comfy-torch.pth" \
       && /opt/train-venv/bin/pip install --no-cache-dir -r requirements.txt -c /opt/comfy-torch.txt \
       && /opt/train-venv/bin/python -c "import torch, accelerate, diffusers, transformers, safetensors, library.train_util; print('LoRA trainer ready, sd-scripts $ok, torch', torch.__version__)"; then \
      true; \
    else \
      echo "The LoRA trainer couldn't be installed. Burrow works without it."; rm -rf /opt/train-venv /opt/sd-scripts; \
    fi

RUN python3 -m venv /opt/venv
# ---- 5. the locked browser for "Browser use" (v0.45.0): Chromium's small headless browser. Rarely changes, so it
# has its own layer. If it can't be installed, Burrow still builds and works; the Browser page then says so.
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers
RUN /opt/venv/bin/pip install --no-cache-dir playwright==1.63.0 \
    && (/opt/venv/bin/playwright install --with-deps --only-shell chromium \
        || echo "The browser couldn't be installed. Burrow works without it.") \
    && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt /tmp/requirements.txt
RUN /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt

COPY backend/burrow /opt/burrow/burrow
COPY backend/comfy_nodes /opt/burrow/comfy_nodes
COPY docker-compose.yml /opt/burrow/docker-compose.yml
COPY CHANGELOG.md /opt/burrow/CHANGELOG.md
COPY --from=ui /ui/dist /opt/burrow/static

ENV PATH=/opt/venv/bin:$PATH \
    BURROW_STATIC_DIR=/opt/burrow/static \
    BURROW_DATA_DIR=/data \
    BURROW_MODELS_DIR=/models \
    BURROW_PORT=7700 \
    LLAMA_SERVER_BIN=/app/llama-server \
    BURROW_COMFY_DIR=/opt/comfyui \
    BURROW_COMFY_PYTHON=/opt/comfy-venv/bin/python \
    BURROW_TRAINER_DIR=/opt/sd-scripts \
    BURROW_TRAINER_PYTHON=/opt/train-venv/bin/python \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility
# lets the updater tidy away old copies of Burrow (and only Burrow) after a successful update
LABEL burrow.app="1"
WORKDIR /opt/burrow
EXPOSE 7700
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7700/api/health')"
ENTRYPOINT ["python3", "-m", "burrow"]
