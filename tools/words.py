"""每個字的秒數：播放畫面逐字亮起、查字和生字本放主播念那個字的原音用。

align.py 已經有每一句的開始、結束時間；這裡在每一句裡面，用英文 CTC 模型（torchaudio 的
WAV2VEC2_ASR_BASE_960H）做強制對齊：字稿已知，只要找每個字母落在哪一格，所以比 Whisper 的字級時間準。

存法：故事每一句旁邊多一個 "w"（和 "t"、"e" 一樣按段落、句子排），
內容是 [開始, 結束, 開始, 結束, …]，每個字兩個數，單位 0.01 秒，從那一句的 "t" 算起。
「字」的切法和網頁一樣：拿掉句子裡的中文小註解（gate (門欄)）之後，用空白切開。
念不出來的符號（— 之類）沿用前一個字的結束時間。

用法：python tools/words.py [--limit N] [--force] [--jobs 3] [--shard i/n]
舊集數一次回補用 .github/workflows/words-backfill.yml（切 20 份同時跑）。
"""
import argparse, json, re, sys, os
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
GLOSS = re.compile(r"\s*[(（][^()（）]*[㐀-鿿][^()（）]*[)）]")  # 和網頁的 GLOSS_RE 一樣
VERSION = 1
SR = 16000


def tokens(s):
    return GLOSS.sub("", s).split()


_inflect = None


def spoken(tok):
    """一個字念出來的字母（A–Z 和 '），用 | 隔開念成好幾個字的（12 → TWELVE、wheel-chair → WHEEL|CHAIR）。"""
    global _inflect
    t = tok.replace("’", "'").replace("‘", "'")
    t = t.replace("&", " and ").replace("%", " percent ")
    def num(m):
        global _inflect
        if _inflect is None:
            import inflect
            _inflect = inflect.engine()
        n = m.group(0).replace(",", "")
        try:
            w = _inflect.number_to_words(n, andword="")
        except Exception:
            w = " ".join(n)
        return " " + w.replace("-", " ").replace(",", " ") + " "
    t = re.sub(r"\d[\d,]*(\.\d+)?", num, t)
    parts = [re.sub(r"[^A-Za-z']", "", p).strip("'").upper() for p in re.split(r"[\s\-–—/]+", t)]
    return "|".join(p for p in parts if p)


_model = None


def model():
    global _model
    if _model is None:
        import torch, torchaudio
        torch.set_num_threads(int(os.environ.get("WORDS_THREADS", "3")))
        b = torchaudio.pipelines.WAV2VEC2_ASR_BASE_960H
        dev = os.environ.get("WORDS_DEVICE", "cpu")  # 本機回補可以用 mps（Mac 的顯示晶片），快很多
        _model = (b.get_model().eval().to(dev), {c: i for i, c in enumerate(b.get_labels())}, dev)
    return _model


def align_sentence(wav, t, e, toks):
    import torch, torchaudio.functional as F
    m, lab, dev = model()
    a, b = max(0.0, t - 0.25), min(len(wav) / SR, e + 0.3)
    seg = torch.from_numpy(wav[int(a * SR):int(b * SR)]).unsqueeze(0)
    sp = [spoken(x) for x in toks]
    words = [(i, w) for i, x in enumerate(sp) for w in x.split("|") if w]
    if not words or seg.shape[1] < SR * 0.2:
        return None
    text = "|".join(w for _, w in words)
    target = [lab[c] for c in text if c in lab]
    with torch.inference_mode():
        em, _ = m(seg.to(dev))
        em = torch.log_softmax(em, dim=-1).float().cpu()
    frames = em.shape[1]
    if len(target) * 1.05 > frames:
        return None
    ali, scores = F.forced_align(em, torch.tensor([target], dtype=torch.int32), blank=0)
    spans = F.merge_tokens(ali[0], scores[0].exp())
    sec = (b - a) / frames
    # spans 照 target 一個一個字母；| 也是一個 token
    res, k = [], 0
    for _, w in words:
        n = len([c for c in w if c in lab])
        if k + n > len(spans):
            return None
        s0, s1 = spans[k].start, spans[k + n - 1].end
        res.append((a + s0 * sec, a + s1 * sec))
        k += n
        if k < len(spans) and spans[k].token == lab["|"]:
            k += 1
    # 同一個 token 念成好幾個字（數字）：取第一個字的開始、最後一個字的結束
    out, prev_end, j = [], t, 0
    for i, x in enumerate(sp):
        n = len([w for w in x.split("|") if w])
        if n:
            s, en = res[j][0], res[j + n - 1][1]
            j += n
            prev_end = en
        else:
            s = en = prev_end
        out += [round((s - t) * 100), round((en - t) * 100)]
    return out


def process(path, force=False):
    from faster_whisper.audio import decode_audio
    from align import download  # 同一份音檔快取
    f = Path(path)
    ep = json.loads(f.read_text("utf-8"))
    if not ep.get("aligned") or not ep.get("story") or (ep.get("wv") == VERSION and not force):
        return f.name, "skip"
    key = f"{f.parent.parent.name}-{f.stem}"
    mp3 = download(ep["audio"], key)
    wav = decode_audio(str(mp3), sampling_rate=SR)
    if os.environ.get("WORDS_DELETE"):  # 一次回補兩千集時不留音檔，免得佔掉 10 GB
        mp3.unlink(missing_ok=True)
    ok = tot = 0
    for c in ep["story"]:
        if not c.get("t"):
            continue
        c["w"] = []
        for pi, p in enumerate(c["paras"]):
            row = []
            for si, s in enumerate(p):
                t, e = c["t"][pi][si], c["e"][pi][si]
                tot += 1
                r = None
                if t is not None and e and e > t:
                    try:
                        r = align_sentence(wav, t, e, tokens(s))
                    except Exception as ex:
                        print("  ", f.name, pi, si, ex, file=sys.stderr)
                if r:
                    ok += 1
                row.append(r or [])
            c["w"].append(row)
    ep["wv"] = VERSION
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(ep, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(f)
    return f.name, f"{ok}/{tot}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--shard", default="", help="i/n：只做第 i 份（GitHub 上好幾台一起回補）")
    ap.add_argument("files", nargs="*")
    a = ap.parse_args()
    files = a.files or sorted((ROOT / "site" / "data").glob("*/ep/*.json"), key=lambda p: (p.stem, str(p)), reverse=True)  # 同一天兩個節目都有：連路徑一起排，每台機器切出來的份才一樣
    todo = []
    for p in files:
        ep = json.loads(Path(p).read_text("utf-8"))
        if ep.get("aligned") and ep.get("story") and (a.force or ep.get("wv") != VERSION):
            todo.append(str(p))
    if a.shard:
        i, n = map(int, a.shard.split("/"))
        todo = todo[i::n]
    if a.limit:
        todo = todo[:a.limit]
    print(f"{len(todo)} 集要算", flush=True)
    if a.jobs <= 1:
        for p in todo:
            print(*process(p, a.force), flush=True)
    else:
        with ProcessPoolExecutor(a.jobs) as ex:
            futs = {ex.submit(process, p, a.force): p for p in todo}
            for i, fu in enumerate(as_completed(futs), 1):
                try:
                    print(i, *fu.result(), flush=True)
                except Exception as e:
                    print(i, futs[fu], "失敗", e, flush=True)


if __name__ == "__main__":
    main()
