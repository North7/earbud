#!/usr/bin/env python3
"""本機預覽：伺服 site/，並用本機的 bge-m3 模擬 /api/search（線上是 Cloudflare Workers AI）。
用法：python3 tools/dev_server.py [port]"""
import json, sys, urllib.parse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import numpy as np
from sentence_transformers import SentenceTransformer

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
model = SentenceTransformer("BAAI/bge-m3")
meta = json.loads((SITE / "data/vec.json").read_text())
Q = np.frombuffer((SITE / "data/vec.bin").read_bytes(), dtype=np.int8).reshape(-1, meta["dim"]).astype(np.float32)
Q *= np.array(meta["k"], dtype=np.float32)[:, None]


class H(SimpleHTTPRequestHandler):
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path != "/api/search":
            return super().do_GET()
        q = urllib.parse.parse_qs(u.query).get("q", [""])[0].strip()[:80]
        v = model.encode([q], normalize_embeddings=True)[0]
        s = Q @ v
        idx = np.argsort(-s)[:30]
        body = json.dumps({"q": q, "r": [[meta["d"][i], round(float(s[i]), 4)] for i in idx]}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(body)


port = int(sys.argv[1]) if len(sys.argv) > 1 else 8791
ThreadingHTTPServer(("127.0.0.1", port), partial(H, directory=str(SITE))).serve_forever()
