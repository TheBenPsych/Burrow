# What Burrow is built on, and the licences

Burrow's own code lives in this repository. Burrow does not ship the engines or any AI model inside its installer:
it downloads them to your PC when you ask for them. Each one keeps its own licence. This list covers the main pieces.
It is a plain summary, not legal advice.

| Piece | What Burrow uses it for | Licence |
| --- | --- | --- |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | Chat engine | MIT |
| [ComfyUI](https://github.com/comfyanonymous/ComfyUI) | Picture, clip and music engine (runs hidden, as its own program) | GPL-3.0 |
| [ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) | Smaller picture model files | Apache-2.0 |
| [kohya sd-scripts](https://github.com/kohya-ss/sd-scripts) | Training a look (SDXL) | Apache-2.0 |
| [Musubi Tuner](https://github.com/kohya-ss/musubi-tuner) | Training a look (Z-Image) | Apache-2.0 |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | Speech to text | MIT |
| [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) | Read aloud | Apache-2.0 |
| [OpenCV](https://opencv.org) (YuNet, SFace) | Finding and comparing faces | Apache-2.0 |
| [SearXNG](https://github.com/searxng/searxng) | Private web search | AGPL-3.0 |
| [FastAPI](https://github.com/fastapi/fastapi), [React](https://react.dev), [three.js](https://threejs.org) | The app itself | MIT |

## AI models

Every chat, picture, clip, voice and music model has its own licence, set by whoever made it. Some are free for any
use (for example Apache-2.0 models such as Qwen4, Z-Image and Wan 2.2). Others allow personal use only or limit
commercial use (for example the FLUX "dev" family). The model's page on Hugging Face or Civitai shows its licence.
Check it before you sell or publish what a model made.
