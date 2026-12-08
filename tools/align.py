#!/usr/bin/env python3
"""幫每一集的字稿對上音檔時間：點一句就從那句開始播、單句重複都靠它。

做法：faster-whisper 聽音檔拿到每個英文字的秒數，再和字稿的字逐一對齊
（difflib），每一句取第一個對上的字當開始時間。中文旁白辨識不出來沒關係，
它只會落在英文句子之間的空檔。

寫回 site/data/<節目>/ep/*.json：
  story 每句 → chunks[i].t = [[開始秒, ...每段每句], ...]（和 paras 同形）
  vocab.items[i].t、quiz[i].t、quizT（測驗段開始）、answersT
用法：python3 tools/align.py [--show nfk] [--limit 15] [--model small.en] [--force] [日期 ...]
"""
import argparse, difflib, json, re, sys, tempfile, urllib.request
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE_DATA = ROOT / "site" / "data"
SHOWS = json.loads((ROOT / "tools" / "shows.json").read_text("utf-8"))
CACHE = Path(tempfile.gettempdir()) / "kidsnews-audio"
NUM = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five",
       "6": "six", "7": "seven", "8": "eight", "9": "nine", "10": "ten"}


def norm_words(text):
    out = []
    for w in re.findall(r"[A-Za-z0-9']+", text):
        w = w.lower().strip("'")
        w = NUM.get(w, w)
        if w:
            out.append(w)
    return out


def download(url, key):
    CACHE.mkdir(exist_ok=True)
    p = CACHE / f"{key}.mp3"
    if not p.exists() or p.stat().st_size < 10000:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=120) as r:
            p.write_bytes(r.read())
    return p


def transcribe(model, path):
    segs, _ = model.transcribe(str(path), language="en", word_timestamps=True,
                               beam_size=1, condition_on_previous_text=False,
                               vad_filter=True)
    words = []
    for s in segs:
        for w in s.words or []:
            for n in norm_words(w.word):
                words.append((n, w.start, w.end))
    return words


def align(ep, words):
    # 目標序列：(字, 屬於哪一個單位)；單位 = 一句故事 / 一個單字段 / 一題
    units, toks = [], []

    def add(key, text):
        units.append(key)
        for w in norm_words(text):
            toks.append((w, len(units) - 1))

    for ci, c in enumerate(ep["story"]):
        for pi, p in enumerate(c["paras"]):
            for si, s in enumerate(p):
                add(("s", ci, pi, si), s)
    for vi, v in enumerate(ep["vocab"]["items"]):
        add(("v", vi), v["word"] + " " + " ".join(e["en"] for e in v["ex"]))
    for qi, q in enumerate(ep["quiz"]):
        add(("q", qi), q["q"] + " " + " ".join(q["opts"]))

    a = [t[0] for t in toks]
    b = [w[0] for w in words]
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    hit = {}  # 目標字 index → (開始秒, 結束秒)
    for blk in sm.get_matching_blocks():
        if blk.size < 2:  # 單獨一個字（the、she）容易對錯位置，不採用
            continue
        for k in range(blk.size):
            hit[blk.a + k] = words[blk.b + k][1:]

    # 每個單位：第一個對上的字往回推掉前面沒對上的字（每字約 0.3 秒）當開始；
    # 最後一個對上的字往後推當結束
    span = {}
    for u in range(len(units)):
        idx = [i for i, (_, uu) in enumerate(toks) if uu == u]
        got = [i for i in idx if i in hit]
        if not got:
            span[u] = (None, None)
            continue
        st = max(0.0, hit[got[0]][0] - 0.3 * (got[0] - idx[0]) - 0.12)
        en = hit[got[-1]][1] + 0.3 * (idx[-1] - got[-1]) + 0.25
        span[u] = (st, en)
    starts = [span[u][0] for u in range(len(units))]
    for u in range(len(starts)):  # 沒對上的用前後內插
        if starts[u] is None:
            prev = next((starts[k] for k in range(u - 1, -1, -1) if starts[k] is not None), 0.0)
            nxt = next((starts[k] for k in range(u + 1, len(starts)) if starts[k] is not None), None)
            starts[u] = prev if nxt is None else (prev + nxt) / 2
    for u in range(1, len(starts)):
        if starts[u] < starts[u - 1]:
            starts[u] = starts[u - 1]
    ends = []
    for u in range(len(units)):
        e = span[u][1]
        nxt = starts[u + 1] if u + 1 < len(units) else None
        if e is None:
            e = nxt if nxt is not None else starts[u] + 4
        if nxt is not None and e > nxt:
            e = nxt
        ends.append(max(e, starts[u] + 0.5))
    matched = len(hit) / max(1, len(a))

    for u, key in enumerate(units):
        t, e = round(starts[u], 2), round(ends[u], 2)
        if key[0] == "s":
            _, ci, pi, si = key
            c = ep["story"][ci]
            c["t"] = c.get("t") if c.get("t") and len(c["t"]) == len(c["paras"]) else [[0] * len(p) for p in c["paras"]]
            c["e"] = c.get("e") if c.get("e") and len(c["e"]) == len(c["paras"]) else [[0] * len(p) for p in c["paras"]]
            c["t"][pi][si], c["e"][pi][si] = t, e
        elif key[0] == "v":
            ep["vocab"]["items"][key[1]]["t"] = t
        else:
            ep["quiz"][key[1]]["t"] = t
    ep["aligned"] = round(matched, 3)
    return matched


# 字稿本身會變的欄位：換字稿時整組換掉（時間軸 t／e 跟著舊的句子，一起丟掉）
TRANSCRIPT_KEYS = ("title", "story", "vocab", "quiz", "zhSum", "k")


def try_neighbours(show_id, ep, words, m):
    """對上的字太少，多半是 ICRT 把別天的字稿貼到這天（差一兩天、兩天互換）。
    到前後一週的頁面找真正對得上這集音檔的那份；明顯比較好才換。回傳新的比例，沒換就回 None。"""
    sys.path.insert(0, str(ROOT / "tools"))
    import fetch
    show = next(s for s in SHOWS if s["id"] == show_id)
    d0 = datetime.fromisoformat(ep["date"])
    best = None
    for k in (1, -1, 2, -2, 3, -3, 4, -4, 5, -5, 6, -6, 7, -7):
        d = (d0 + timedelta(days=k)).strftime("%Y-%m-%d")
        try:
            t = fetch.fetch_transcript(show, d)
        except Exception:
            continue
        if not t or not t["story"]:
            continue
        cand = json.loads(json.dumps({**ep, **t}))
        cm = align(cand, words)
        if not best or cm > best[0]:
            best = (cm, d, t)
        if cm >= 0.9:
            break
    if not best or best[0] < 0.75 or best[0] < m + 0.25:
        return None
    cm, d, t = best
    for key in TRANSCRIPT_KEYS:
        ep.pop(key, None)
    ep.update(t)
    ep["title"] = t.get("title") or ep.get("rssTitle") or ""
    ep["srcDate"] = d  # 記下字稿實際是從哪天的頁面來的
    return align(ep, words)


def save(f, ep):
    # 先寫暫存檔再換名字：同時有別的程式在讀（重寫清單、提交）也不會讀到寫一半的檔案
    tmp = f.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(ep, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="small.en")
    ap.add_argument("--fallback", help="對上的字不到 90% 時，改用這個比較準的模型再對一次（例如 small.en）")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="這次最多對幾集（0＝不限，所有節目合計）")
    ap.add_argument("--show", help="只處理這個節目（預設全部）")
    ap.add_argument("--shard", help="i/N：只做還沒對的集數裡第 i 份（GitHub 上同時開 N 台一起回補用）")
    ap.add_argument("dates", nargs="*")
    args = ap.parse_args()
    from faster_whisper import WhisperModel
    # 同時開好幾個程序時用 ALIGN_THREADS 分核心，不然每個都想用滿全部核心，互相搶反而慢很多
    import os
    model = WhisperModel(args.model, device="cpu", compute_type="int8",
                         cpu_threads=int(os.environ.get("ALIGN_THREADS", "0")))
    fb_model = [None]
    files = []
    for sh in SHOWS:
        if not args.show or sh["id"] == args.show:
            files += (SITE_DATA / sh["id"] / "ep").glob("*.json")
    # 順序：最近 7 天的新集數（所有節目）一定先做；舊集數回補照 shows.json 的節目順序（國小先），各自從新到舊
    recent = (datetime.utcnow() + timedelta(hours=8) - timedelta(days=7)).strftime("%Y-%m-%d")
    rank = {sh["id"]: i for i, sh in enumerate(SHOWS)}
    files = sorted(files, key=lambda f: f.stem, reverse=True)
    files = sorted(files, key=lambda f: (f.stem < recent, rank.get(f.parent.parent.name, 99)))
    if args.dates:
        files = [f for f in files if f.stem in args.dates]
    if args.shard:
        i, n = map(int, args.shard.split("/"))
        todo = []
        for f in files:
            ep = json.loads(f.read_text("utf-8"))
            if not ep.get("aligned") and ep.get("align_fail", 0) < 3:
                todo.append(f)
        files = todo[i::n]
        print(f"第 {i}/{n} 份：{len(files)} 集", flush=True)
    done = 0
    for f in files:
        ep = json.loads(f.read_text("utf-8"))
        if ep.get("aligned") and not args.force:
            continue
        if ep.get("align_fail", 0) >= 3 and not args.force and not args.dates:
            continue
        if args.limit and done >= args.limit:
            break
        done += 1
        try:
            path = download(ep["audio"], f"{f.parent.parent.name}-{ep['date']}")
            words = transcribe(model, path)
            m = align(ep, words)
            if args.fallback and m < 0.9:
                if fb_model[0] is None:
                    fb_model[0] = WhisperModel(args.fallback, device="cpu", compute_type="int8",
                                               cpu_threads=int(os.environ.get("ALIGN_THREADS", "0")))
                words = transcribe(fb_model[0], path)
                m = align(ep, words)
            if m < 0.6 and not ep.get("srcDate"):
                m2 = try_neighbours(f.parent.parent.name, ep, words, m)
                if m2 is not None:
                    print(f"  ↺ {ep['date']} 這天頁面上的字稿不是這集（只對上 {m:.0%}），改用 {ep['srcDate']} 頁面上的那份", flush=True)
                    m = m2
            if m < 0.3 and len(words) > 200:  # 音檔確實聽得到很多字，才算字稿錯
                # 前後一週都找不到對得上的字稿：這天頁面上的是別集的字稿，與其放錯的，不如只放音檔。
                # 記進 missing.json，fetch.py 三天內還會再查（ICRT 之後補上就會抓到），之後不再查。
                show_dir = f.parent.parent
                miss_file = show_dir / "missing.json"
                missing = json.loads(miss_file.read_text("utf-8")) if miss_file.exists() else {}
                missing[ep["date"]] = 1
                miss_file.write_text(json.dumps(missing, sort_keys=True), "utf-8")
                f.unlink()
                print(f"  ✗ {show_dir.name} {ep['date']} 字稿不是這集、也找不到對的（只對上 {m:.0%}），先拿掉字稿、只放音檔", flush=True)
                continue
        except Exception as e:
            print(f"  ✗ {ep['date']} {e}", file=sys.stderr)
            ep["align_fail"] = ep.get("align_fail", 0) + 1
            save(f, ep)
            continue
        ep.pop("align_fail", None)
        save(f, ep)
        flag = "" if m > 0.6 else "  ⚠ 對上的字偏少"
        print(f"  ✓ {f.parent.parent.name} {ep['date']} 對上 {m:.0%} 的字（音檔 {len(words)} 字）{flag}", flush=True)


if __name__ == "__main__":
    main()
