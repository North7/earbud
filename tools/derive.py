#!/usr/bin/env python3
"""從現有的字稿和向量算出四樣東西，給網頁用：

1. 難度：每集的語速（每分鐘幾個字）、生字比例、句子長短，在同一個節目裡分成「簡單／中等／較難」三級。
   寫進 index.json 每一集的 lv（1–3）和 wpm。
2. 相關新聞：每集意思最近的 3 集（同一個節目），寫成 rel.json，打開一集時才載入。
3. 主題合集：每集歸到 1–3 個主題（動物、太空、運動…），寫進 index.json 的 tp，
   主題清單在 data/topics.json。舊集數照 tools/topic_labels.json，新集數照最像的已標集數。
4. 發音字典：字稿裡每個字的音標（CMU 發音字典，查不到的用 g2p 模型猜），
   跟讀評分用，每集一個 data/<節目>/ph/<日期>.json，打開跟讀才載入。

用法：python3 tools/derive.py（要在 fetch.py --index-only 和 embed.py 之後跑）
"""
import json, re, sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SITE_DATA = ROOT / "site" / "data"
SHOWS = json.loads((ROOT / "tools" / "shows.json").read_text("utf-8"))
DIM = 1024

# ---------- 主題 ----------
# 舊集數的主題先用模型一次標好（tools/topic_labels.json，可以手改）；之後每天的新集數，
# 照「意思最像的 9 集已標集數」投票（bge-m3 向量），留得票夠多的 1–2 個主題。順序就是網頁上的順序。
TOPICS = [("animal", "動物"), ("space", "太空"), ("science", "科學"), ("tech", "科技"), ("nature", "環境天氣"),
          ("health", "健康"), ("sport", "運動"), ("food", "食物"), ("school", "學校"), ("culture", "節日文化"),
          ("art", "藝術娛樂"), ("travel", "交通旅遊"), ("money", "錢與工作"), ("safety", "安全"), ("world", "國際"),
          ("people", "人物")]
TID = {t[0]: i for i, t in enumerate(TOPICS)}
LABELS_F = ROOT / "tools" / "topic_labels.json"


# ---------- 發音字典 ----------
_cmu = _g2p = _inflect = None


def cmu():
    global _cmu
    if _cmu is None:
        import cmudict
        _cmu = cmudict.dict()
    return _cmu


def g2p_guess(w):
    """CMU 查不到的字（人名、地名）：用 g2p_en 的模型猜。不用它的整句介面（要 NLTK 詞性標記）。"""
    global _g2p
    if _g2p is None:
        from g2p_en import G2p
        _g2p = G2p.__new__(G2p)
        G2p.__init__(_g2p)
    return _g2p.predict(w)


def num_words(s):
    global _inflect
    if _inflect is None:
        import inflect
        _inflect = inflect.engine()
    s = s.replace(",", "")
    m = re.fullmatch(r"(\d+)(st|nd|rd|th)", s)
    if m:
        return _inflect.number_to_words(_inflect.ordinal(int(m.group(1))))
    if re.fullmatch(r"(1[1-9]|20)\d\d", s) and not s.endswith("00"):  # 年份：twenty twenty-six
        return _inflect.number_to_words(s, group=2)
    return _inflect.number_to_words(s)


def key_of(tok):
    """和網頁（speak.js 的 keyOf）同一套規則：小寫、彎引號變直的、去掉頭尾標點。"""
    k = tok.lower().replace("’", "'").replace("‘", "'")
    k = re.sub(r"[^a-z0-9'.%$,\-]", "", k)
    return re.sub(r"^[.,'\-]+|[.,'\-$]+$", "", k)


def pron_word(w, depth=0):
    """一個字的發音（可能不只一種念法）：[[音素...], ...]，音素帶重音數字（AH0、EY1）。"""
    d = cmu()
    if w in d:
        return [list(p) for p in d[w][:3]]
    if not w or depth > 2:
        return None
    if w.endswith("'s") and len(w) > 2:
        base = pron_word(w[:-2], depth + 1)
        if base:
            out = []
            for p in base:
                last = re.sub(r"\d", "", p[-1])
                tail = ["IH0", "Z"] if last in ("S", "Z", "SH", "ZH", "CH", "JH") else ["S"] if last in ("P", "T", "K", "F", "TH") else ["Z"]
                out.append(p + tail)
            return out
    if w.endswith("'") or w.startswith("'"):
        return pron_word(w.strip("'"), depth + 1)
    if "-" in w:
        parts = [pron_word(x, depth + 1) for x in w.split("-") if x]
        if parts and all(parts):
            return [sum((p[0] for p in parts), [])]
    if re.fullmatch(r"([a-z]\.){2,}", w + ".") or re.fullmatch(r"([a-z]\.)+[a-z]?", w):  # u.s. → 一個一個字母念
        letters = [x for x in w if x.isalpha()]
        ps = [d.get(x, [[]])[0] for x in letters]
        return [sum(ps, [])]
    m = re.fullmatch(r"\$?([\d,]+(?:\.\d+)?)(%)?(st|nd|rd|th)?", w)
    if m and re.search(r"\d", w):
        words = num_words(m.group(1) + (m.group(3) or ""))
        words = re.findall(r"[a-z]+", words.lower())
        if w.startswith("$"):
            words.append("dollars")
        if m.group(2):
            words.append("percent")
        ps = [pron_word(x, depth + 1) for x in words]
        if all(ps):
            return [sum((p[0] for p in ps), [])]
    if re.fullmatch(r"[a-z']+", w):
        return [g2p_guess(w.replace("'", ""))]
    return None


def sentences(ep):
    for c in ep["story"]:
        for p in c["paras"]:
            yield from p


def tokens(s):
    """用空白切字；字稿裡句號後面忘了空格的（Africa.The）也拆開。U.S.、e.g. 這種縮寫不拆。
    網頁 speak.js 的 wordsOf 用同一條規則，兩邊要一致。"""
    return re.sub(r"([A-Za-z][.,!?])(?=[A-Za-z][a-z])", r"\1 ", s).split()


def build_pron(DATA, eps):
    """每集一個小檔 data/<節目>/ph/<日期>.json：這集字稿裡每個字的念法。內容沒變就不重寫。"""
    out_dir = DATA / "ph"
    out_dir.mkdir(exist_ok=True)
    memo, miss, wrote = {}, set(), 0
    for d, ep in eps.items():
        ph = {}
        for s in sentences(ep):
            for tok in tokens(s):
                k = key_of(tok)
                if not k or k in ph:
                    continue
                if k not in memo:
                    p = pron_word(k)
                    memo[k] = "|".join(" ".join(x) for x in p) if p else None
                if memo[k]:
                    ph[k] = memo[k]
                else:
                    miss.add(k)
        f = out_dir / f"{d}.json"
        txt = json.dumps(dict(sorted(ph.items())), separators=(",", ":"))
        if not f.exists() or f.read_text("utf-8") != txt:
            f.write_text(txt, "utf-8")
            wrote += 1
    print(f"  發音：{len(memo)} 個字，寫了 {wrote} 個檔；沒有念法的 {len(miss)} 個（不評分），例如 {sorted(miss)[:8]}")


# ---------- 難度 ----------
def difficulty(ep):
    from wordfreq import zipf_frequency
    words, secs, n_sent = 0, 0.0, 0
    rare, content = 0, 0
    for c in ep["story"]:
        if c.get("h", {}).get("news") is False:
            continue
        for pi, p in enumerate(c["paras"]):
            for si, s in enumerate(p):
                toks = tokens(s)
                words += len(toks)
                n_sent += 1
                t, e = (c.get("t") or [[]])[pi:pi + 1], (c.get("e") or [[]])[pi:pi + 1]
                if t and e and si < len(t[0]) and si < len(e[0]) and t[0][si] is not None and e[0][si] is not None:
                    secs += max(0.0, e[0][si] - t[0][si])
                for j, tok in enumerate(toks):
                    w = re.sub(r"[^A-Za-z'\-]", "", tok)
                    if len(w) < 3 or (j > 0 and w[0].isupper()):  # 人名地名不算生字
                        continue
                    content += 1
                    if zipf_frequency(w.lower(), "en") < 4.3:
                        rare += 1
    if not n_sent or not content:
        return None
    return {
        "wpm": round(words / secs * 60) if secs > 20 else None,
        "rare": rare / content,
        "len": words / n_sent,
    }


def levels(feats):
    """同一個節目裡比：三個指標各自標準化後平均，再切三等份。"""
    ds = [d for d, f in feats.items() if f]
    if len(ds) < 10:
        return {}
    cols = []
    for k in ("wpm", "rare", "len"):
        v = np.array([feats[d][k] if feats[d][k] is not None else np.nan for d in ds], dtype=float)
        v = np.where(np.isnan(v), np.nanmedian(v), v)
        cols.append((v - v.mean()) / (v.std() + 1e-9))
    score = cols[0] * 0.4 + cols[1] * 0.4 + cols[2] * 0.2
    lo, hi = np.quantile(score, [1 / 3, 2 / 3])
    return {d: (1 if s <= lo else 2 if s <= hi else 3) for d, s in zip(ds, score)}


# ---------- 向量：相關新聞、主題 ----------
def load_vec(DATA):
    meta = json.loads((DATA / "vec.json").read_text("utf-8"))
    Q = np.frombuffer((DATA / "vec.bin").read_bytes(), dtype=np.int8).reshape(-1, DIM).astype(np.float32)
    V = Q * np.array(meta["k"], dtype=np.float32)[:, None]
    V /= np.linalg.norm(V, axis=1, keepdims=True) + 1e-9
    return meta, V


def related(meta, V, has_text):
    r = np.array(meta.get("r") or [0.0] * len(meta["d"]), dtype=np.float32)
    S = V @ V.T - 0.5 * (r - np.median(r))[None, :]
    np.fill_diagonal(S, -9)
    out = {}
    for i, d in enumerate(meta["d"]):
        order = np.argsort(-S[i])
        picks = [meta["d"][j] for j in order if has_text.get(meta["d"][j])][:3]
        out[d] = picks
    return out


def topics_knn(meta, V, labels, show, k=9):
    """有標的照標的；沒標的看最像的 k 集已標集數，分數照相似度加權。"""
    ds = meta["d"]
    lab = [i for i, d in enumerate(ds) if f"{show}/{d}" in labels]
    out = {}
    if not lab:
        return out
    L = V[lab]
    for i, d in enumerate(ds):
        key = f"{show}/{d}"
        if key in labels:
            out[d] = [TID[t] for t in labels[key] if t in TID]
            continue
        sims = L @ V[i]
        top = np.argsort(-sims)[:k]
        score = np.zeros(len(TOPICS))
        for j in top:
            for t in labels[f"{show}/{ds[lab[j]]}"]:
                if t in TID:
                    score[TID[t]] += max(0.0, float(sims[j]))
        tot = sum(max(0.0, float(sims[j])) for j in top) or 1
        o = np.argsort(-score)
        pick = [int(o[0])] if score[o[0]] / tot >= 0.3 else []
        if pick and score[o[1]] / tot >= 0.3:
            pick.append(int(o[1]))
        out[d] = pick
    return out


def main():
    for sh in SHOWS:
        DATA = SITE_DATA / sh["id"]
        idx_f = DATA / "index.json"
        if not idx_f.exists():
            continue
        idx = json.loads(idx_f.read_text("utf-8"))
        eps = {}
        for e in idx["episodes"]:
            f = DATA / "ep" / f"{e['d']}.json"
            if f.exists():
                eps[e["d"]] = json.loads(f.read_text("utf-8"))
        build_pron(DATA, eps)

        feats = {d: difficulty(ep) for d, ep in eps.items()}
        lv = levels(feats)

        tp = {}
        if (DATA / "vec.bin").exists():
            meta, V = load_vec(DATA)
            rel = related(meta, V, {d: d in eps for d in meta["d"]})
            (DATA / "rel.json").write_text(json.dumps(rel, separators=(",", ":")), "utf-8")
            labels = json.loads(LABELS_F.read_text("utf-8")) if LABELS_F.exists() else {}
            tp = topics_knn(meta, V, labels, sh["id"])

        for e in idx["episodes"]:
            for k in ("lv", "wpm", "tp"):
                e.pop(k, None)
            d = e["d"]
            if d in lv:
                e["lv"] = lv[d]
            if feats.get(d) and feats[d]["wpm"]:
                e["wpm"] = feats[d]["wpm"]
            if tp.get(d):
                e["tp"] = tp[d]
        idx_f.write_text(json.dumps(idx, ensure_ascii=False, separators=(",", ":")), "utf-8")
        cnt = np.bincount([i for v in tp.values() for i in v], minlength=len(TOPICS))
        print(f"[{sh['id']}] 難度 {len(lv)} 集；主題：" + "、".join(f"{TOPICS[i][1]} {c}" for i, c in enumerate(cnt)))

    (SITE_DATA / "topics.json").write_text(json.dumps([{"id": t[0], "zh": t[1]} for t in TOPICS], ensure_ascii=False), "utf-8")


if __name__ == "__main__":
    sys.exit(main())
