"""給搜尋引擎和 AI 助理讀的靜態頁（GEO / SEO）。

網站本身是 JS 畫出來的單頁 App，不跑 JS 的爬蟲（ChatGPT、Claude、Perplexity 這些）只看得到空殼。
這支在部署前把資料整理成純 HTML，和 App 放在同一個網站：

  /nfk/、/nb/                 每個節目的全部集數
  /nfk/2026-12-10             每一集：標題、中文摘要、開頭一段、單字、相關集數，能直接聽，也能一鍵打開 App
  /topic/animal …             每個主題的集數
  /llms.txt、/llms-full.txt   給 AI 助理的網站說明和全部集數清單
  /sitemap.xml                全部網址

產生的檔案不進 git（.gitignore），cloudflare.yml 部署前跑一次。只用標準函式庫。
完整逐句字稿不放進靜態頁：字稿版權屬 ICRT，靜態頁只放摘要、開頭一段和單字，連回 ICRT 原始頁面。

用法：python3 tools/seo.py
"""
import html
import re
import json
import shutil
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
DATA = SITE / "data"
BASE = "https://earbud.aronlab.dev"
WD = "一二三四五六日"
LV = ["", "簡單", "中等", "較難"]
AGE = {"nfk": "國小", "nb": "國中"}
OUT_DIRS = ["nfk", "nb", "topic"]

e = lambda s: html.escape(str(s or ""), quote=True)


def wday(d):
    return "週" + WD[date.fromisoformat(d).weekday()]


def md(d):
    y, m, dd = d.split("-")
    return f"{int(m)}/{int(dd)}"


def clean(z, cap=140):
    """RSS 的中文一句有時夾著「Click HERE to see the full episode…」，國中舊集偶爾是整段字稿：清掉、截短。"""
    z = re.sub(r"\s*Click HERE.*$", "", (z or "").strip(), flags=re.I | re.S).strip()
    if len(z) > cap:
        cut = z.rfind("。", 0, cap)
        z = z[:cut + 1] if cut > 30 else z[:cap].rstrip() + "…"
    return z


def mins(s):
    return max(1, round((s or 0) / 60))


CSS = """
:root{--bg:#F4F2EC;--fg:#16171A;--mt:#74726B;--line:#DEDAD0;--card:#FFFFFF;--sunk:#ECE9E1;--acc:#14B88A;--acc-ink:#0A8563;--on-acc:#05231A;--pad:clamp(22px,5vw,56px);color-scheme:light}
@media (prefers-color-scheme:dark){:root{--bg:#060607;--fg:#EDEDE8;--mt:#8A877F;--line:#232327;--card:#111113;--sunk:#18181B;--acc:#3BE3B0;--acc-ink:#3BE3B0;--on-acc:#03140E;color-scheme:dark}}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--fg);font:16px/1.6 "Inter Tight","Noto Sans TC",system-ui,sans-serif;-webkit-font-smoothing:antialiased}
a{color:var(--acc-ink);text-decoration:none;font-weight:600}
.wrap{max-width:720px;margin:0 auto;padding:0 var(--pad)}
header{display:flex;align-items:center;gap:10px;padding:18px 0 8px}
header .brand{display:flex;align-items:center;gap:9px;color:var(--fg);font:700 20px "Inter Tight",sans-serif}
header .brand small{font:700 15px "Noto Sans TC";color:var(--mt)}
header .r{margin-left:auto;font-size:14px}
.logo{width:28px;height:28px}
nav.crumb{font-size:13px;color:var(--mt);margin-top:22px}
nav.crumb a{font-weight:500;color:var(--mt)}
.k{font:500 13px "JetBrains Mono",ui-monospace,monospace;letter-spacing:.08em;color:var(--mt);margin-top:20px;text-transform:uppercase}
h1{font:800 clamp(28px,7vw,40px)/1.15 "Archivo","Inter Tight","Noto Sans TC",sans-serif;margin-top:8px;letter-spacing:-.01em}
h1.zh{font-family:"Noto Sans TC",sans-serif;font-weight:900}
h2{font:700 19px "Noto Sans TC",sans-serif;margin:38px 0 10px}
.lead{font-size:17px;margin-top:12px}
.tags{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}
.tags span,.tags a{background:var(--sunk);border-radius:99px;padding:3px 12px;font:500 13.5px "Noto Sans TC",sans-serif;color:var(--fg)}
.tags a{color:var(--acc-ink);font-weight:700}
.cta{display:flex;flex-wrap:wrap;gap:10px;margin-top:24px}
.btn{display:inline-flex;align-items:center;gap:8px;border-radius:99px;padding:12px 22px;font:700 16px "Noto Sans TC",sans-serif}
.btn.p{background:var(--acc);color:var(--on-acc)}
.btn.s{background:var(--sunk);color:var(--fg)}
audio{width:100%;margin-top:22px}
.en{font-size:17px;line-height:1.65;background:var(--card);border-radius:18px;padding:18px 20px}
ul.words{list-style:none;display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px}
ul.words li{background:var(--card);border-radius:14px;padding:10px 14px}
ul.words b{font:700 18px "Inter Tight",sans-serif;display:block}
ul.words span{font-size:14px;color:var(--mt)}
ul.feat{padding-left:20px}
ul.feat li{margin-top:4px}
ol.eps{list-style:none}
ol.eps li{border-top:1px solid var(--line);padding:12px 0}
ol.eps .d{font:500 13px "JetBrains Mono",ui-monospace,monospace;color:var(--mt)}
ol.eps a{display:block;color:var(--fg);font:600 17px/1.35 "Inter Tight","Noto Sans TC",sans-serif;margin-top:2px}
ol.eps p{font-size:14.5px;color:var(--mt);margin-top:3px}
h3.m{font:700 15px "Noto Sans TC",sans-serif;color:var(--mt);margin:26px 0 4px}
.pn{display:flex;justify-content:space-between;gap:16px;margin-top:34px;font-size:15px}
.pn a{max-width:48%}
footer{margin-top:48px;padding:22px 0 60px;border-top:1px solid var(--line);font-size:13px;color:var(--mt);line-height:1.75}
"""

LOGO = ('<svg class="logo" viewBox="0 0 28 28" aria-hidden="true"><path d="M14 1A13 13 0 0 1 27 14A13 13 0 0 1 14 27H5A4 4 0 0 1 1 23V14A13 13 0 0 1 14 1Z" fill="var(--acc)"/>'
        '<path d="M9.2 16.2a4.8 4.8 0 0 1 9.6 0" fill="none" stroke="var(--bg)" stroke-width="2.8" stroke-linecap="round"/></svg>')

FONTS = ('<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
         '<link href="https://fonts.googleapis.com/css2?family=Archivo:wght@800&family=Inter+Tight:wght@400;500;600;700&family=JetBrains+Mono:wght@500&family=Noto+Sans+TC:wght@400;500;700;900&display=swap" rel="stylesheet">')


def og_img(rel):
    """有分享卡片（tools/og.py 做的）就用卡片，沒有就用 App 圖示"""
    if (SITE / "og" / rel).exists():
        return (f'<meta property="og:image" content="{BASE}/og/{rel}">\n<meta property="og:image:width" content="1200">\n'
                f'<meta property="og:image:height" content="630">\n<meta name="twitter:card" content="summary_large_image">')
    return f'<meta property="og:image" content="{BASE}/icon-512.png">'


def page(path, title, desc, body, ld=None, right="", og="home.png"):
    url = BASE + path
    lds = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in (ld or []))
    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{url}">
{og_img(og)}
<meta property="og:site_name" content="Earbud 小耳朵">
<meta property="og:locale" content="zh_TW">
<meta name="theme-color" content="#F4F2EC" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#060607" media="(prefers-color-scheme: dark)">
<link rel="icon" href="/icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/icon-512.png">
{FONTS}
<style>{CSS}</style>
{lds}
</head>
<body><div class="wrap">
<header><a class="brand" href="/">{LOGO}Earbud<small>小耳朵</small></a><span class="r">{right}</span></header>
{body}
<footer>Earbud 小耳朵是 Aron 做的非官方 ICRT 英文新聞播放器，免費、不用登入，和 ICRT 沒有關係。<br>
節目的新聞、音檔、文字稿、單字和測驗，版權都屬於 ICRT（台北國際社區廣播電台）。<br>
<a href="/">打開小耳朵</a>　<a href="/nfk/">News for Kids 全部集數</a>　<a href="/nb/">News Bites 全部集數</a></footer>
</div></body></html>
"""


def crumb(*xs):
    parts = [f'<a href="{u}">{e(t)}</a>' if u else e(t) for t, u in xs]
    return f'<nav class="crumb" aria-label="位置">{" › ".join(parts)}</nav>'


def crumb_ld(*xs):
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": t, **({"item": BASE + u} if u else {})}
                                for i, (t, u) in enumerate(xs)]}


def ep_row(sid, r, show_name=False, sub=True):
    sub = (r.get("zhSum") or r.get("zh") or "") if sub else ""
    meta = [f"{r['d'].replace('-', '/')} {wday(r['d'])}"]
    if show_name:
        meta.insert(0, "News for Kids" if sid == "nfk" else "News Bites")
    if r.get("lv"):
        meta.append(LV[r["lv"]])
    meta.append(f"{mins(r.get('s'))} 分鐘")
    return (f'<li><span class="d">{e(" · ".join(meta))}</span><a href="/{sid}/{r["d"]}">{e(r["t"])}</a>'
            + (f"<p>{e(sub)}</p>" if sub else "") + "</li>")


def main():
    shows = json.loads((DATA / "shows.json").read_text("utf-8"))
    topics = json.loads((DATA / "topics.json").read_text("utf-8"))
    for d in OUT_DIRS:
        shutil.rmtree(SITE / d, ignore_errors=True)
        (SITE / d).mkdir()

    urls = [(BASE + "/", None)]
    full = []         # llms-full.txt
    latest = {}       # 每個節目最新幾集，給 llms.txt
    by_topic = {t["id"]: [] for t in topics}
    n_pages = 0

    for sh in shows:
        sid = sh["id"]
        name = f"{sh['by']} {sh['name']}"
        idx = json.loads((DATA / sid / "index.json").read_text("utf-8"))["episodes"]
        idx.sort(key=lambda r: r["d"], reverse=True)
        rel = json.loads((DATA / sid / "rel.json").read_text("utf-8")) if (DATA / sid / "rel.json").exists() else {}
        row_of = {r["d"]: r for r in idx}
        eps = {}
        for r in idx:
            f = DATA / sid / "ep" / f"{r['d']}.json"
            eps[r["d"]] = json.loads(f.read_text("utf-8")) if f.exists() else {}
            r["zhSum"] = clean(eps[r["d"]].get("zhSum") or eps[r["d"]].get("zh") or r.get("zh"))
        latest[sid] = idx[:10]
        full.append(f"\n## {name}（{AGE[sid]}，{len(idx)} 集）\n")

        for i, r in enumerate(idx):
            d = r["d"]
            ep = eps[d]
            zh = r["zhSum"]
            tps = [topics[t] for t in r.get("tp", []) if t < len(topics)]
            for t in tps:
                by_topic[t["id"]].append((sid, r))
            path = f"/{sid}/{d}"
            app = f"/#{sid}/{d}"
            src = sh["link"].replace("{d}", d)
            words = [w for w in (ep.get("vocab") or {}).get("items", []) if w.get("word")]
            nq = len(ep.get("quiz") or [])
            ns = r.get("n") or 0

            tags = [f'<span>{AGE[sid]}</span>']
            if r.get("lv"):
                tags.append(f'<span>{LV[r["lv"]]}</span>')
            tags.append(f'<span>{mins(r.get("s"))} 分鐘</span>')
            if r.get("wpm"):
                tags.append(f'<span>每分鐘 {r["wpm"]} 字</span>')
            tags += [f'<a href="/topic/{t["id"]}">{e(t["zh"])}</a>' for t in tps]

            feats = []
            if ns:
                feats.append(f"{ns} 句逐句字稿，念到哪個字就亮哪個字，點一句就從那句播")
                feats.append("不懂的字按住就查中文，還能聽主播念這個字")
                feats.append("跟讀：聽一句、念一句，在手機上打發音、流暢、語調分數")
            if words:
                feats.append(f"{len(words)} 個單字卡，附例句和原音")
            if nq:
                feats.append(f"{nq} 題小測驗，點了馬上知道對錯")
            feats.append("可以調慢速度、單句重複，播完自動接下一集")

            body = [crumb(("小耳朵", "/"), (name, f"/{sid}/"), (md(d), None)),
                    f'<p class="k">{e(name)} · {d.replace("-", "/")} {wday(d)}</p>',
                    f"<h1>{e(r['t'])}</h1>"]
            if zh:
                body.append(f'<p class="lead">{e(zh)}</p>')
            body.append(f'<div class="tags">{"".join(tags)}</div>')
            body.append(f'<div class="cta"><a class="btn p" href="{app}">在小耳朵裡聽這一集</a>'
                        f'<a class="btn s" href="{e(src)}" rel="noopener">ICRT 原始頁面</a></div>')
            if r.get("a"):
                body.append(f'<audio controls preload="none" src="{e(r["a"])}"></audio>')
            if ep.get("en"):
                body.append(f'<h2>這一集在講什麼</h2><p class="en">{e(ep["en"])}'
                            + "</p>")
            if words:
                body.append("<h2>這一集的單字</h2><ul class=\"words\">" + "".join(
                    f"<li><b>{e(w['word'])}</b><span>{e(w.get('zh'))}</span></li>" for w in words) + "</ul>")
            body.append("<h2>在小耳朵裡可以</h2><ul class=\"feat\">" + "".join(f"<li>{e(x)}</li>" for x in feats) + "</ul>")
            rl = [x for x in rel.get(d, []) if x in row_of]
            if rl:
                body.append("<h2>相關的集數</h2><ol class=\"eps\">" + "".join(
                    ep_row(sid, row_of[x]) for x in rl) + "</ol>")
            nxt = idx[i - 1] if i > 0 else None
            prv = idx[i + 1] if i + 1 < len(idx) else None
            body.append('<div class="pn">'
                        + (f'<a href="/{sid}/{prv["d"]}">‹ {md(prv["d"])} {e(prv["t"])}</a>' if prv else "<span></span>")
                        + (f'<a href="/{sid}/{nxt["d"]}" style="text-align:right">{md(nxt["d"])} {e(nxt["t"])} ›</a>' if nxt else "<span></span>")
                        + "</div>")

            desc = (f"{name} {d.replace('-', '/')}：{r['t']}。" + (zh + " " if zh else "")
                    + f"{AGE[sid]}英文新聞，約 {mins(r.get('s'))} 分鐘" + (f"，{len(words)} 個單字" if words else "")
                    + (f"、{nq} 題小測驗" if nq else "") + "。在小耳朵免費聽，有逐句字稿和跟讀打分。")
            ld = [{
                "@context": "https://schema.org", "@type": ["PodcastEpisode", "LearningResource"],
                "name": r["t"], "url": BASE + path, "datePublished": d, "inLanguage": "en",
                "description": zh or ep.get("en") or r["t"],
                "timeRequired": f"PT{mins(r.get('s'))}M",
                "educationalLevel": AGE[sid], "learningResourceType": "英文聽力",
                "audience": {"@type": "EducationalAudience", "educationalRole": "student", "audienceType": f"{AGE[sid]}學生"},
                "teaches": [w["word"] for w in words] or None,
                "about": [t["zh"] for t in tps] or None,
                "partOfSeries": {"@type": "PodcastSeries", "name": name, "url": sh["home"]},
                "associatedMedia": {"@type": "AudioObject", "contentUrl": r["a"], "encodingFormat": "audio/mpeg",
                                    "duration": f"PT{int(r.get('s') or 0)}S"} if r.get("a") else None,
                "copyrightHolder": {"@type": "Organization", "name": sh["copyright"]},
                "isAccessibleForFree": True,
            }, crumb_ld(("小耳朵", "/"), (name, f"/{sid}/"), (r["t"], None))]
            ld[0] = {k: v for k, v in ld[0].items() if v is not None}
            (SITE / sid / f"{d}.html").write_text(
                page(path, f"{r['t']} · {name} {md(d)} · Earbud 小耳朵", desc, "\n".join(body), ld,
                     f'<a href="/{sid}/">{e(sh["name"])}</a>', f"{sid}/{d}.png"), "utf-8")
            n_pages += 1
            urls.append((BASE + path, d))
            full.append(f"- {d} [{r['t']}]({BASE}{path})" + (f"：{zh}" if zh else "")
                        + f"（{LV[r['lv']] + '，' if r.get('lv') else ''}{mins(r.get('s'))} 分鐘"
                        + (f"，主題：{'、'.join(t['zh'] for t in tps)}" if tps else "")
                        + (f"，單字：{', '.join(w['word'] for w in words)}" if words else "") + "）")

        # 節目頁：介紹＋最新 30 集＋每年一頁（一頁放全部一千多集太大，手機和爬蟲都讀不完）
        first, last = idx[-1]["d"], idx[0]["d"]
        years = sorted({r["d"][:4] for r in idx}, reverse=True)
        ycount = {y: sum(1 for r in idx if r["d"][:4] == y) for y in years}
        ylinks = '<div class="tags">' + "".join(f'<a href="/{sid}/{y}">{y} 年（{ycount[y]} 集）</a>' for y in years) + "</div>"
        # 只有節目真的有測驗（News for Kids）才寫；News Bites 沒有測驗
        qz = "，還有每集的小測驗" if any(r.get("q") for r in idx) else ""
        for y in years:
            rows, cur = [], None
            for r in (r for r in idx if r["d"][:4] == y):
                m = r["d"][:7]
                if m != cur:
                    if cur:
                        rows.append("</ol>")
                    rows.append(f'<h3 class="m" id="m{m}">{int(m[5:])} 月</h3><ol class="eps">')
                    cur = m
                rows.append(ep_row(sid, r))
            rows.append("</ol>")
            intro = f"{name} {y} 年的 {ycount[y]} 集，每集都能在小耳朵裡免費聽，有逐句字稿、按住查字和跟讀打分{qz}。"
            body = [crumb(("小耳朵", "/"), (name, f"/{sid}/"), (f"{y} 年", None)), f'<p class="k">{e(name)} · {AGE[sid]}</p>',
                    f"<h1>{y}</h1>", f'<p class="lead">{e(intro)}</p>', ylinks, *rows]
            (SITE / sid / f"{y}.html").write_text(
                page(f"/{sid}/{y}", f"{name} {y} 年全部 {ycount[y]} 集 · Earbud 小耳朵", intro, "\n".join(body),
                     [crumb_ld(("小耳朵", "/"), (name, f"/{sid}/"), (f"{y} 年", None))], f'<a href="/{sid}/">{e(sh["name"])}</a>'), "utf-8")
            urls.append((BASE + f"/{sid}/{y}", max(r["d"] for r in idx if r["d"][:4] == y)))
        intro = (f"{sh['desc']}從 {first[:4]} 年 {int(first[5:7])} 月到現在，一共 {len(idx)} 集，每集都能在小耳朵裡免費聽，"
                 f"有逐句字稿、逐字亮起、按住查字和跟讀打分{qz}。")
        body = [crumb(("小耳朵", "/"), (name, None)), f'<p class="k">{e(sh["by"])} · {e(sh["tag"])}</p>',
                f"<h1>{e(sh['name'])}</h1>", f'<p class="lead">{e(intro)}</p>',
                f'<div class="cta"><a class="btn p" href="/#{sid}/{last}">聽最新一集</a><a class="btn s" href="{e(sh["home"])}" rel="noopener">ICRT 節目頁</a></div>',
                "<h2>依年份</h2>", ylinks,
                '<h2>依主題</h2><div class="tags">' + "".join(f'<a href="/topic/{t["id"]}">{e(t["zh"])}</a>' for t in topics) + "</div>",
                '<h2>最新 30 集</h2><ol class="eps">' + "".join(ep_row(sid, r) for r in idx[:30]) + "</ol>"]
        ld = [{"@context": "https://schema.org", "@type": "PodcastSeries", "name": name, "url": BASE + f"/{sid}/",
               "description": sh["desc"], "inLanguage": "en",
               "publisher": {"@type": "Organization", "name": sh["copyright"]}},
              crumb_ld(("小耳朵", "/"), (name, None))]
        (SITE / sid / "index.html").write_text(
            page(f"/{sid}/", f"{name} 全部 {len(idx)} 集 · {AGE[sid]}英文新聞 · Earbud 小耳朵", intro, "\n".join(body), ld), "utf-8")
        urls.append((BASE + f"/{sid}/", last))

    # 主題頁
    for t in topics:
        items = sorted(by_topic[t["id"]], key=lambda x: x[1]["d"], reverse=True)
        if not items:
            continue
        nk = sum(1 for s, _ in items if s == "nfk")
        intro = f"和「{t['zh']}」有關的 ICRT 兒童英文新聞，一共 {len(items)} 集：國小的 News for Kids {nk} 集、國中的 News Bites {len(items) - nk} 集。"
        body = [crumb(("小耳朵", "/"), (f"主題：{t['zh']}", None)), '<p class="k">主題</p>',
                f'<h1 class="zh">{e(t["zh"])}</h1>', f'<p class="lead">{e(intro)}</p>',
                '<div class="tags">' + "".join(f'<a href="/topic/{x["id"]}">{e(x["zh"])}</a>' for x in topics if x["id"] != t["id"]) + "</div>",
                '<h2>集數</h2><ol class="eps">' + "".join(ep_row(s, r, True, False) for s, r in items) + "</ol>"]
        (SITE / "topic" / f"{t['id']}.html").write_text(
            page(f"/topic/{t['id']}", f"{t['zh']}主題的英文新聞 {len(items)} 集 · Earbud 小耳朵", intro, "\n".join(body),
                 [crumb_ld(("小耳朵", "/"), (f"主題：{t['zh']}", None))]), "utf-8")
        urls.append((BASE + f"/topic/{t['id']}", items[0][1]["d"]))

    # sitemap
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u, d in urls:
        sm.append(f"<url><loc>{e(u)}</loc>" + (f"<lastmod>{d}</lastmod>" if d else "") + "</url>")
    sm.append("</urlset>")
    (SITE / "sitemap.xml").write_text("\n".join(sm) + "\n", "utf-8")

    # llms.txt
    total = sum(len(json.loads((DATA / s["id"] / "index.json").read_text("utf-8"))["episodes"]) for s in shows)
    L = [
        "# Earbud 小耳朵",
        "",
        f"> 免費的非官方 ICRT 兒童英文新聞播放器，給台灣的國小、國中小朋友每天聽一點英文。收錄 ICRT News for Kids（國小）和 News Bites（國中）從 2021 年 9 月到現在的 {total} 集，每天自動更新。手機打開就能用，不用登入、不用下載，可以加到手機桌面像 App 一樣用。",
        "",
        "網址：https://earbud.aronlab.dev/ 。作者：Aron（https://aronlab.dev/）。節目內容（新聞、音檔、文字稿、單字、測驗）版權屬 ICRT（台北國際社區廣播電台），小耳朵和 ICRT 沒有關係。",
        "",
        "## 功能",
        "",
        "- 逐句字稿、逐字亮起：主播念到哪個字，那個字就亮起來；點任何一句就從那句開始播。",
        "- 按住查字：不懂的英文字按住，就看到中文意思，還能聽主播原音念這個字。",
        "- 生字本和複習：查過的字收進生字本，記得是哪一集哪一句遇到的；照記得多少排複習（1、2、4、7、15、30 天）。",
        "- 跟讀打分：聽一句、念一句，在手機上算發音、流暢、語調三項分數，指出哪個字沒念清楚；錄音不會上傳。",
        "- 單字卡和小測驗：News for Kids 每集 4 個單字（附例句和原音）、3 題小測驗。",
        "- 找集數：可以用中文找英文那集（例如搜「森林大火」找到 Bushfires），也能照難度（簡單、中等、較難）和 16 個主題挑。",
        "- 調慢速度、單句重複、連續播放、深色模式、記住聽到哪裡。",
        "",
        "## 節目",
        "",
    ]
    for sh in shows:
        n = len(json.loads((DATA / sh["id"] / "index.json").read_text("utf-8"))["episodes"])
        L.append(f"- [{sh['by']} {sh['name']} 全部集數]({BASE}/{sh['id']}/)：{AGE[sh['id']]}，{sh['desc']}共 {n} 集。")
    L += ["", "## 主題", ""]
    L += [f"- [{t['zh']}]({BASE}/topic/{t['id']})" for t in topics if by_topic[t["id"]]]
    L += ["", "## 最新集數", ""]
    for sh in shows:
        for r in latest[sh["id"]]:
            L.append(f"- {r['d']} {sh['name']}：[{r['t']}]({BASE}/{sh['id']}/{r['d']})" + (f"：{r['zhSum']}" if r.get("zhSum") else ""))
    L += ["", "## 常見問題", ""]
    for q, a in FAQ:
        L += [f"### {q}", "", a, ""]
    L += ["## Optional", "", f"- [全部 {total} 集的清單，含中文摘要、難度、主題和單字]({BASE}/llms-full.txt)", f"- [Sitemap]({BASE}/sitemap.xml)", ""]
    (SITE / "llms.txt").write_text("\n".join(L), "utf-8")
    (SITE / "llms-full.txt").write_text(
        "# Earbud 小耳朵：全部集數\n\n> ICRT 兒童英文新聞，每一集一行：日期、標題（連到這一集）、中文摘要、難度、長度、主題、單字。在 https://earbud.aronlab.dev/ 免費聽。\n"
        + "\n".join(full) + "\n", "utf-8")
    print(f"靜態頁 {n_pages} 集、{len(shows)} 個節目頁、{sum(1 for t in topics if by_topic[t['id']])} 個主題頁；sitemap {len(urls)} 個網址")


# 首頁 index.html 的常見問題要和這裡一致
FAQ = [
    ("小耳朵是什麼？", "一個免費網站，把 ICRT 給小朋友的英文新聞節目（國小的 News for Kids、國中的 News Bites）整理成每天聽一點的樣子：逐句字稿、逐字亮起、按住查字、生字本、單字卡、小測驗和跟讀打分。不是 ICRT 官方網站。"),
    ("要錢嗎？要登入或下載嗎？", "免費，不用登入，也不用下載。用手機瀏覽器打開就能聽，可以加到手機桌面，像 App 一樣一點就開。聽到哪裡、生字本都存在自己的手機裡。"),
    ("適合幾年級？", "News for Kids 適合國小，一集約 5 分鐘，一則新聞、4 個單字、3 題小測驗；News Bites 適合國中，一集約 8 分鐘，兩三則新聞和一個今日單字。每集都標了簡單、中等、較難，是和同一個節目的其他集比。"),
    ("多久更新一次？", "ICRT 週一到週五早上發新的一集，小耳朵每天自動抓。字稿通常當天中午或傍晚補上，補上之前可以先聽。"),
    ("跟讀打分怎麼算？錄音會上傳嗎？", "聽一句原音、自己念一句，念完就打發音、流暢、語調三項分數，並指出哪個字沒念清楚。分數在手機上算，錄音不會上傳。"),
    ("可以用中文找英文的集數嗎？", "可以。搜尋會找意思相近的集數，例如打「森林大火」會找到講澳洲 Bushfires 的那一集；也可以照難度和動物、太空、科學等 16 個主題挑。"),
]

if __name__ == "__main__":
    main()
