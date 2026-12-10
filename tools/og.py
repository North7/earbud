"""每一集的分享卡片（1200×630 PNG）：貼到 LINE、Facebook、X 時連結下面的那張預覽圖。

版面：左邊一塊薄荷綠，放大日期和 App 原本的聲波；右邊紙色底，放節目和日期、英文標題、中文一句、
程度和長度，最下面是小耳朵和網址。另外一張首頁用的 og/home.png。

用 headless Chrome 排版（和網站同一套字體），一個分頁換內容、截圖，一張不到 0.2 秒。
只做新的、或內容變了的集數：每張的內容算一個指紋記在 og/manifest.json，部署時用 GitHub 快取接著上次的。
改了版面就把 VERSION 加一，全部重做。

產生的檔案不進 git。cloudflare.yml 部署前跑（要在 seo.py 前面，seo.py 看卡片在不在決定 og:image）。
需要：Chrome（或 Chromium）、pip install websocket-client pillow。

用法：python3 tools/og.py [--limit N] [--budget 秒]
  --budget：做到這麼多秒就先停（部署有時間限制），沒做完的下次部署接著做
"""
import base64
import hashlib
import html
import io
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from PIL import Image  # noqa: E402
from seo import AGE, DATA, LV, SITE, clean, mins, wday  # noqa: E402

VERSION = 2
OUT = SITE / "og"
NAME = {"nfk": "ICRT NEWS FOR KIDS", "nb": "ICRT NEWS BITES"}
e = lambda s: html.escape(str(s or ""), quote=True)

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Archivo:wght@800;900&family=JetBrains+Mono:wght@600&family=Noto+Sans+TC:wght@500;700;900&display=block" rel="stylesheet">
<style>
:root{--bg:#F4F2EC;--fg:#16171A;--mt:#74726B;--acc:#14B88A;--on:#05231A}
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:1200px;height:630px;overflow:hidden;background:var(--bg);-webkit-font-smoothing:antialiased}
#c{width:1200px;height:630px;display:flex;color:var(--fg)}
.l{position:relative;width:430px;height:630px;background:var(--acc);flex:none;overflow:hidden}
.l svg{position:absolute;inset:0}
.date{position:absolute;left:36px;bottom:30px;font:900 138px/1 Archivo,sans-serif;letter-spacing:-.04em;color:var(--on)}
.date.s{font-size:116px}
.r{flex:1;min-width:0;padding:60px 60px 52px 56px;display:flex;flex-direction:column}
.k{font:600 20px "JetBrains Mono",monospace;letter-spacing:.1em;color:var(--mt)}
.t{font:800 70px/1.06 Archivo,"Noto Sans TC",sans-serif;letter-spacing:-.015em;margin-top:22px;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.zh{font:500 29px/1.55 "Noto Sans TC",sans-serif;color:var(--mt);margin-top:24px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.m{font:700 22px "Noto Sans TC",sans-serif;color:var(--fg);margin-top:22px;display:flex;flex-wrap:wrap;gap:8px}
.m span{background:#E7E3D9;border-radius:99px;padding:3px 13px}
.b{margin-top:auto;display:flex;align-items:center;gap:12px;font:800 27px Archivo,sans-serif;padding-top:18px}
.b small{font:700 23px "Noto Sans TC",sans-serif;color:var(--mt);margin-left:2px}
.home{justify-content:center;padding:0 56px 30px 60px}
.home .wm{display:flex;align-items:center;gap:14px;font:800 40px Archivo,sans-serif}
.home .wm small{font:700 26px "Noto Sans TC",sans-serif;color:var(--mt);margin-left:4px}
.home .h{font:900 84px/1.12 "Noto Sans TC",sans-serif;letter-spacing:.01em;margin-top:26px}
.home .s{font:500 30px/1.4 "Noto Sans TC",sans-serif;color:#5D5B55;margin-top:20px}
.home .s b{color:#0A8563;font-weight:700}
.home .m{font-size:24px;gap:10px;margin-top:28px}
.home .m span{padding:8px 18px}
.home .u{position:absolute;right:56px;bottom:40px;font:600 22px "JetBrains Mono",monospace;color:var(--mt);letter-spacing:.02em}
.l .big{position:absolute;left:115px;top:215px;width:200px;height:200px;border-radius:48px;box-shadow:0 30px 60px -20px rgba(5,35,26,.55)}
.sq{position:absolute;left:0;top:0;width:512px;height:512px;background:var(--acc);color:var(--on);overflow:hidden}
.sq svg{position:absolute;inset:0}
.sq .mo{position:absolute;left:50px;top:52px;font:600 44px "JetBrains Mono",monospace;letter-spacing:.04em;opacity:.72}
.sq .dy{position:absolute;left:36px;bottom:22px;font:900 300px/1 Archivo,sans-serif;letter-spacing:-.05em}
.sq .sh{position:absolute;right:46px;top:56px;font:700 34px "Noto Sans TC",sans-serif;opacity:.72}
</style></head><body><div id="c"></div></body></html>"""

LOGO = ('<svg viewBox="0 0 28 28" width="36" height="36"><path d="M14 1A13 13 0 0 1 27 14A13 13 0 0 1 14 27H5A4 4 0 0 1 1 23V14A13 13 0 0 1 14 1Z" fill="#14B88A"/>'
        '<path d="M9.2 16.2a4.8 4.8 0 0 1 9.6 0" fill="none" stroke="#F4F2EC" stroke-width="2.8" stroke-linecap="round"/></svg>')


def waves(seed):
    """和 App 的日期圖同一種聲波：中心一個點，一圈圈往外淡掉。位置照日期稍微變一下，每集不完全一樣。"""
    h = 0
    for ch in seed:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    def rnd():
        nonlocal h
        h = (h * 1103515245 + 12345) & 0xFFFFFFFF
        return h / 4294967296
    cx, cy = 430 * (.62 + rnd() * .16), 630 * (.2 + rnd() * .1)
    n, gap = 7 + int(rnd() * 3), 46 + rnd() * 14
    rings = "".join(f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{gap * i:.0f}" fill="none" stroke="#05231A" stroke-width="8" opacity="{max(.05, .3 - i * .035):.2f}"/>'
                    for i in range(1, n + 1))
    return f'<svg width="430" height="630">{rings}<circle cx="{cx:.0f}" cy="{cy:.0f}" r="18" fill="#05231A"/></svg>'


def ep_card(c):
    md = f'{int(c["d"][5:7])}/{int(c["d"][8:])}'
    tsz = 70 if len(c["t"]) <= 30 else 60 if len(c["t"]) <= 42 else 52 if len(c["t"]) <= 62 else 44
    meta = [AGE[c["sid"]]] + ([LV[c["lv"]]] if c.get("lv") else []) + [f'{c["min"]} 分鐘']
    if c.get("v"):
        meta.append(f'{c["v"]} 個單字')
    if c.get("q"):
        meta.append(f'{c["q"]} 題測驗')
    return (f'<div class="l">{waves(c["sid"] + c["d"])}<div class="date{" s" if len(md) > 4 else ""}">{md}</div></div>'
            f'<div class="r"><div class="k">{NAME[c["sid"]]} · {c["d"].replace("-", "/")} {c["wd"]}</div>'
            f'<div class="t" style="font-size:{tsz}px">{e(c["t"])}</div>'
            + (f'<div class="zh">{e(c["zh"])}</div>' if c.get("zh") else "")
            + '<div class="m">' + "".join(f"<span>{x}</span>" for x in meta) + "</div>"
            f'<div class="b">{LOGO}Earbud<small>小耳朵 · earbud.aronlab.dev</small></div></div>')


def sq_card(c):
    """鎖定畫面、控制中心用的方圖：和播放畫面左上的日曆小卡同一個樣子（上面月份、下面大大的日期、角落聲波）"""
    rings = "".join(f'<circle cx="512" cy="0" r="{i * 88}" fill="none" stroke="#05231A" stroke-width="12" opacity="{.24 - i * .05:.2f}"/>' for i in (1, 2, 3, 4))
    day = int(c["d"][8:])
    return (f'<div class="sq"><svg width="512" height="512">{rings}</svg><div class="mo">{int(c["d"][5:7])}月</div>'
            f'<div class="sh">{AGE[c["sid"]]}</div>'
            f'<div class="dy" style="font-size:{300 if day > 9 else 330}px">{day}</div></div>')


def home_card(c):
    """首頁（官網）分享圖：左邊大大的 App 圖示在一圈圈聲波中間，右邊品牌、一句話、四個特色。
    在 LINE 裡會縮得很小，所以字只留大的三層。"""
    rings = "".join(f'<circle cx="215" cy="315" r="{i * 78}" fill="none" stroke="#05231A" stroke-width="8" opacity="{max(.05, .26 - i * .03):.2f}"/>'
                    for i in range(1, 9))
    icon = (SITE / "icon-512.png").as_uri()
    logo = LOGO.replace('width="36" height="36"', 'width="58" height="58"')
    return (f'<div class="l"><svg width="430" height="630">{rings}</svg><img class="big" src="{icon}"></div>'
            f'<div class="r home"><div class="wm">{logo}Earbud<small>小耳朵</small></div>'
            f'<div class="h">每天聽一點<br>英文新聞</div>'
            f'<div class="s">ICRT <b>國小</b> News for Kids、<b>國中</b> News Bites<br>{c["total"]}，每天更新</div>'
            '<div class="m"><span>逐句字稿</span><span>按住查字</span><span>跟讀打分</span><span>免費</span></div>'
            '<div class="u">earbud.aronlab.dev</div></div>')


def cards():
    out = []
    total = 0
    for sid in ("nfk", "nb"):
        idx = json.loads((DATA / sid / "index.json").read_text("utf-8"))["episodes"]
        total += len(idx)
        for r in idx:
            f = DATA / sid / "ep" / f'{r["d"]}.json'
            ep = json.loads(f.read_text("utf-8")) if f.exists() else {}
            v = len([w for w in (ep.get("vocab") or {}).get("items", []) if w.get("word")])
            out.append({"path": f'{sid}/{r["d"]}.png', "sid": sid, "d": r["d"], "t": r["t"], "wd": wday(r["d"]),
                        "zh": clean(ep.get("zhSum") or ep.get("zh") or r.get("zh"), 90), "lv": r.get("lv"),
                        "min": mins(r.get("s")), "v": v if sid == "nfk" else 0, "q": len(ep.get("quiz") or [])})
            out.append({"path": f'sq/{sid}/{r["d"]}.png', "sq": True, "sid": sid, "d": r["d"]})
    zh = "一兩三四五六七八九"[total // 1000 - 1] + "千多集" if 1000 <= total < 10000 else f"{total} 集"
    out.append({"path": "home.png", "home": 2, "total": zh})  # home 的數字＝樣子的版本，改了樣子就加 1（只重做這一張）
    return out


def chrome_bin():
    for p in [os.environ.get("CHROME"), "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              shutil.which("google-chrome"), shutil.which("google-chrome-stable"), shutil.which("chromium"), shutil.which("chromium-browser")]:
        if p and Path(p).exists():
            return p
    sys.exit("找不到 Chrome，設定 CHROME 環境變數")


class Tab:
    def __init__(self):
        import websocket
        self.dir = tempfile.mkdtemp()
        port = 9400 + os.getpid() % 500
        self.p = subprocess.Popen([chrome_bin(), "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={self.dir}",
                                   "--hide-scrollbars", "--no-first-run", "--no-sandbox", "about:blank"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
                ws = [t for t in tabs if t["type"] == "page"][0]["webSocketDebuggerUrl"]
                break
            except Exception:
                time.sleep(.2)
        else:
            sys.exit("Chrome 沒有啟動")
        self.ws = websocket.create_connection(ws, max_size=None)
        self.ids = itertools.count(1)
        self.cmd("Page.enable")
        self.cmd("Emulation.setDeviceMetricsOverride", width=1200, height=630, deviceScaleFactor=1, mobile=False)

    def cmd(self, method, **params):
        i = next(self.ids)
        self.ws.send(json.dumps({"id": i, "method": method, "params": params}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get("id") == i:
                if "error" in m:
                    raise RuntimeError(m["error"])
                return m.get("result", {})

    def js(self, src):
        r = self.cmd("Runtime.evaluate", expression=src, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"])
        return r.get("result", {}).get("value")

    def close(self):
        self.p.terminate()
        shutil.rmtree(self.dir, ignore_errors=True)


def main():
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    budget = float(sys.argv[sys.argv.index("--budget") + 1]) if "--budget" in sys.argv else None
    OUT.mkdir(exist_ok=True)
    mf = OUT / "manifest.json"
    done = json.loads(mf.read_text()) if mf.exists() else {}
    todo = []
    for c in cards():
        key = hashlib.sha1(json.dumps([VERSION, c], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
        if done.get(c["path"]) != key or not (OUT / c["path"]).exists():
            todo.append((c, key))
    # 時間不夠時先做重要的：首頁那張最先，再來從最新一集往回做
    todo.sort(key=lambda x: x[0].get("d", ""), reverse=True)
    todo.sort(key=lambda x: not x[0].get("home"))
    if limit:
        todo = todo[:limit]
    print(f"分享卡片：{len(todo)} 張要做")
    if not todo:
        return
    page = Path(tempfile.mkdtemp()) / "og.html"
    page.write_text(PAGE, "utf-8")
    t = Tab()
    try:
        t.cmd("Page.navigate", url=page.as_uri())
        time.sleep(1)
        ok = t.js("""(async () => { await document.fonts.load('900 40px Archivo'); await document.fonts.load('700 20px "Noto Sans TC"', '中文');
                     await document.fonts.load('600 20px "JetBrains Mono"'); await document.fonts.ready;
                     return document.fonts.check('900 40px Archivo') && document.fonts.check('700 20px "Noto Sans TC"', '中文'); })()""")
        if not ok:
            sys.exit("字體沒有載入（連不到 Google Fonts？），這次不做分享卡片")
        t0 = time.time()
        for n, (c, key) in enumerate(todo, 1):
            body = home_card(c) if c.get("home") else sq_card(c) if c.get("sq") else ep_card(c)
            t.js("(async () => { document.getElementById('c').innerHTML = %s; await document.fonts.ready;"
                 " await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))); })()" % json.dumps(body))
            w, h = (512, 512) if c.get("sq") else (1200, 630)
            png = base64.b64decode(t.cmd("Page.captureScreenshot", format="png", clip={"x": 0, "y": 0, "width": w, "height": h, "scale": 1})["data"])
            # 64 色就夠（平塗的底色加字），檔案小一半以上
            buf = io.BytesIO()
            Image.open(io.BytesIO(png)).convert("RGB").quantize(64, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(buf, "PNG", optimize=True)
            png = buf.getvalue()
            p = OUT / c["path"]
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(png)
            done[c["path"]] = key
            if n % 200 == 0:
                mf.write_text(json.dumps(done))
                print(f"  {n}/{len(todo)}（{time.time() - t0:.0f} 秒）")
            if budget and time.time() - t0 > budget:
                print(f"時間到，先做 {n} 張，剩下 {len(todo) - n} 張下次部署再做")
                todo = todo[:n]
                break
    finally:
        mf.write_text(json.dumps(done))
        t.close()
    print(f"分享卡片做好 {len(todo)} 張")


if __name__ == "__main__":
    main()
