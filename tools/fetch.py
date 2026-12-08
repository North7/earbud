#!/usr/bin/env python3
"""抓 News for Kids 的集數清單（官方 Podcast RSS）和每集文字稿（ICRT News Lunchbox）。

輸出：
  site/data/index.json        全部集數（輕量：標題、日期、音檔、中文一句）
  site/data/ep/YYYY-MM-DD.json 最近 N 集的完整內容（文字稿、單字、測驗）

用法：python3 tools/fetch.py [--max-new 60]
從最新往舊抓還沒有的文字稿，每次最多抓 --max-new 集：每天跑一次，新的一集
一定先抓，剩下的額度慢慢回補舊集數。查過沒有文字稿的日期記在 missing.json，
三天後就不再重查。
"""
import argparse, html, json, re, sys, time, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "site" / "data"
EP_DIR = DATA / "ep"
RSS = "https://anchor.fm/s/fbf5f338/podcast/rss"
LUNCHBOX = ("https://www.icrt.com.tw/news_lunchbox.php?s_date={d}&e_date={d}"
            "&mlevel1=7&mlevel2=96&mlevel3=")
UA = {"User-Agent": "Mozilla/5.0 (personal news-for-kids player)"}
CJK = re.compile(r"[㐀-鿿　-〿＀-￯]")


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode("utf-8", errors="ignore")


def strip_tags(s):
    s = re.sub(r"<br\s*/?>|</p>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).replace("\xa0", " ")


# ---------- RSS ----------
def parse_rss(xml_text):
    root = ET.fromstring(xml_text)
    eps = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        pub = parsedate_to_datetime(it.findtext("pubDate"))
        # 22:00 GMT = 隔天早上 6:00 台灣時間，日期用台灣時間
        date = (pub + timedelta(hours=8)).strftime("%Y-%m-%d")
        enc = it.find("enclosure")
        audio = enc.get("url") if enc is not None else ""
        dur = it.findtext("{http://www.itunes.com/dtds/podcast-1.0.dtd}duration") or ""
        desc = strip_tags(it.findtext("description") or "")
        paras = [p.strip() for p in desc.split("\n") if p.strip()]
        paras = [p for p in paras if not re.match(r"^click\s*here", p, re.I)
                 and "full transcript" not in p.lower()]
        zh = " ".join(p for p in paras if CJK.search(p))
        en = " ".join(p for p in paras if not CJK.search(p))
        eps.append({"date": date, "title": title, "audio": audio,
                    "dur": to_sec(dur), "zh": zh, "en": en})
    # 同一天偶爾有兩集（重發），保留最新的那筆
    seen, out = set(), []
    for e in sorted(eps, key=lambda e: e["date"], reverse=True):
        if e["date"] in seen:
            continue
        seen.add(e["date"])
        out.append(e)
    return out


def to_sec(d):
    try:
        parts = [int(x) for x in d.split(":")]
    except ValueError:
        return 0
    s = 0
    for p in parts:
        s = s * 60 + p
    return s


# ---------- 文字稿 ----------
def kids_block(page):
    """從 Lunchbox 頁面取出『News for Kids 文字檔』那一段的純文字。"""
    i = page.find("News for Kids 文字檔")
    if i < 0:
        return None
    j = page.find('<div class="txts">', i)
    if j < 0:
        return None
    k = page.find("</div>", j)
    raw = page[j + len('<div class="txts">'):k]
    text = strip_tags(raw)
    return text


def split_sentences(text):
    text = re.sub(r"\s+", " ", text).strip()
    parts = re.split(r"(?<=[.!?…])[\"”’]?\s+(?=[A-Z\"“‘(0-9])", text)
    # re.split 把引號吃掉了：改用 finditer 保留原字
    out, start = [], 0
    for m in re.finditer(r"[.!?…][\"”’)]*\s+(?=[A-Z\"“‘(0-9])", text):
        out.append(text[start:m.end()].strip())
        start = m.end()
    tail = text[start:].strip()
    if tail:
        out.append(tail)
    return out or parts


def parse_story(lines):
    """lines：故事段（標題之後到第一條 ---- 之前），保留空行。
    回傳 chunks：[{paras: [[句, 句], ...], zh: "中文"}]"""
    chunks, paras, cur = [], [], []

    def flush_para():
        nonlocal cur
        if cur:
            paras.extend([split_sentences(" ".join(cur))])
            cur = []

    for ln in lines:
        s = ln.strip()
        if not s:
            flush_para()
            continue
        if CJK.search(s) and len(CJK.findall(s)) > len(s) * 0.3:
            flush_para()
            if paras:
                chunks.append({"paras": paras, "zh": s})
                paras = []
            elif chunks:
                chunks[-1]["zh"] += s
            else:
                chunks.append({"paras": [], "zh": s})
            continue
        cur.append(s)
    flush_para()
    if paras:
        chunks.append({"paras": paras, "zh": ""})
    return chunks


def split_en_zh(s):
    m = CJK.search(s)
    if not m:
        return s.strip(), ""
    return s[:m.start()].strip(), s[m.start():].strip()


def parse_vocab(lines):
    intro, items, cur = "", [], None
    for ln in lines:
        s = ln.strip()
        if not s or s.lower() == "vocabulary":
            continue
        if s.startswith("請跟我一起讀"):
            break
        m = re.match(r"^(\d+)[.、]\s*(.+)$", s)
        if m:
            word, meaning = split_en_zh(m.group(2))
            cur = {"word": word, "zh": meaning.rstrip("。"), "ex": []}
            items.append(cur)
            continue
        if cur is None:
            intro += s
            continue
        en, zh = split_en_zh(s)
        cur["ex"].append({"en": en, "zh": zh})
    return {"intro": intro, "items": items}


def parse_quiz(lines):
    qs, answers, cur, in_ans = [], {}, None, False
    for ln in lines:
        s = ln.strip()
        if not s or s.lower() == "quiz":
            continue
        if s.lower().startswith("answer"):
            in_ans = True
            continue
        if in_ans:
            m = re.match(r"^(\d+)[.)]\s*([a-dA-D])", s)
            if m:
                answers[int(m.group(1))] = "abcd".index(m.group(2).lower())
            continue
        m = re.match(r"^(\d+)[.)]\s*(.+)$", s)
        if m:
            cur = {"q": m.group(2), "opts": []}
            qs.append(cur)
            continue
        m = re.match(r"^([a-dA-D])[.)]\s*(.+)$", s)
        if m and cur is not None:
            cur["opts"].append(m.group(2))
            continue
        if cur is not None and not cur["opts"]:
            cur["q"] += " " + s
    for i, q in enumerate(qs, 1):
        q["a"] = answers.get(i, -1)
    return qs


def parse_transcript(text):
    lines = text.replace("\r", "").split("\n")
    # 依 ---- 分段
    sections, cur = [], []
    for ln in lines:
        if re.match(r"^\s*-{8,}\s*$", ln):
            sections.append(cur)
            cur = []
        else:
            cur.append(ln)
    sections.append(cur)
    story_lines = sections[0]
    # 去掉開頭的底線、空行，第一行非空就是標題
    title = ""
    body = []
    for ln in story_lines:
        s = ln.strip()
        if not title:
            if not s or set(s) <= {"_"}:
                continue
            title = s
            continue
        body.append(ln)
    vocab, quiz = {"intro": "", "items": []}, []
    for sec in sections[1:]:
        head = next((l.strip().lower() for l in sec if l.strip()), "")
        if head.startswith("vocab"):
            vocab = parse_vocab(sec)
        elif head.startswith("quiz"):
            quiz = parse_quiz(sec)
    return {"title": title, "story": parse_story(body), "vocab": vocab, "quiz": quiz}


def fetch_episode(ep):
    page = get(LUNCHBOX.format(d=ep["date"]))
    block = kids_block(page)
    if not block:
        return None
    t = parse_transcript(block)
    # ICRT 自己的音檔（備用來源）
    m = re.search(r'src="(https://www\.icrt\.com\.tw//?en/ext/rss/LunchBox/\d+NK\.mp3)"', page)
    return {**ep, **t, "rssTitle": ep["title"], "title": t["title"] or ep["title"],
            "audioAlt": m.group(1) if m else ""}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-new", type=int, default=60, help="這次最多抓幾集新的文字稿")
    ap.add_argument("--rss-file", help="用本機的 RSS 檔（測試用）")
    ap.add_argument("--index-only", action="store_true", help="只重寫 index.json")
    args = ap.parse_args()

    EP_DIR.mkdir(parents=True, exist_ok=True)
    xml_text = Path(args.rss_file).read_text("utf-8") if args.rss_file else get(RSS)
    eps = parse_rss(xml_text)
    print(f"RSS：{len(eps)} 集，最新 {eps[0]['date']} {eps[0]['title']}")
    if args.index_only:
        write_index(eps)
        return

    have = {p.stem for p in EP_DIR.glob("*.json")}
    miss_file = DATA / "missing.json"
    missing = json.loads(miss_file.read_text("utf-8")) if miss_file.exists() else {}
    today = datetime.utcnow() + timedelta(hours=8)
    budget = args.max_new
    for ep in eps:
        if budget <= 0:
            break
        if ep["date"] in have:
            continue
        # 查過沒有、而且已經是三天前的集數：不再重查
        if ep["date"] in missing and (today - datetime.fromisoformat(ep["date"])).days > 3:
            continue
        budget -= 1
        try:
            full = fetch_episode(ep)
        except Exception as e:  # 單集失敗不擋整批
            print(f"  ✗ {ep['date']} {e}", file=sys.stderr)
            continue
        if not full or not full["story"]:
            missing[ep["date"]] = 1
            print(f"  – {ep['date']} 沒有文字稿")
            continue
        missing.pop(ep["date"], None)
        (EP_DIR / f"{ep['date']}.json").write_text(
            json.dumps(full, ensure_ascii=False, indent=1), "utf-8")
        n = sum(len(p) for c in full["story"] for p in c["paras"])
        print(f"  ✓ {ep['date']} {full['title']}（{n} 句、{len(full['vocab']['items'])} 單字、{len(full['quiz'])} 題）")
        time.sleep(0.6)
    miss_file.write_text(json.dumps(missing, sort_keys=True), "utf-8")
    write_index(eps)


STOP = set("the a an and or but to of in on at for is are was were be been it its this that these those "
           "they them their he she his her him we you i my your our with from as by so do did does not no "
           "can could will would have has had there here what when where who how why very".split())


def search_doc(e):
    """模糊搜尋用：文字稿裡的中文（段落翻譯、單字、例句）＋英文字（去重、去掉常見小字）。"""
    zh = [c["zh"] for c in e["story"] if c.get("zh")]
    zh += [e["vocab"].get("intro", "")]
    for v in e["vocab"]["items"]:
        zh.append(v["zh"])
        zh += [x["zh"] for x in v["ex"] if x.get("zh")]
    words, seen = [], set()
    texts = [s for c in e["story"] for p in c["paras"] for s in p]
    texts += [v["word"] for v in e["vocab"]["items"]]
    for w in re.findall(r"[A-Za-z][A-Za-z'-]+", " ".join(texts)):
        w = w.lower().strip("'-")
        if len(w) < 3 or w in STOP or w in seen:
            continue
        seen.add(w)
        words.append(w)
    return "｜".join(z for z in zh if z), " ".join(words)


def write_index(eps):
    """首頁和列表用的輕量清單（index.json），和模糊搜尋用的全文（search.json）。"""
    stats, search = {}, {}
    for f in EP_DIR.glob("*.json"):
        e = json.loads(f.read_text("utf-8"))
        search[f.stem] = search_doc(e)
        stats[f.stem] = (sum(len(p) for c in e["story"] for p in c["paras"]),
                         len(e["vocab"]["items"]), len(e["quiz"]),
                         1 if e.get("aligned") else 0, e.get("title") or "")
    index = []
    for e in eps:
        row = {"d": e["date"], "t": e["title"], "a": e["audio"], "s": e["dur"], "zh": e["zh"]}
        if e["date"] in stats:
            n, v, q, al, title = stats[e["date"]]
            row.update({"n": n, "v": v, "q": q, "al": al})
        index.append(row)
    (DATA / "index.json").write_text(json.dumps(
        {"updated": (datetime.utcnow() + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M"),
         "episodes": index}, ensure_ascii=False, separators=(",", ":")), "utf-8")
    (DATA / "search.json").write_text(json.dumps(
        dict(sorted(search.items(), reverse=True)), ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(f"index.json：{len(index)} 集，其中 {len(stats)} 集有文字稿、"
          f"{sum(1 for s in stats.values() if s[3])} 集有時間軸")


if __name__ == "__main__":
    main()
