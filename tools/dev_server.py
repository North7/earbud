#!/usr/bin/env python3
"""本機預覽：伺服 site/，並用本機的 bge-m3 模擬 /api/search（線上是 Cloudflare Workers AI），
/api/clip 模擬跟讀用的原音片段（線上是 functions/api/clip.js；這裡整個音檔抓下來照位元率切，只認 CBR）。
/api/say 模擬查字的「念給我聽」（線上是 functions/api/say.js 的 Workers AI；這裡用 macOS 的 say 念成 AAC）。
用法：python3 tools/dev_server.py [port]"""
import json, subprocess, sys, tempfile, urllib.parse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import numpy as np
from sentence_transformers import SentenceTransformer

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
model = SentenceTransformer("BAAI/bge-m3", device="cpu")  # MPS 算短句會錯
VEC = {}


def vec(show):
    if show not in VEC:
        meta = json.loads((SITE / "data" / show / "vec.json").read_text())
        Q = np.frombuffer((SITE / "data" / show / "vec.bin").read_bytes(), dtype=np.int8).reshape(-1, meta["dim"]).astype(np.float32)
        r = np.array(meta.get("r") or [0.0] * len(meta["d"]), dtype=np.float32)
        VEC[show] = (meta, Q * np.array(meta["k"], dtype=np.float32)[:, None], (r - np.median(r)) * 0.5)
    return VEC[show]


def as_query(q):  # 和 functions/api/search.js 的 asQuery 一樣
    import re
    return f"關於{q}的新聞" if re.search(r"[\u3400-\u9fff]", q) else f"news about {q}"


MP3 = {}


def clip(qs):
    import urllib.request
    show, d = qs["show"][0], qs["d"][0]
    t0, t1 = float(qs["t0"][0]), float(qs["t1"][0])
    src = json.loads((SITE / "data" / show / "ep" / f"{d}.json").read_text())["audio"]
    if src not in MP3:
        MP3[src] = urllib.request.urlopen(urllib.request.Request(src, headers={"User-Agent": "earbud-dev"})).read()
    b = MP3[src]
    i = 0
    while not (b[i] == 0xFF and (b[i + 1] & 0xE0) == 0xE0):
        i += 1
    bps = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320][b[i + 2] >> 4] * 1000 / 8
    a, e = max(0, t0 - 0.35), t1 + 0.35
    o0, o1 = int(i + a * bps), int(i + e * bps)
    return b[o0:o1], round((o0 - i) / bps, 3)


class H(SimpleHTTPRequestHandler):
    # /api/push、/api/err：線上存進 KV，本機只印出來看
    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        print(self.path, self.rfile.read(n)[:300].decode("utf-8", "replace"), flush=True)
        self.send_response(204)
        self.end_headers()
    do_DELETE = do_POST

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/api/clip":
            body, start = clip(urllib.parse.parse_qs(u.query))
            self.send_response(200)
            self.send_header("content-type", "audio/mpeg")
            self.send_header("x-clip-start", str(start))
            self.end_headers()
            self.wfile.write(body)
            return
        if u.path == "/api/audio":  # 線上是 functions/api/audio.js：離線收聽下載整集
            qs = urllib.parse.parse_qs(u.query)
            show, d = qs["show"][0], qs["d"][0]
            src = next(e["a"] for e in json.loads((SITE / "data" / show / "index.json").read_text())["episodes"] if e["d"] == d)
            if src not in MP3:
                MP3[src] = urllib.request.urlopen(urllib.request.Request(src, headers={"User-Agent": "earbud-dev"})).read()
            self.send_response(200)
            self.send_header("content-type", "audio/mpeg")
            self.send_header("content-length", str(len(MP3[src])))
            self.end_headers()
            self.wfile.write(MP3[src])
            return
        if u.path == "/api/push":
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ready": true}')
            return
        if u.path == "/api/say":
            w = urllib.parse.parse_qs(u.query).get("w", [""])[0][:240]
            with tempfile.TemporaryDirectory() as d:
                subprocess.run(["say", "-v", "Samantha", "-r", "160", "-o", f"{d}/a.aiff", w], check=True)
                subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", f"{d}/a.aiff", f"{d}/a.m4a"], check=True)
                body = Path(f"{d}/a.m4a").read_bytes()
            self.send_response(200)
            self.send_header("content-type", "audio/mp4")
            self.end_headers()
            self.wfile.write(body)
            return
        if u.path != "/api/search":
            # 和 Cloudflare Pages 一樣：/nfk/2026-12-10 找 nfk/2026-12-10.html
            f = SITE / u.path.lstrip("/")
            if u.path != "/" and not f.suffix and not f.is_dir() and f.with_suffix(".html").exists():
                self.path = u.path + ".html"
            return super().do_GET()
        qs = urllib.parse.parse_qs(u.query)
        q = qs.get("q", [""])[0].strip()[:80]
        meta, Q, hub = vec(qs.get("show", ["nfk"])[0])
        v = model.encode([as_query(q)], normalize_embeddings=True)[0]
        s = Q @ v - hub  # 和 functions/api/search.js 一樣扣掉「跟什麼都像」的分數
        idx = np.argsort(-s)[:30]
        body = json.dumps({"q": q, "r": [[meta["d"][i], round(float(s[i]), 4)] for i in idx]}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(body)


port = int(sys.argv[1]) if len(sys.argv) > 1 else 8791
ThreadingHTTPServer(("127.0.0.1", port), partial(H, directory=str(SITE))).serve_forever()
