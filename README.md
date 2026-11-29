# 🦊 Burrow

**Your own private AI studio that lives on your PC.** Chat with AI characters, write stories, and (soon) make
pictures and videos, all in one simple app. No node graphs, no command lines, no cloud.

> **Status:** Stage 1 of 7 is done: chat, characters and the model manager. See [ROADMAP.md](ROADMAP.md).

---

## What it does today

- 💬 **Chat** like ChatGPT, with replies that stream in word by word, a Stop button, edit, retry and full history.
- 🎭 **Characters**: save a personality once (who they are, how they talk, how they say hello) and start chats with them.
- 📦 **Model manager**: search Hugging Face, see each file's size and **whether it fits your GPU before you download**,
  download with a progress bar (cancel and resume any time), check for updates, delete.
- 🛡️ **Freeze protection**: only one chat model is loaded at a time, Burrow refuses to load anything that would overfill
  your graphics card, and it always keeps 1.5 GB of VRAM free for Windows.
- 🖼 Models that leave room for an image model at the same time are marked, ready for story mode in Stage 4.

## Built for

Windows 10/11 with an NVIDIA graphics card (made and tuned for an **RTX 3090 24 GB**, 32 GB RAM) and
**Docker Desktop** using WSL 2.

---

## Install (first time, about 20 minutes)

### Step 1: Check you have the basics
1. **Docker Desktop** is installed and says **"Engine running"** in its window.
2. Your **NVIDIA driver** is recent: open the **NVIDIA App** (or GeForce Experience), go to **Drivers**,
   install any update, then restart your PC.

### Step 2: Get Burrow onto your PC (with GitHub Desktop)
1. Download **GitHub Desktop** from https://desktop.github.com and install it.
2. Open it and sign in with your GitHub account.
3. Click **File → Clone repository…**
4. Click the **GitHub.com** tab, pick **TheBenPsych/Burrow**, and click **Clone**.
   (It saves to `Documents\GitHub\Burrow` unless you choose somewhere else.)

**No GitHub Desktop? Use a ZIP instead:**
1. Go to https://github.com/TheBenPsych/Burrow while signed in to GitHub.
2. Click the green **Code** button, then **Download ZIP**.
3. Right-click the ZIP in your Downloads folder, click **Extract All…**, and pick a place like `Documents\Burrow`.

### Step 3: Start it
1. Open the Burrow folder (in GitHub Desktop: **Repository → Show in Explorer**).
2. Double-click **`Start Burrow.bat`**.
   - If Windows shows "Windows protected your PC", click **More info → Run anyway**.
3. The first start downloads about 4 GB and builds Burrow. That takes **5–15 minutes**. Later starts take seconds.
4. Your browser opens **http://localhost:7700**. That's Burrow. Bookmark it.

### Step 4: Get your first chat model
1. In Burrow, click **Models → Get chat models**.
2. Search for something (try the quick buttons like **story** or **uncensored**), click a result.
3. Click the orange **Download** button next to the ⭐ file. It's the best pick for your GPU.
4. When it says **✓ Installed**, go to **Chat**, pick a character, click **Load**, and start typing.

---

## Everyday use

| To… | Do this |
| --- | --- |
| Start Burrow | Double-click **Start Burrow.bat** |
| Stop Burrow and free your GPU | Double-click **Stop Burrow.bat** (your chats and models are kept) |
| Free the GPU but keep Burrow open | Click **Unload** at the top of the chat |
| Get the newest Burrow | **GitHub Desktop:** click **Fetch origin**, then **Pull origin**, then double-click **Start Burrow.bat**. **ZIP:** run **Stop Burrow.bat**, delete the old Burrow folder, download and extract the new ZIP the same way, then double-click **Start Burrow.bat**. Your chats and models are kept either way. |
| Something broke | Double-click **Burrow Logs.bat**, copy the text, and paste it to Claude |

### Words you'll see
- **Model**: the AI "brain" file. Bigger = smarter but needs more VRAM.
- **VRAM**: your graphics card's memory (24 GB on a 3090). The bar at the bottom left shows how full it is.
- **Q4_K_M, Q6_K, Q8_0…**: the same model squeezed to different sizes. Q4_K_M is the usual sweet spot.
- **Memory (context)**: how much of the conversation the model remembers at once. 8k is a good default; more uses more VRAM.

## Where your stuff is kept

Chats, characters, settings and downloaded models are stored inside Docker (in volumes named `burrow-data` and
`burrow-models`), which makes models load much faster than from a normal Windows folder. They survive restarts and
updates. Nothing is ever uploaded anywhere.

---

## How it works (for the curious)

| Part | What it is | Why |
| --- | --- | --- |
| Chat engine | [llama.cpp](https://github.com/ggml-org/llama.cpp) `llama-server`, build b12843 (CUDA 12) | The engine Ollama and LM Studio are built on. Burrow starts and stops it directly, so unloading really frees the GPU. |
| Image & video engine (Stage 2+) | [ComfyUI](https://github.com/comfyanonymous/ComfyUI), hidden | The best open engine for SDXL, Flux and video. Burrow builds the workflows for you, so you never see a node. |
| App | Python (FastAPI) + a React web page | Small, fast, easy to keep updated. |
| Packaging | Docker Compose with GPU access | Nothing messy is installed on Windows. |

Developer notes are in [docs/DEVELOPING.md](docs/DEVELOPING.md).
