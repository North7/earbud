#!/usr/bin/env python3
"""抓每個節目的集數清單（官方 Podcast RSS）和每集文字稿。節目寫在 tools/shows.json。

輸出（每個節目一個資料夾，例如 site/data/nfk/）：
  index.json          全部集數（輕量：標題、日期、音檔、中文一句、句數）
  search.json         模糊搜尋用的全文
  ep/YYYY-MM-DD.json  每集的完整內容（文字稿、單字、測驗）
另外 site/data/shows.json 是網頁用的節目清單。

文字稿來源目前支援 icrt-lunchbox（ICRT News Lunchbox 每天一頁，用 section 找到那個節目的段落）；
沒有 transcript 設定的節目就只有音檔。

用法：python3 tools/fetch.py [--show nfk] [--max-new 60]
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
SITE_DATA = ROOT / "site" / "data"
SHOWS = json.loads((ROOT / "tools" / "shows.json").read_text("utf-8"))
UA = {"User-Agent": "Mozilla/5.0 (personal news-for-kids player)"}


def show_dir(show):
    return SITE_DATA / show["id"]


def pick_shows(arg):
    return [s for s in SHOWS if not arg or s["id"] == arg]
CJK = re.compile(r"[㐀-鿿　-〿＀-￯]")


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode("utf-8", errors="ignore")


def strip_tags(s):
    s = re.sub(r"<br\s*/?>|</p>|</div>", "\n", s)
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
        desc = strip_tags(it.findtext("description") or "").replace("**", "")  # 國中 RSS 用 ** 標粗體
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
def lunchbox_block(page, section):
    """從 Lunchbox 頁面取出某個節目（例如『News for Kids 文字檔』）那一段的純文字。"""
    i = page.find(section)
    if i < 0:
        return None
    j = page.find('<div class="txts">', i)
    if j < 0:
        return None
    # 有些集數每一行各包一層 <div>：要把 div 開關配對，找到 txts 真正的結尾（不能停在第一個 </div>）
    start = j + len('<div class="txts">')
    end, depth = len(page), 1
    for m in re.finditer(r"<(/?)div\b[^>]*>", page[start:]):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            end = start + m.start()
            break
    raw = page[start:end]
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

    # ICRT 的字稿常常照版面折行：同一段裡的每一行之間也隔一個空行，真正換段時空得比較多。
    # 先算每行前面空了幾行；空行數有多有少時，只有比最少的還多才算換段。
    # 另外上一行沒有句尾標點、下一行小寫開頭，一定是同一句被折開，不換段。
    items, blanks = [], 0
    for ln in lines:
        s = ln.strip()
        if not s:
            blanks += 1
            continue
        items.append((s, blanks))
        blanks = 0
    gaps = [b for i, (t, b) in enumerate(items) if i and not zh_line(t) and not zh_line(items[i - 1][0])]
    base = min(gaps) if gaps else 0
    varied = bool(gaps) and max(gaps) > base

    for s, b in items:
        brk = b > base if varied else b > 0
        if brk and cur and not re.search(r"""[.!?…:;"”’)]\s*$""", cur[-1]) and s[:1].islower():
            brk = False
        if brk:
            flush_para()
        if zh_line(s):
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


PAREN = r"[(（][^()（）]*[)）]"


def zh_line(s):
    rest = re.sub(PAREN, "", s)
    return bool(CJK.search(rest)) and len(CJK.findall(rest)) > len(rest) * 0.3


def split_en_zh(s):
    m = CJK.search(s)
    if not m:
        return s.strip(), ""
    return s[:m.start()].strip(), s[m.start():].strip()


def parse_vocab(lines):
    """單字一般是「1. word 中文」；也有用「o word 中文」當項目符號的，和完全沒編號、單獨一行「word 中文」的。"""
    intro, items, cur = "", [], None
    numbered = any(re.match(r"^\s*\d+[.、)）]", ln) for ln in lines)
    for ln in lines:
        s = ln.strip()
        if not s or s.lower() == "vocabulary":
            continue
        if s.startswith("請跟我一起讀"):
            break
        m = re.match(r"^(\d+)[.、)）]\s*(.+)$", s)  # 編號有「1.」「1、」也有「1)」
        if m:
            word, meaning = split_en_zh(m.group(2))
            cur = {"word": word, "zh": meaning.rstrip("。"), "ex": []}
            items.append(cur)
            continue
        m = re.match(r"^(?:o|•|●|·)\s+([A-Za-z][A-Za-z'’ -]*?)\s*([㐀-鿿][^。.!?]*)[。.]?\s*(.*)$", s)
        if not m and not numbered:
            m = re.match(r"^([A-Za-z][A-Za-z'’ -]{0,30}?)\s*([㐀-鿿][^A-Za-z]*?)[。.]?()$", s)
            if m and len(m.group(1).split()) > 4:
                m = None
        if m:
            cur = {"word": m.group(1).strip(), "zh": m.group(2).strip(), "ex": []}
            items.append(cur)
            if m.group(3):
                en, zh = split_en_zh(m.group(3))
                cur["ex"].append({"en": en, "zh": zh})
            continue
        if cur is None:
            intro += s
            continue
        en, zh = split_en_zh(s)
        cur["ex"].append({"en": en, "zh": zh})
    # 結尾「跟我一起讀」常把單字再列一次：沒有例句、又和前面同一個字的，不算新單字
    seen, kept = set(), []
    for v in items:
        if v["ex"] or v["word"].lower() not in seen:
            kept.append(v)
        seen.add(v["word"].lower())
    items = kept
    return {"intro": intro, "items": items}


def parse_quiz(lines):
    """題號有「1.」「1)」「Q1:」；選項有「a.」「a)」「A:」；答案有「1. b」「1: C」「1 C」，也有一行寫完「1. C 2. C 3. C」
    或只寫一排字母的。少數集數題目和選項都沒編號（前面是「o」項目符號）：問號結尾的是題目，後面幾行是選項。
    答案寫不出合法選項（「None of the above」、漏寫）時記 -1，網頁上這題不計分。"""
    qs, answers, seq, cur, in_ans = [], {}, [], None, False
    clean = [re.sub(r"^[o•·]\s+", "", ln.strip()) for ln in lines]
    clean = [s for s in clean if s and s.lower().rstrip(":") != "quiz"]
    numbered = any(re.match(r"^(?:Q\s?)?\d+\s?[.):：]", s, re.I) for s in clean if not s.lower().startswith("answer"))
    for s in clean:
        if s.lower().startswith("answer"):
            in_ans = True
            s = re.sub(r"^answers?\s*:?\s*", "", s, flags=re.I)
            if not s:
                continue
        if in_ans:
            pairs = re.findall(r"(?:^|\s)(?:Q\s?)?(\d+)\s*[.):：]?\s*([a-dA-D])\b", s)
            if pairs and re.match(r"^(?:Q\s?)?\d", s):
                for n, x in pairs:
                    answers[int(n)] = "abcd".index(x.lower())
            elif re.fullmatch(r"[a-dA-D]", s):
                seq.append("abcd".index(s.lower()))
            continue
        m = re.match(r"^(?:Q\s?)?(\d+)\s?[.):：]\s*(.+)$", s, re.I)
        if m:
            cur = {"q": m.group(2), "opts": []}
            qs.append(cur)
            continue
        m = re.match(r"^([a-dA-D])\s?[.)：:]\s*(.+)$", s)  # 選項「a.」「a)」，2021–2023 年是「A:」
        if m and cur is not None:
            cur["opts"].append(m.group(2))
            continue
        # 漏了標點的選項「B You don't…」：只在前面已經有選項、而且字母剛好是下一個時才認
        m = re.match(r"^([a-dA-D])\s+(.+)$", s)
        if m and cur is not None and cur["opts"] and "abcd".index(m.group(1).lower()) == len(cur["opts"]):
            cur["opts"].append(m.group(2))
            continue
        if not numbered:
            if s.endswith("?") and (cur is None or cur["opts"]):
                cur = {"q": s, "opts": []}
                qs.append(cur)
            elif cur is not None:
                cur["opts"].append(s)
            continue
        if cur is not None and not cur["opts"]:
            cur["q"] += " " + s
    if seq and not answers:
        answers = {i: a for i, a in enumerate(seq, 1)}
    for i, q in enumerate(qs, 1):
        q["a"] = answers.get(i, -1)
    return qs


def flat_vocab(s):
    """擠成一行的單字段：「1. night It's a nice night. ... 2. street ...」。
    單字和例句之間沒有分隔，取題號後面「在例句裡又出現」的最長那幾個字當單字（有冒號就取冒號前）。"""
    head, *rest = re.split(r"(?:(?<=\s)|^)(\d{1,2})\s?\.\s", s)
    out = [ln for ln in [head] if ln]
    for num, body in zip(rest[::2], rest[1::2]):
        body = re.split(r"(?i)\b(?:let'?s say it again|please review the vocabulary|what words did you learn|let'?s read the words|請跟我)", body)[0].strip()
        m = re.match(r"^([^.:!?]{1,30}):\s*", body)
        if m:
            word, ex = m.group(1).strip(), body[m.end():]
        else:
            toks = body.split()
            word, ex = (toks[0] if toks else ""), " ".join(toks[1:])
            for k in range(min(4, len(toks) - 1), 0, -1):
                w = " ".join(toks[:k]).strip(".,!?")
                if re.search(r"(?i)\b" + re.escape(w), " ".join(toks[k:])):
                    word, ex = w, " ".join(toks[k:])
                    break
        out.append(f"{num}. {word}")
        out += split_sentences(ex)
    return out


def unflatten(text):
    """少數集數整份擠成一行（沒有換行）：把行內的分段線拆開，測驗的題號、選項、答案各自換行。"""
    out = []
    for ln in text.replace("\r", "").split("\n"):
        # 題目裡的填空底線（the________?）不是分段線：行內的分段線都很長
        if re.search(r"[-_]{15,}", ln) and re.sub(r"[-_\s]", "", ln):
            parts = [x for x in re.split(r"(?:\s*[-_]{12,})+\s*", ln)]
            ln = "\n--------\n".join(parts)
        out.append(ln)
    lines = []
    for ln in "\n".join(out).split("\n"):
        s = ln.strip()
        if re.match(r"^vocab\w*\s*:?\s*\S", s, re.I) and len(s) > 80 and re.search(r"\s1\s?\.\s", s):
            lines += flat_vocab(s)
        elif re.match(r"^(quiz|answers?)\b\s*:?\s*\S", s, re.I) and len(s) > 40:
            s = re.sub(r"\s+(answers?\b\s*:?)", r"\n\1\n", s, flags=re.I)
            s = re.sub(r"^(quiz)\s*:?\s*", r"\1\n", s, flags=re.I)
            s = re.sub(r"(?:(?<=\s)|(?<=^))(\d{1,2})\s?\.\s", r"\n\1. ", s, flags=re.M)
            s = re.sub(r"(?<=\s)([a-dA-D])\s?\.\s", r"\n\1. ", s)
            lines += s.split("\n")
        else:
            lines.append(ln)
    return lines


def parse_transcript(text):
    lines = unflatten(text)
    # 依 ---- 分段
    sections, cur = [], []
    for ln in lines:
        # 分段線大多是 ----，有些集數用 ____（2026 年常見）：兩種都算
        if re.match(r"^\s*[-_]{8,}\s*$", ln):
            sections.append(cur)
            cur = []
        elif re.match(r"^\s*(vocabulary|quiz|answers?)\s*:?\s*$", ln, re.I) and any(l.strip() for l in cur):
            # 少數集數沒有分段線，「Vocabulary」「Quiz」「Answers」直接換行開始
            sections.append(cur)
            cur = [ln]
        else:
            cur.append(ln)
    sections.append(cur)
    sections = [sec for sec in sections if any(l.strip() for l in sec)] or [[]]
    head_of = lambda sec: next((l.strip().lower() for l in sec if l.strip()), "")
    # 故事可能被分段線切成好幾段：第一個「單字／測驗／答案」之前的都算故事
    k = next((i for i, sec in enumerate(sections) if re.match(r"^(vocab|quiz|answer)", head_of(sec))), len(sections))
    story_lines = [l for sec in sections[:k] for l in sec + [""]]
    sections = [[]] + sections[k:]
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
    vocab, quiz_lines = {"intro": "", "items": []}, []
    for sec in sections[1:]:
        head = head_of(sec)
        if head.startswith("vocab"):
            vocab = parse_vocab(sec)
        elif head.startswith("quiz") or head.startswith("answer"):
            quiz_lines += sec  # 答案有時候自己一段，接在題目後面一起解析
    quiz = parse_quiz(quiz_lines) if quiz_lines else []
    return {"title": title, "story": parse_story(body), "vocab": vocab, "quiz": quiz}


# ---------- News Bites（國中）----------
# 格式（2021 至今大致一樣）：用一排 ____ 分段。
#   開場（主持人打招呼）→ 每則新聞一段（第一行中文標題、第二行英文標題，2026 年起有時只有英文）
#   → 重點回顧（「So, in today's News Bites」或「RECAP」開頭，後面幾段「And,」）
#   → 各年份不同的單元：主播每周一問 Have Your Say、趣味小點 Tasty Tidbit、NEWS FLASH 今日單字
#   → 結尾。全部照播出順序放進 story，逐句對時間；NEWS FLASH 另外做成單字卡。
SPECIAL = {"recap": "重點回顧", "news flash": "今日單字", "have your say": "主播每周一問",
           "tasty tidbit": "趣味小點"}


def is_title(s):
    """英文標題：不是句子（結尾沒有 . ! ? , : ），不太長；「Food from Air and...」這種刪節號結尾的也算（但「And...」不算）。"""
    if not s or CJK.search(s) or len(s.split()) > 16:
        return False
    if re.search(r"(\.\.\.|…)$", s):
        return len(s.split()) >= 3
    return not re.search(r"[.!?,:;\"”’)]$", s)


def en_headline(s, strict=True):
    """中文標題下一行的英文標題：沒有中文、不太長、不是一般句子（結尾不是句點逗號冒號）。
    strict：中文那行混了英文（「Cool English英閱王開跑」）時，再要求大多數字大寫開頭。"""
    if not s or CJK.search(s) or len(s.split()) > 18 or re.search(r"[.,:;]$", s) and not re.search(r"(\.\.\.|…)$", s):
        return False
    if not strict:
        return True
    w = [x for x in re.findall(r"[A-Za-z][A-Za-z'’-]*", s) if len(x) >= 4]
    return bool(w) and sum(x[0].isupper() for x in w) / len(w) >= 0.6


def title_case(s):
    """只有英文標題時（沒有中文那行）多一道檢查：全大寫（RECAP），或長一點的字大多大寫開頭。
    換行換斷的句子（「Scientists say since the 1700s, Asian elephants have lost more than 64」）就不會被當標題。"""
    if s.isupper():
        return True
    if "," in s:
        return False
    w = [x for x in re.findall(r"[A-Za-z][A-Za-z'’-]*", s) if len(x) >= 4]
    return bool(w) and sum(x[0].isupper() for x in w) / len(w) >= 0.6


def join_glosses(lines):
    """字稿是固定寬度換行：括號跨兩行就接起來；只剩「(撤離).」這種註解的一行，接回上一行。"""
    out = []
    for ln in lines:
        s = ln.strip()
        if out and out[-1].strip() and len(re.findall(r"[(（]", out[-1])) > len(re.findall(r"[)）]", out[-1])):
            out[-1] = out[-1].rstrip() + ("" if CJK.search(s[:1]) else " ") + s
            continue
        if s and out and out[-1].strip() and not re.sub(PAREN + r"|[\s.,!?;:…\"”’]", "", s):
            out[-1] = out[-1].rstrip() + " " + s
            continue
        m = re.match(r"^(.*[A-Za-z].*?[.!?\"”’])\s*([㐀-鿿「『].*)$", s)
        if m and zh_line(m.group(2)) and not re.search(r"[A-Za-z]{3,}", m.group(2)):
            out += [m.group(1), "", m.group(2), ""]
            continue
        out.append(ln)
    return out


def parse_bites(text):
    lines = text.replace("\r", "").split("\n")
    secs, cur = [], []
    for ln in lines:
        if re.match(r"^\s*[_\-=]{4,}\s*$", ln):  # 分段線大多很長，少數集數只有「____」
            secs.append(cur)
            cur = []
        else:
            cur.append(ln)
    secs.append(cur)
    chunks, vocab = [], {"intro": "", "items": [], "label": "NEWS FLASH 今日單字"}
    for sec in secs:
        body = join_glosses(sec)
        while body and not body[0].strip():
            body.pop(0)
        if not body:
            continue
        first = body[0].strip()
        nxt = next((l.strip() for l in body[1:] if l.strip()), "")
        h = None
        if CJK.search(first) and len(first) <= 45 and en_headline(nxt, strict=not zh_line(first)):
            h = {"en": nxt, "zh": first}
            body = body[body.index(next(l for l in body[1:] if l.strip())) + 1:]
        elif re.match(r"^so,? in today'?’?s news bites", first, re.I):
            h = {"en": "Recap", "zh": SPECIAL["recap"]}
        elif is_title(first) and nxt and title_case(first):
            key = first.lower()
            h = {"en": first.title() if first.isupper() else first, "zh": SPECIAL.get(key, "")}
            body = body[1:]
        if h and h["en"].lower() not in SPECIAL:
            h["news"] = 1
        if h and h.get("news") and any(c.get("h", {}).get("en") == h["en"] for c in chunks):
            break  # 少數集數 ICRT 把整份字稿貼了兩三次：同一則新聞標題再出現就是重複的開始，後面不要
        if h and h["en"].lower() == "news flash":
            # 今日單字：引號裡的第一個字／片語，後面括號裡的中文是意思；整段的句子都放進卡片
            raw = " ".join(l.strip() for l in body if l.strip())
            m = re.search(r"(?<![A-Za-z])[\"“‘']([^\"”’']{1,40})[\"”’'](?![A-Za-z])\s*(?:[(（]([^)）]*)[)）])?", raw)
            word = m.group(1).strip(" !.,") if m else ""
            if not word:
                m2 = re.search(r"(?:word|phrase)(?: of the day)? (?:is|was)[:\s]+([A-Za-z][A-Za-z'’ -]{0,30}?)\s*(?:[!.(（]|$)", raw, re.I)
                word = m2.group(1).strip() if m2 else ""
            zh = (m.group(2) or "").strip() if m and m.group(2) and CJK.search(m.group(2)) else ""
            if not zh and word:
                m3 = re.search(re.escape(word) + r"[\"”’']?(?:\s*[(（]|,? or [\"“‘'])([^)）\"”’']*[㐀-鿿][^)）\"”’']*)", raw, re.I)
                zh = m3.group(1).strip() if m3 else ""
            sents = split_sentences(raw)
            vocab["items"].append({"word": word, "zh": zh, "ex": [{"en": s, "zh": ""} for s in sents]})
            break  # 後面只剩結尾的招呼，不放
        story = parse_story(body)
        if not story:
            continue
        if h:
            story[0]["h"] = h
        chunks += story
    heads = [c["h"] for c in chunks if c.get("h", {}).get("news")]
    return {"title": "", "story": chunks, "vocab": vocab, "quiz": [],
            "zhSum": "／".join(h["zh"] for h in heads if h["zh"]), "k": len(heads)}


def fetch_transcript(show, date):
    """某一天 Lunchbox 頁面上這個節目的字稿（解析好的 title／story／vocab／quiz…）；沒有就回 None。"""
    tr = show.get("transcript") or {}
    if tr.get("type") != "icrt-lunchbox":
        return None
    page = get(show["link"].format(d=date))
    block = lunchbox_block(page, tr["section"])
    if not block:
        return None
    return parse_bites(block) if tr.get("format") == "bites" else parse_transcript(block)


def fetch_episode(show, ep):
    t = fetch_transcript(show, ep["date"])
    if not t:
        return None
    return {**ep, **t, "show": show["id"], "rssTitle": ep["title"], "title": t["title"] or ep["title"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", help="只處理這個節目（預設全部）")
    ap.add_argument("--max-new", type=int, default=60, help="每個節目這次最多抓幾集新的文字稿")
    ap.add_argument("--rss-file", help="用本機的 RSS 檔（測試用，只用在第一個節目）")
    ap.add_argument("--index-only", action="store_true", help="只重寫 index.json")
    args = ap.parse_args()
    for i, show in enumerate(pick_shows(args.show)):
        run_show(show, args, args.rss_file if i == 0 else None)
    write_shows()


def write_shows():
    """網頁用的節目清單：不帶抓資料用的設定。"""
    pub = []
    for s in SHOWS:
        idx = show_dir(s) / "index.json"
        n = len(json.loads(idx.read_text("utf-8"))["episodes"]) if idx.exists() else 0
        pub.append({k: s[k] for k in ("id", "name", "by", "tag", "desc", "home", "link", "copyright") if k in s} | {"count": n})
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    (SITE_DATA / "shows.json").write_text(json.dumps(pub, ensure_ascii=False, indent=1), "utf-8")


def run_show(show, args, rss_file):
    data = show_dir(show)
    ep_dir = data / "ep"
    ep_dir.mkdir(parents=True, exist_ok=True)
    xml_text = Path(rss_file).read_text("utf-8") if rss_file else get(show["rss"])
    eps = parse_rss(xml_text)
    print(f"[{show['id']}] RSS：{len(eps)} 集，最新 {eps[0]['date']} {eps[0]['title']}")
    if args.index_only or not show.get("transcript"):
        write_index(data, eps)
        return

    have = {p.stem for p in ep_dir.glob("*.json")}
    miss_file = data / "missing.json"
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
            full = fetch_episode(show, ep)
        except Exception as e:  # 單集失敗不擋整批
            print(f"  ✗ {ep['date']} {e}", file=sys.stderr)
            continue
        if not full or not full["story"]:
            missing[ep["date"]] = 1
            print(f"  – {ep['date']} 沒有文字稿")
            continue
        missing.pop(ep["date"], None)
        (ep_dir / f"{ep['date']}.json").write_text(
            json.dumps(full, ensure_ascii=False, indent=1), "utf-8")
        n = sum(len(p) for c in full["story"] for p in c["paras"])
        print(f"  ✓ {ep['date']} {full['title']}（{n} 句、{len(full['vocab']['items'])} 單字、{len(full['quiz'])} 題）")
        time.sleep(0.6)
    miss_file.write_text(json.dumps(missing, sort_keys=True), "utf-8")
    write_index(data, eps)


STOP = set("the a an and or but to of in on at for is are was were be been it its this that these those "
           "they them their he she his her him we you i my your our with from as by so do did does not no "
           "can could will would have has had there here what when where who how why very".split())


def search_doc(e):
    """模糊搜尋用：文字稿裡的中文（段落翻譯、單字、例句）＋英文字（去重、去掉常見小字）。"""
    zh = [c["zh"] for c in e["story"] if c.get("zh")]
    zh += [c["h"]["zh"] for c in e["story"] if c.get("h", {}).get("zh")]
    zh += re.findall(r"[(（]([^()（）]*[㐀-鿿][^()（）]*)[)）]", " ".join(s for c in e["story"] for p in c["paras"] for s in p))
    zh += [e["vocab"].get("intro", "")]
    for v in e["vocab"]["items"]:
        zh.append(v["zh"])
        zh += [x["zh"] for x in v["ex"] if x.get("zh")]
    words, seen = [], set()
    texts = [s for c in e["story"] for p in c["paras"] for s in p]
    texts += [c["h"]["en"] for c in e["story"] if c.get("h")]
    texts += [v["word"] for v in e["vocab"]["items"]]
    for w in re.findall(r"[A-Za-z][A-Za-z'-]+", " ".join(texts)):
        w = w.lower().strip("'-")
        if len(w) < 3 or w in STOP or w in seen:
            continue
        seen.add(w)
        words.append(w)
    return "｜".join(z for z in zh if z), " ".join(words)


def short_zh(zh, intro):
    """清單只顯示兩行中文簡介。舊集數的 RSS 說明是整段翻譯加單字（幾百字），
    有文字稿的集數改用單字段開頭那句一句話簡介；全文翻譯本來就在每集的字稿裡。"""
    zh = (zh or "").strip()
    if zh and len(zh) <= 90 and CJK.match(zh):
        return zh
    if intro:
        return intro
    return re.split(r"(?<=[。！？!?])", zh)[0][:90]


def write_index(data, eps):
    """首頁和列表用的輕量清單（index.json），和模糊搜尋用的全文（search.json）。"""
    stats, search = {}, {}
    for f in (data / "ep").glob("*.json"):
        e = json.loads(f.read_text("utf-8"))
        search[f.stem] = search_doc(e)
        stats[f.stem] = (sum(len(p) for c in e["story"] for p in c["paras"]),
                         len(e["vocab"]["items"]), len(e["quiz"]),
                         1 if e.get("aligned") else 0, e.get("title") or "", e.get("zhSum", ""), e.get("k", 0),
                         e["vocab"].get("intro", ""))
    index = []
    for e in eps:
        row = {"d": e["date"], "t": e["title"], "a": e["audio"], "s": e["dur"], "zh": e["zh"]}
        if e["date"] in stats:
            n, v, q, al, title, zs, k, intro = stats[e["date"]]
            row.update({"n": n, "v": v, "q": q, "al": al})
            row["zh"] = short_zh(row["zh"], intro)
            if zs:  # News Bites：RSS 的中文是一大段混著英文，改用每則新聞的中文標題
                row["zh"] = zs
            if k:
                row["k"] = k
        index.append(row)
    # RSS 偶爾拿到快取的舊版（少了最新一集）：上一版清單有、這次 RSS 沒有的集數照留，集數不會從網站上消失
    old = data / "index.json"
    if old.exists():
        seen = {r["d"] for r in index}
        kept = [r for r in json.loads(old.read_text("utf-8"))["episodes"] if r["d"] not in seen]
        if kept:
            print(f"  RSS 少了 {len(kept)} 集（{', '.join(r['d'] for r in kept[:5])}），沿用上一版清單")
            index = sorted(index + kept, key=lambda r: r["d"], reverse=True)
    (data / "index.json").write_text(json.dumps(
        {"updated": (datetime.utcnow() + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M"),
         "episodes": index}, ensure_ascii=False, separators=(",", ":")), "utf-8")
    (data / "search.json").write_text(json.dumps(
        dict(sorted(search.items(), reverse=True)), ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(f"  index.json：{len(index)} 集，其中 {len(stats)} 集有文字稿、"
          f"{sum(1 for s in stats.values() if s[3])} 集有時間軸")


if __name__ == "__main__":
    main()
