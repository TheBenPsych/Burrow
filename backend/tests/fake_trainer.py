"""Stand-in for kohya-ss sdxl_train_network.py: prints the same kind of output and writes a tiny LoRA file.

FAKE_TRAIN_DELAY (seconds per step), FAKE_TRAIN_FAIL=oom|oom_fast|spill_fast|crash change what it does.
"""

import json
import os
import struct
import sys
import time
from pathlib import Path

args = dict(a[2:].split("=", 1) for a in sys.argv[1:] if a.startswith("--") and "=" in a)
flags = {a[2:] for a in sys.argv[1:] if a.startswith("--") and "=" not in a}
out_dir = Path(args["output_dir"])
steps = int(args.get("max_train_steps", 10))
delay = float(os.environ.get("FAKE_TRAIN_DELAY", "0.002"))
fail = os.environ.get("FAKE_TRAIN_FAIL", "")

dataset = Path(args["dataset_config"]).read_text()
img_dir = Path(dataset.split('image_dir = "')[1].split('"')[0])
captions = sorted(img_dir.glob("*.txt"))
Path(os.environ.get("FAKE_TRAIN_SEEN", out_dir.parent / "seen.json")).write_text(json.dumps({
    "args": args, "flags": sorted(flags), "captions": [c.read_text() for c in captions],
    "images": len(captions), "base_exists": Path(args["pretrained_model_name_or_path"]).exists()}))

print("INFO     loading model for process 0/1", flush=True)
print("INFO     Building U-Net", flush=True)
print("INFO     caching latents.", flush=True)
sys.stderr.write("100%|##########| 3/3 [00:00<00:00, 10.00it/s]\n")
print("INFO     caching Text Encoder outputs...", flush=True)
if fail == "crash":
    print("Traceback (most recent call last):\nModuleNotFoundError: No module named 'library'", flush=True)
    sys.exit(1)
for i in range(1, steps + 1):
    if (fail == "oom" or (fail == "oom_fast" and "gradient_checkpointing" not in flags)) and i == 3:
        print("torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 2.00 GiB", flush=True)
        sys.exit(1)
    if fail == "spill_fast" and "gradient_checkpointing" not in flags and i >= 2:
        time.sleep(0.5)  # a full card on Windows: no error, just very slow steps
    left = int((steps - i) * max(delay, 0.01))
    sys.stderr.write(f"\rsteps:  {i * 100 // steps:3d}%|###       | {i}/{steps} [00:01<{left // 60:02d}:{left % 60:02d},  "
                     f"1.50s/it, avr_loss=0.{900 - i % 100:03d}]")
    sys.stderr.flush()
    time.sleep(delay)
sys.stderr.write("\n")
print("INFO     saving model", flush=True)
out_dir.mkdir(parents=True, exist_ok=True)
header = json.dumps({"lora_unet_down_blocks_0_attn.lora_down.weight": {"dtype": "F16", "shape": [1],
                                                                        "data_offsets": [0, 2]}}).encode()
(out_dir / f"{args['output_name']}.safetensors").write_bytes(struct.pack("<Q", len(header)) + header + b"\0\0")
every = int(args.get("save_every_n_steps", 0) or 0)
for k in range(every, steps, every) if every else []:  # the saves made along the way
    (out_dir / f"{args['output_name']}-step{k:08d}.safetensors").write_bytes(struct.pack("<Q", len(header)) + header + b"\0\0")
print("INFO     model saved.", flush=True)
