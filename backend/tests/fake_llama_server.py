#!/usr/bin/env python3
"""A stand-in for llama.cpp's llama-server, used by tests and UI previews (no GPU needed)."""
import argparse
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

p = argparse.ArgumentParser()
p.add_argument("-m")
p.add_argument("--host", default="127.0.0.1")
p.add_argument("--port", type=int, default=8081)
args, _ = p.parse_known_args()
if args.m and "broken" in args.m:
    print("error: failed to load model (fake)", flush=True)
    raise SystemExit(1)
print(f"fake llama-server loading {args.m}", flush=True)
if args.m and "slow" in args.m:
    time.sleep(3)  # a big model that takes a while to load


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/health":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        last = body["messages"][-1]["content"]
        system = next((m["content"] for m in body["messages"] if m["role"] == "system"), "")
        reply = f"You said: {last}. " + ("(I follow my character.) " if system else "") + "This is a **fake** reply."
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        if last.startswith("[Continue"):
            reply = "and that is how the story ends."
        if last.startswith("Character idea:"):
            reply = ('Sure! ```json {"name": "Brakka", "avatar": "🔨", "description": "A grumpy elf blacksmith.", '
                     '"system_prompt": "You are Brakka, a grumpy elf blacksmith.", "greeting": "What do you want?", '
                     '"look": "elf, male, burly, short black hair, soot-stained leather apron"} ```')
        words = reply.split(" ")
        limit = body.get("max_tokens") or 10_000
        finish = "length" if len(words) > limit else "stop"
        thinks = (body.get("chat_template_kwargs") or {}).get("enable_thinking", True)
        chunks = ([{"reasoning_content": "Thinking about it..."}] if thinks else []) + [{"content": w + " "} for w in words[:limit]]
        for n, d in enumerate(chunks):
            if "please crash" in last and n == 2:
                print("CUDA error: out of memory (fake)", flush=True)
                os._exit(1)
            self.wfile.write(f"data: {json.dumps({'choices': [{'delta': d}]})}\n\n".encode())
            self.wfile.flush()
            time.sleep(0.03)
        end = {"choices": [{"delta": {}, "finish_reason": finish}]}
        self.wfile.write(f"data: {json.dumps(end)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")


ThreadingHTTPServer((args.host, args.port), H).serve_forever()
