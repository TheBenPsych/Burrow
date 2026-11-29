# Developing Burrow

## Layout
```
backend/burrow/      FastAPI app (Python 3.12)
  main.py            HTTP API + serves the built UI
  llm.py             starts/stops llama-server as a child process (one model at a time)
  fit.py, gguf.py    VRAM estimates (reads GGUF metadata)
  hf.py              Hugging Face search + file grouping
  downloads.py       background downloads with resume
  db.py              SQLite (chats, characters, settings, installed models)
  gpu.py             nvidia-smi reader
backend/tests/       pytest suite + fake llama-server and fake Hub for running without a GPU/internet
frontend/            React + Vite UI (TypeScript)
docker/Dockerfile    UI build stage + app layered on ghcr.io/ggml-org/llama.cpp:server-cuda12-bNNNN
docker-compose.yml   one service, GPU reservation, volumes burrow-data and burrow-models
*.bat                Windows launchers (CRLF line endings, see .gitattributes)
```

## Run without a GPU (dev)
```bash
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements-dev.txt
.venv/bin/python -m pytest -q backend/tests
(cd frontend && npm ci && npm run build)
# fake engine + fake Hub:
python3 backend/tests/fake_hub.py 9999 &
cd backend && BURROW_DATA_DIR=/tmp/b/data BURROW_MODELS_DIR=/tmp/b/models \
  LLAMA_SERVER_BIN="$PWD/tests/fake_llama_server.py" BURROW_HF_ENDPOINT=http://127.0.0.1:9999 \
  BURROW_STATIC_DIR=../frontend/dist ../.venv/bin/python -m burrow   # http://localhost:7700
```

## Updating llama.cpp
Bump `LLAMA_IMAGE` in `docker/Dockerfile` to a newer `server-cuda12-bNNNN` tag, check the server README at that
build for flag changes (`llm.py` passes `-m -c -ngl --parallel --jinja --no-webui --cache-ram`), and note it in
the CHANGELOG.

## Rules
- Never commit models, `.db` files or anything under `data/` or `models/`.
- Every stage: tests pass, CHANGELOG + ROADMAP + README updated, "How to test" checklist for Ben.
