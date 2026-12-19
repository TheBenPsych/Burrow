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
p.add_argument("--slot-save-path", default="")  # v0.57.0: save and load what was read
args, _ = p.parse_known_args()
BUSY_SEEN: set[str] = set()  # v0.90.7: asks that already got one "memory busy" error
import sys  # noqa: E402
if os.environ.get("FAKE_LLAMA_ARGS"):  # tests read the command line the engine was started with
    with open(os.environ["FAKE_LLAMA_ARGS"], "w") as _f:
        json.dump(sys.argv[1:], _f)
if args.m and "nospec" in args.m and "--spec-type" in sys.argv:
    print("error: speculative decoding not supported for this model (fake)", flush=True)
    raise SystemExit(1)
if args.m and "strata" in args.m:  # v0.83.6: a kind of model this engine doesn't know
    print("0.00.174.683 E llama_model_load: error loading model: unknown model architecture: 'strata-ple'", flush=True)
    print("0.00.174.691 E llama_model_load_from_file_impl: failed to load model", flush=True)
    raise SystemExit(1)
if args.m and "broken" in args.m:
    print("error: failed to load model (fake)", flush=True)
    raise SystemExit(1)
print(f"fake llama-server loading {args.m}", flush=True)
if args.m and "slow" in args.m:
    time.sleep(3)  # a big model that takes a while to load


def artifact_reply(last: str, model: str) -> str:
    """Pretend to be a model that follows Burrow's artifact / pick-list format (for tests and UI previews)."""
    low = last.lower()
    who = os.path.basename(model)
    if "ideas" in low:
        return ("Here are three directions to choose from. Click one to pick it.\n\n"
                '<artifact id="story-ideas" type="html" title="Pick a story idea">\n<!doctype html><html><head><style>'
                "body{font-family:system-ui;margin:0;padding:24px;background:#1d1b19;color:#eee}"
                ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:14px}"
                ".c{background:#2a2622;border-radius:14px;padding:16px}.c h3{margin:0 0 6px}"
                "button{margin-top:10px;background:#e07a3f;color:#fff;border:0;border-radius:8px;padding:8px 12px;cursor:pointer}"
                "</style></head><body><h2>Which story?</h2><div class=grid>"
                "<div class=c><h3>The lighthouse</h3><p>A keeper finds a letter from the future.</p>"
                "<button onclick=\"burrow.send('Let us write The lighthouse')\">Pick this</button></div>"
                "<div class=c><h3>Fox market</h3><p>A night market run by foxes.</p>"
                "<button onclick=\"burrow.send('Let us write Fox market')\">Pick this</button></div>"
                "<div class=c><h3>Last train</h3><p>The final train out of a sinking city.</p>"
                "<button onclick=\"burrow.send('Let us write Last train')\">Pick this</button></div>"
                "</div></body></html>\n</artifact>")
    if "diagram" in low:
        return ("Here's the flow as a diagram.\n\n<artifact id=\"flow\" type=\"mermaid\" title=\"How Burrow swaps\">\n"
                "flowchart LR\n  A[You send a message] --> B{Chat model loaded?}\n  B -- yes --> C[Reply]\n"
                "  B -- no --> D[Load it] --> C\n</artifact>")
    if any(k in low for k in ("page", "html", "app", "mockup", "header")):
        color = "#2f6fdf" if "blue" in low else "#e07a3f"
        return (f"Here's a first version (written by {who}).\n\n"
                '<artifact id="landing-page" type="html" title="Bakery landing page">\n'
                "<!doctype html>\n<html><head><title>Bakery</title><style>\n"
                f"body{{font-family:Georgia,serif;margin:0;background:#fff8ef;color:#3b2a1a}}\n"
                f"header{{background:{color};color:#fff;padding:48px 24px;text-align:center}}\n"
                "main{padding:24px;max-width:640px;margin:auto}\nbutton{font-size:18px;padding:10px 18px}\n"
                "</style></head><body>\n<header><h1>Crumb &amp; Co.</h1><p>Fresh bread every morning</p></header>\n"
                "<main><p>Clicks: <b id=n>0</b></p><button onclick=\"n.textContent=+n.textContent+1\">Click me</button></main>\n"
                "</body></html>\n</artifact>\n\nWhat should I change next?\n\n<choices>\n- Make the header blue\n"
                "- Add a menu section\n- Add opening hours\n</choices>")
    return ""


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
        key = os.environ.get("LLAMA_API_KEY")  # like the real engine, refuse callers without the key
        if key and self.headers.get("Authorization") != "Bearer " + key:
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{"error":{"code":401,"message":"Invalid API Key","type":"authentication_error"}}')
            return
        if self.path.startswith("/slots/") and "action=erase" in self.path:  # v0.90.7: clear a lane
            if os.environ.get("FAKE_LLAMA_SLOTS"):
                with open(os.environ["FAKE_LLAMA_SLOTS"], "a") as f:
                    f.write("erase " + self.path.split("?")[0] + "\n")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')
            return
        if self.path.startswith("/slots/"):  # v0.57.0: ?action=save|restore {"filename"}
            name = os.path.basename(body.get("filename", ""))
            path = os.path.join(args.slot_save_path, name) if args.slot_save_path and name else ""
            ok = bool(path) and ("action=save" in self.path or os.path.exists(path))
            if ok and "action=save" in self.path:
                with open(path, "wb") as f:
                    f.write(b"kv" * 1024)
            if ok and os.environ.get("FAKE_LLAMA_SLOTS"):
                with open(os.environ["FAKE_LLAMA_SLOTS"], "a") as f:
                    f.write(self.path.split("action=")[-1] + " " + name + "\n")
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true}' if ok else b'{"error":"no"}')
            return
        # tests check the sampling settings Burrow sent. Not tuneup's background think-level probe (it runs after a
        # load and could land after the chat body a test reads, which made several tests flaky on Windows)
        if os.environ.get("FAKE_LLAMA_BODIES") and "burrow-level-check" not in json.dumps(body.get("messages") or []):
            with open(os.environ["FAKE_LLAMA_BODIES"], "a") as _f:
                _f.write(json.dumps(body) + "\n")
        limit = int(os.environ.get("FAKE_LLAMA_NCTX_CHARS") or 0)  # v0.83.6: a model with little memory
        if limit and body.get("messages") and len(json.dumps(body["messages"])) > limit:
            out = json.dumps({"error": {"code": 400, "type": "exceed_context_size_error",
                                        "message": "the request exceeds the available context size, try increasing it",
                                        "n_prompt_tokens": len(json.dumps(body["messages"])) // 3,
                                        "n_ctx": limit // 3}}).encode()
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
            return
        # v0.90.7: the engine's shared memory is briefly full (llama_decode found no free cells), once per ask
        said = json.dumps(body.get("messages") or [])
        if "busy once please" in said and said not in BUSY_SEEN:
            BUSY_SEEN.add(said)
            out = json.dumps({"error": {"code": 500, "type": "server_error",
                                        "message": "Context size has been exceeded."}}).encode()
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
            return
        if body.get("tools"):
            return self.agent(body)
        last = body["messages"][-1]["content"]
        if isinstance(last, list):  # a message with pictures: text parts + image_url parts
            pics = sum(1 for p in last if p.get("type") == "image_url")
            last = " ".join(p.get("text", "") for p in last if p.get("type") == "text") + f" [saw {pics} picture(s)]"
        system = next((m["content"] for m in body["messages"] if m["role"] == "system"), "")
        # v0.37.1: Burrow's per-message notes ride in front of the newest user message; echo only the user's words
        if last.startswith("[Burrow's notes for this reply") and "[End of notes]" in last:
            notes, _, last = last.partition("[End of notes]")
            last = last.lstrip()
            system = (system + "\n\n" + notes).strip()
        reply = f"You said: {last}. " + ("(I follow my character.) " if system else "") + "This is a **fake** reply."
        if "<artifact" in system and not last.startswith("[Continue"):
            reply = artifact_reply(last, args.m or "") or reply
        if not body.get("stream"):  # an app asked for the whole reply at once (Burrow's app connection)
            out = json.dumps({"id": "x", "object": "chat.completion", "model": body.get("model", ""),
                              "choices": [{"index": 0, "message": {"role": "assistant", "content": reply},
                                           "finish_reason": "stop"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        if last.startswith("[Continue"):
            reply = "and that is how the story ends."
        if "<picture who=" in system and any(w in last.lower() for w in ("show me", "draw")):
            reply = ('Here she is.\n<picture who="Mika">smiling, holding a cup, cozy cafe</picture>\nAnd outside:\n'
                     '<picture shape="wide">scenery, rainy street, night, neon signs</picture>\nWhat next?')
        if system.startswith("You are a strict code reviewer"):  # v0.40.0 self-check: fix one misspelt name
            reply = ("<<<<<<< FIND\npackage com.example.glowcat;\n=======\npackage com.example.glowcap;\n>>>>>>> END\n"
                     "SUMMARY: Fixed the package name.") if "glowcat" in last else "NO_CHANGES"
        elif "fake mod code" in last:  # a coding answer with a misspelt package name
            reply = ("Here is the mod.\n\n`src/main/java/com/example/glowcap/GlowcapMod.java`\n\n```java\n"
                     "package com.example.glowcat;\n\npublic class GlowcapMod {\n    // glowcap glowcap glowcap\n"
                     "    public static final String MOD_ID = \"glowcap\";\n    int a = 1;\n    int b = 2;\n}\n```\nDone.")
        if system.startswith("You turn a passage"):
            reply = '<picture who="Mika">waving, sunny park</picture>'
        if last.startswith("Character idea:"):
            reply = ('Sure! ```json {"name": "Brakka", "avatar": "🔨", "description": "A grumpy elf blacksmith.", '
                     '"system_prompt": "You are Brakka, a grumpy elf blacksmith.", "greeting": "What do you want?", '
                     '"look": "elf, male, burly, short black hair, soot-stained leather apron"} ```')
        words = [w for w in reply.replace("\n", "\n ").split(" ")]
        limit = body.get("max_tokens") or 10_000
        finish = "length" if len(words) > limit else "stop"
        thinks = (body.get("chat_template_kwargs") or {}).get("enable_thinking", True)
        chunks = ([{"reasoning_content": "Thinking about it..."}] if thinks else []) + \
            [{"content": w if w.endswith("\n") else w + " "} for w in words[:limit]]
        if "overthink" in last and thinks:  # a model that plans forever and never writes the reply
            chunks = [{"reasoning_content": "Should I? Maybe. "} for _ in range(400)]
            finish = "length"
        elif "overthink" in last:
            chunks = [{"content": "Chapter one. " + ("It has my notes. " if "planning notes" in last else "")},
                      {"content": '\n<picture who="Maren Voss" look="adult woman, copper red braid, freckles">'
                                  'standing at a lighthouse rail, night</picture>\n'},
                      {"content": '<picture who="Maren Voss">rowing a skiff, fog</picture>'}]
            finish = "stop"
        if "loop please" in last:  # v0.42.0: a model stuck repeating one sentence
            chunks = [{"content": "The door opened. "}] + [{"content": "She looked at the old lighthouse again. "}
                                                          for _ in range(40)]
        if "write slowly" in last:
            chunks = [{"content": f"word{i} "} for i in range(200)]
        if "cut page please" in last:  # v0.45.1: a page that hits the reply limit halfway through
            chunks = [{"content": 'Here is your cave.\n<artifact id="cave" type="html" title="Cave">\n<html><body><script>\n'},
                      {"content": "const a = 1;\nconst m = new Mesh(geo"}]
            finish = "length"
        elif last.startswith("[Your last reply stopped"):  # ... and the rest, repeating the opener and last line
            chunks = [{"content": '<artifact id="cave" type="html" title="Cave">\nconst m = new Mesh(geo, mat);\n'},
                      {"content": "</script></body></html>\n</artifact>\nThe cave is ready."}]
            finish = "stop"
        for n, d in enumerate(chunks):
            if "stop midway please" in last and n == 3:  # v0.90.7: an error part-way through the stream
                err = {"error": {"code": 500, "type": "server_error", "message": "Context size has been exceeded."}}
                self.wfile.write(f"data: {json.dumps(err)}\n\n".encode())
                self.wfile.flush()
                return
            if "please crash" in last and n == 2:
                print("CUDA error: out of memory (fake)", flush=True)
                os._exit(1)
            self.wfile.write(f"data: {json.dumps({'choices': [{'delta': d}]})}\n\n".encode())
            self.wfile.flush()
            time.sleep(0.03)
        end = {"choices": [{"delta": {}, "finish_reason": finish}]}
        self.wfile.write(f"data: {json.dumps(end)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def agent(self, body):
        """A pretend coding model (Stage 8): a fixed little task, sent as streamed tool calls like llama-server does."""
        done = sum(1 for m in body["messages"] if m["role"] == "tool")
        names = {t["function"]["name"] for t in body.get("tools") or []}
        if "write_part" in names:  # v0.46.0: a big goal, worked through step by step
            return self.script(done, [
                ("update_plan", {"steps": [{"text": "Write part one"}, {"text": "Ask about the ending"}, {"text": "Save a note"}]}),
                ("write_part", {"title": "Part one", "text": "The lighthouse keeper woke early."}),
                ("ask_user", {"question": "Happy or sad ending?", "options": ["Happy", "Sad"]}),
                ("remember", {"fact": "The user likes lighthouse stories"}),
                ("finish", {"summary": "Wrote part one and asked about the ending."}),
            ])
        if "start_thread" in names:  # v0.91.0 a project's coordinator starts a thread (Check project chats)
            last = body["messages"][-1]["content"] if isinstance(body["messages"][-1]["content"], str) else ""
            if "lighthouse project" in last.lower():
                return self.script(done, [("start_thread", {"title": "Lighthouse tale", "ask": "Write a short lighthouse story"})])
            return self.script(done, [])
        if names & {"make_character", "make_tool", "remember"}:  # v0.46.0: the AI uses Burrow's own tools in a chat
            last = body["messages"][-1]["content"] if isinstance(body["messages"][-1]["content"], str) else ""
            if "character" in last.lower():
                return self.script(done, [("make_character", {"name": "Captain Gull", "description": "An old sea captain",
                                                              "avatar": "⚓"})])
            if "tool" in last.lower():
                return self.script(done, [("make_tool", {"name": "Dice", "description": "Rolls a die",
                                                         "code": "print('rolled ' + INPUT)"})])
            return self.script(done, [])
        script = [
            ("update_plan", {"steps": [{"text": "Look at the page"}, {"text": "Change the heading"}, {"text": "Check the files"}]}),
            ("read_file", {"path": "index.html"}),
            ("edit_file", {"path": "index.html", "old_text": "</h1>", "new_text": " (made by the helper)</h1>"}),
            ("run", {"command": "ls -la && echo all good", "why": "List the project's files"}),
            ("finish", {"summary": "I changed the heading. Open index.html to see it."}),
            ("finish", {"summary": "I changed the heading. Open index.html to see it."}),  # plan steps still open: asked once
        ]
        return self.script(done, script)

    def script(self, done, script):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        def send(d, finish=None):
            c = {"choices": [{"delta": d, **({"finish_reason": finish} if finish else {})}]}
            self.wfile.write(f"data: {json.dumps(c)}\n\n".encode())
            self.wfile.flush()
        if done >= len(script):
            send({"content": "All done."}, "stop")
        else:
            name, args_ = script[done]
            raw = json.dumps(args_)
            send({"reasoning_content": "Next I will " + name.replace("_", " ") + "."})
            send({"tool_calls": [{"index": 0, "id": f"call{done}", "type": "function",
                                  "function": {"name": name, "arguments": raw[:len(raw) // 2]}}]})
            time.sleep(0.05)
            send({"tool_calls": [{"index": 0, "function": {"arguments": raw[len(raw) // 2:]}}]}, "tool_calls")
        self.wfile.write(b"data: [DONE]\n\n")


ThreadingHTTPServer((args.host, args.port), H).serve_forever()
