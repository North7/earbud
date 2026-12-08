#!/usr/bin/env python3
"""語意搜尋用的向量：每集一段「這集在講什麼」的文字，用 BAAI/bge-m3（中英文都懂）轉成向量。

搜尋時 Cloudflare 的 Function（functions/api/search.js）用 Workers AI 的同一個模型
@cf/baai/bge-m3 把小朋友打的字轉成向量，比誰的意思最近。

輸出 site/data/vec.bin（每集 1024 個 int8）＋ site/data/vec.json（日期、每集的縮放比例、內容雜湊）。
只重算新的、或內容變了的集數（例如舊集數補上了文字稿）。
用法：python3 tools/embed.py
"""
import hashlib, json, sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "site" / "data"
DIM = 1024


def doc_text(e, ep):
    parts = [e["t"], e.get("zh", "")]
    if ep:
        parts += [c["zh"] for c in ep["story"] if c.get("zh")]
        # 英文故事的前幾句也放進去，英文搜尋比較準
        sents = [s for c in ep["story"] for p in c["paras"] for s in p]
        parts.append(" ".join(sents[:12]))
        parts += [f'{v["word"]} {v["zh"]}' for v in ep["vocab"]["items"]]
    return "\n".join(p for p in parts if p)[:1500]


def main():
    index = json.loads((DATA / "index.json").read_text("utf-8"))["episodes"]
    meta_f, bin_f = DATA / "vec.json", DATA / "vec.bin"
    old = {}
    if meta_f.exists() and bin_f.exists():
        meta = json.loads(meta_f.read_text("utf-8"))
        arr = np.frombuffer(bin_f.read_bytes(), dtype=np.int8).reshape(-1, DIM)
        for i, d in enumerate(meta["d"]):
            old[d] = (meta["h"][i], meta["k"][i], arr[i])

    texts, todo = {}, []
    for e in index:
        f = DATA / "ep" / f"{e['d']}.json"
        ep = json.loads(f.read_text("utf-8")) if f.exists() else None
        t = doc_text(e, ep)
        h = hashlib.md5(t.encode()).hexdigest()[:10]
        texts[e["d"]] = (t, h)
        if e["d"] not in old or old[e["d"]][0] != h:
            todo.append(e["d"])
    print(f"向量：{len(index)} 集，要算 {len(todo)} 集")

    new = {}
    if todo:
        from sentence_transformers import SentenceTransformer
        model = SentenceTransformer("BAAI/bge-m3")
        model.max_seq_length = 512
        vecs = model.encode([texts[d][0] for d in todo], batch_size=16,
                            normalize_embeddings=True, show_progress_bar=True)
        for d, v in zip(todo, vecs):
            k = float(np.abs(v).max()) / 127.0
            new[d] = (texts[d][1], k, np.round(v / k).astype(np.int8))

    ds, hs, ks, rows = [], [], [], []
    for e in index:  # 新到舊，和 index.json 同順序
        d = e["d"]
        h, k, q = new.get(d) or old[d]
        ds.append(d); hs.append(h); ks.append(round(k, 7)); rows.append(q)
    bin_f.write_bytes(np.stack(rows).astype(np.int8).tobytes())
    meta_f.write_text(json.dumps({"model": "bge-m3", "dim": DIM, "d": ds, "k": ks, "h": hs},
                                 separators=(",", ":")), "utf-8")
    print(f"vec.bin：{bin_f.stat().st_size // 1024} KB")


if __name__ == "__main__":
    sys.exit(main())
