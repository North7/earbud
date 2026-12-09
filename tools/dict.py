"""英漢小字典：按住字稿裡的字查意思用。

來源是 ECDICT（https://github.com/skywind3000/ECDICT ，MIT 授權）的 ecdict.csv，
用 OpenCC 轉成台灣用字，整理成 site/data/dict/<字首>.json，網頁查哪個字母才下載哪一份。

收哪些字：
  - 常用字：COCA／BNC 前 30000 名，或標了國中、高中、四六級、托福、雅思的字
  - 兩個節目所有字稿、單字卡、例句、測驗裡出現過的字
  - 上面這些字的變化形（過去式、複數…），變化形指回原形

每個字：{"z": ["n. 輪椅", ...], "l": "原形", "k": "過去式", "c": "專有名詞的大小寫"}；只有變化形、自己沒意思的，"z" 省略。
只要重跑：python tools/dict.py /path/to/ecdict.csv（每日流程不用跑，新集數的生字很少查不到）。
"""
import csv, json, re, sys, glob, os
from collections import defaultdict
import opencc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "site", "data", "dict")
TOP = 30000
TAGS = {"zk", "gk", "cet4", "cet6", "ky", "toefl", "ielts"}
KIND = {"p": "過去式", "d": "過去分詞", "i": "現在分詞", "3": "第三人稱單數", "s": "複數", "r": "比較級", "t": "最高級"}
POS = {"a.": "adj.", "vt.": "v.", "vi.": "v.", "pl.": "n.", "art.": "art.", "aux.": "aux."}
cc = opencc.OpenCC("s2twp")
TOK = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*")


def words_in(s):
    for w in TOK.findall(s or ""):
        w = w.replace("’", "'").lower()
        if w.endswith("'s"):
            w = w[:-2]
        if w:
            yield w


def corpus():
    seen = set()
    for f in glob.glob(os.path.join(ROOT, "site", "data", "*", "ep", "*.json")):
        ep = json.load(open(f, encoding="utf-8"))
        texts = [ep.get("title", ""), ep.get("en", "")]
        for c in ep.get("story") or []:
            for p in c.get("paras") or []:
                texts += p
            if c.get("h"):
                texts.append(c["h"].get("en", ""))
        for v in (ep.get("vocab") or {}).get("items") or []:
            texts.append(v.get("word", ""))
            texts += [x.get("en", "") for x in v.get("ex") or []]
        for q in ep.get("quiz") or []:
            texts.append(q.get("q", ""))
            texts += q.get("opts") or []
        for t in texts:
            seen.update(words_in(t))
    return seen


def fix(pos_senses):
    return cc.convert(pos_senses).replace("臺", "台")


def clean(tr):
    """ECDICT 的中文解釋 → 最多 3 行，每行最多 4 個意思；去掉專業領域和網路釋義、變化形說明。"""
    lines, net = [], []
    for ln in tr.replace("\\r", "").replace("\r", "").replace("\\n", "\n").split("\n"):
        ln = ln.strip()
        if not ln:
            continue
        if ln.startswith("[网络]"):
            net.append(ln[4:].strip())
            continue
        if re.match(r"^\[[^\]]{1,4}\]", ln):  # [计] [医] [法] …
            continue
        ln = re.sub(r"[（(]\s*[A-Za-z' -]+的[^）)]*[）)]", "", ln)  # （come的三单形式）
        if re.fullmatch(r"[A-Za-z' -]+的(过去|现在|复数|三单|比较|最高)[^；;,，]*", ln):
            continue  # go的过去式
        m = re.match(r"^([a-z]+\.)\s*", ln)
        pos = ""
        if m:
            pos = POS.get(m.group(1), m.group(1))
            ln = ln[m.end():]
        if re.match(r"^\[[^\]]{1,4}\]", ln):  # art. [计] …
            continue
        ln = re.sub(r"\[[^\]]*\]", "", ln)
        senses = [s.strip() for s in re.split(r"[；;,，]", ln) if s.strip()]
        senses = [s for s in senses if not re.search(r"的(过去|现在|复数|三单)", s)]
        if not senses:
            continue
        lines.append((pos, senses))
    if not lines and net:
        lines.append(("", [s.strip() for s in re.split(r"[；;,，]", net[0]) if s.strip()]))
    # 同詞性合併（vt./vi. 都變 v.）
    merged, order = defaultdict(list), []
    for pos, ss in lines:
        if pos not in merged:
            order.append(pos)
        for s in ss:
            if s not in merged[pos]:
                merged[pos].append(s)
    out = []
    for pos in order[:3]:
        out.append(fix(((pos + " ") if pos else "") + "、".join(merged[pos][:4])))
    return out


def main(path):
    rows = {}
    for r in csv.DictReader(open(path, encoding="utf-8")):
        w = r["word"]
        if not TOK.fullmatch(w.replace("’", "'")):
            continue
        k = w.lower()
        rank = min([int(x) for x in (r["bnc"], r["frq"]) if x and int(x) > 0] or [10**9])
        r["rank"] = rank
        old = rows.get(k)
        # 同一個字有大小寫不同的好幾筆：留常用的（rank 小），一樣的話留小寫
        if old is None or (rank, w != k) < (old["rank"], old["word"] != k):
            rows[k] = r

    def lemma_of(r):
        ex = dict(x.split(":", 1) for x in r["exchange"].split("/") if ":" in x)
        l = ex.get("0", "").lower()
        if l and l != r["word"].lower() and l in rows:
            kind = "／".join(KIND[c] for c in ex.get("1", "") if c in KIND)
            return l, kind
        return None, None

    want = set()
    for k, r in rows.items():
        if r["rank"] <= TOP or (set(r["tag"].split()) & TAGS):
            want.add(k)
    cw = corpus()
    want |= {w for w in cw if w in rows}
    # 變化形：原形在名單裡，它的變化形也收（查 went 要找得到 go）
    for k in list(want):
        ex = dict(x.split(":", 1) for x in rows[k]["exchange"].split("/") if ":" in x)
        for c, f in ex.items():
            if c in KIND:
                for f2 in f.split(","):
                    if f2.lower() in rows:
                        want.add(f2.lower())
    # 變化形指到的原形也要在
    for k in list(want):
        l, _ = lemma_of(rows[k])
        if l:
            want.add(l)

    ent = {}
    for k in want:
        r = rows[k]
        z = clean(r["translation"])
        e = {}
        l, kind = lemma_of(r)
        if l:
            e["l"] = l
            if kind:
                e["k"] = kind
            # 自己不是常用字（只是變化形）的，就不留自己的解釋，網頁直接顯示原形的
            if r["rank"] > TOP and not (set(r["tag"].split()) & TAGS):
                z = []
        if z:
            e["z"] = z
            if r["word"] != k:
                e["c"] = r["word"]  # 專有名詞的大小寫：Keelung、Taipei
        if e:
            ent[k] = e

    shards = defaultdict(dict)
    for k, e in ent.items():
        shards[k[0]][k] = e
    # 變化形和原形不同字首（went → go）：原形也抄一份到變化形那份，查一次就夠
    for k, e in ent.items():
        l = e.get("l")
        if l and l[0] != k[0] and l in ent:
            shards[k[0]][l] = ent[l]
    os.makedirs(OUT, exist_ok=True)
    for f in glob.glob(os.path.join(OUT, "*.json")):
        os.remove(f)
    total = 0
    for c, d in sorted(shards.items()):
        s = json.dumps(d, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        open(os.path.join(OUT, f"{c}.json"), "w", encoding="utf-8").write(s)
        total += len(s.encode())
    miss = sorted(w for w in cw if w not in ent)
    print(f"{len(ent)} 個字，{total / 1e6:.1f} MB；字稿裡 {len(cw)} 個字，查不到 {len(miss)} 個")
    print("查不到的例子：", " ".join(miss[:60]))


if __name__ == "__main__":
    main(sys.argv[1])
