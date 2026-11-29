#!/usr/bin/env python3
"""A tiny pretend Hugging Face Hub for UI previews without internet."""
import json
import struct
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

REPOS = {
    "bartowski/Story-Writer-12B-GGUF": [("Story-Writer-12B-Q3_K_M.gguf", 6.1), ("Story-Writer-12B-Q4_K_M.gguf", 7.5),
                                         ("Story-Writer-12B-Q6_K.gguf", 10.1), ("Story-Writer-12B-Q8_0.gguf", 13.0)],
    "unsloth/Big-Thinker-70B-GGUF": [("Big-Thinker-70B-Q4_K_M.gguf", 42.5), ("Big-Thinker-70B-Q2_K.gguf", 26.4)],
    "someone/Mistral-Small-24B-Uncensored-GGUF": [("Mistral-Small-24B-Q4_K_M.gguf", 14.3), ("Mistral-Small-24B-Q6_K.gguf", 19.3)],
}
GB = 1024 ** 3


def tiny_gguf() -> bytes:
    def s(x):
        b = x.encode()
        return struct.pack("<Q", len(b)) + b
    kv = [s("general.architecture") + struct.pack("<I", 8) + s("llama"),
          s("llama.block_count") + struct.pack("<I", 4) + struct.pack("<I", 40),
          s("llama.context_length") + struct.pack("<I", 4) + struct.pack("<I", 131072),
          s("llama.embedding_length") + struct.pack("<I", 4) + struct.pack("<I", 5120),
          s("llama.attention.head_count") + struct.pack("<I", 4) + struct.pack("<I", 32),
          s("llama.attention.head_count_kv") + struct.pack("<I", 4) + struct.pack("<I", 8)]
    return b"GGUF" + struct.pack("<IQQ", 3, 0, len(kv)) + b"".join(kv) + b"\0" * (3 * 1024 * 1024)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        p = urlparse(self.path).path
        if p == "/api/models":
            return self._json([{"id": r, "downloads": 120000 // (i + 1), "likes": 900 // (i + 1),
                                "lastModified": "2026-11-20T10:00:00Z", "tags": ["gguf", "text-generation"]}
                               for i, r in enumerate(REPOS)])
        for repo, files in REPOS.items():
            if p == f"/api/models/{repo}":
                return self._json({"id": repo, "tags": ["gguf", "license:apache-2.0"]})
            if p == f"/api/models/{repo}/tree/main":
                return self._json([{"type": "file", "path": "README.md", "size": 100}] +
                                  [{"type": "file", "path": f, "lfs": {"size": int(sz * GB), "oid": f"oid-{f}"}}
                                   for f, sz in files])
            for f, _ in files:
                if p == f"/{repo}/resolve/main/{f}":
                    data = tiny_gguf()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    for i in range(0, len(data), 65536):
                        self.wfile.write(data[i:i + 65536])
                    return
        self.send_response(404)
        self.end_headers()


ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 9999), H).serve_forever()
