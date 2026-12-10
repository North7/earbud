"""iPhone／iPad 從桌面打開時的啟動畫面（apple-touch-startup-image）。

iOS 只吃「和螢幕一模一樣大」的圖，所以每種螢幕各一張，淺色、深色各一套，存在 site/splash/（進 git，很少改）。
畫面：底色中間一個 logo，下面 Earbud 小耳朵，和打開後頂列的樣子接得上。
跑完會印出要貼進 index.html <head> 的 <link>。
注意：iOS 在「加入主畫面」那一刻把啟動畫面存起來，換了圖要把桌面圖示刪掉重加才看得到。

用法：python3 tools/splash.py
"""
import base64
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from og import Tab  # noqa: E402

SITE = Path(__file__).resolve().parent.parent / "site"
OUT = SITE / "splash"
# (CSS 寬, CSS 高, 倍率)：直拿的尺寸
DEVICES = [(440, 956, 3), (430, 932, 3), (428, 926, 3), (414, 896, 3), (402, 874, 3), (393, 852, 3), (390, 844, 3),
           (375, 812, 3), (414, 896, 2), (414, 736, 3), (375, 667, 2), (320, 568, 2),
           (1032, 1376, 2), (1024, 1366, 2), (834, 1210, 2), (834, 1194, 2), (820, 1180, 2), (810, 1080, 2), (768, 1024, 2), (744, 1133, 2)]
THEMES = {"light": ("#F4F2EC", "#16171A", "#74726B", "#14B88A"), "dark": ("#060607", "#EDEDE8", "#8A877F", "#3BE3B0")}

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Inter+Tight:wght@700&family=Noto+Sans+TC:wght@700&display=block" rel="stylesheet">
<style>*{margin:0}html,body{height:100%}body{display:grid;place-items:center}
.c{display:flex;flex-direction:column;align-items:center;gap:18px;transform:translateY(-3%)}
.w{font:700 30px "Inter Tight",sans-serif;display:flex;align-items:baseline;gap:8px}.w small{font:700 19px "Noto Sans TC",sans-serif}</style></head>
<body><div class="c"><svg viewBox="0 0 28 28" width="84" height="84"><path id="a" d="M14 1A13 13 0 0 1 27 14A13 13 0 0 1 14 27H5A4 4 0 0 1 1 23V14A13 13 0 0 1 14 1Z"/>
<path id="b" d="M9.2 16.2a4.8 4.8 0 0 1 9.6 0" fill="none" stroke-width="2.8" stroke-linecap="round"/></svg><div class="w">Earbud<small>小耳朵</small></div></div></body></html>"""


def main():
    OUT.mkdir(exist_ok=True)
    page = Path(tempfile.mkdtemp()) / "splash.html"
    page.write_text(PAGE, "utf-8")
    t = Tab()
    links = []
    try:
        t.cmd("Page.navigate", url=page.as_uri())
        time.sleep(1)
        t.js("document.fonts.ready.then(() => 1)")
        for theme, (bg, fg, mt, acc) in THEMES.items():
            t.js(f"""document.body.style.background='{bg}'; document.body.style.color='{fg}';
                    document.querySelector('.w small').style.color='{mt}'; document.getElementById('a').setAttribute('fill','{acc}');
                    document.getElementById('b').setAttribute('stroke','{bg}'); 1""")
            for w, h, r in DEVICES:
                t.cmd("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=r, mobile=True)
                time.sleep(.15)
                png = base64.b64decode(t.cmd("Page.captureScreenshot", format="png")["data"])
                name = f"{theme}-{w * r}x{h * r}.png"
                (OUT / name).write_bytes(png)
                # 深色的帶 prefers-color-scheme、排前面；淺色的不帶，當作一定對得上的預設
                # （iOS 挑第一個對得上的；萬一它不認 prefers-color-scheme，至少還有淺色，不會一片白）
                cs = " and (prefers-color-scheme: dark)" if theme == "dark" else ""
                links.append((theme != "dark", f'<link rel="apple-touch-startup-image" href="splash/{name}" media="(device-width: {w}px) and (device-height: {h}px) and '
                                               f'(-webkit-device-pixel-ratio: {r}) and (orientation: portrait){cs}">'))
    finally:
        t.close()
    print("\n".join(l for _, l in sorted(links, key=lambda x: x[0])))


if __name__ == "__main__":
    main()
