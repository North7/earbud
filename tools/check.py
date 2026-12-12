"""每天更新資料後的檢查：放在 derive.py 後面、提交前面。

硬錯誤（清單說有字稿、集數檔卻不見或壞掉）讓這一步變紅；網頁本身會略過壞掉的題目、時間，所以不擋提交
（daily.yml 這一步設 continue-on-error）。軟問題（測驗沒有合法答案、句子或字的時間不合理、清單和集數檔對不上）
全部算數量寫進摘要，只有最近 10 天的集數逐條標出來，舊集數已知的問題不會每天重複吵。

    python3 tools/check.py            # 檢查 site/data
    python3 tools/check.py --all      # 舊集數的問題也逐條列出
"""
import datetime as dt
import json
import os
import sys
from collections import Counter
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "site" / "data"
GH = os.environ.get("GITHUB_ACTIONS") == "true"


def quiz_ok(q):
    """和網頁上的 qOK 同一個規則：答案是整數、在選項範圍內，至少兩個選項。"""
    a, opts = q.get("a"), q.get("opts")
    return type(a) is int and isinstance(opts, list) and len(opts) >= 2 and 0 <= a < len(opts)


def check_ep(ep, r):
    """回傳這一集的軟問題清單。"""
    out = []
    quiz = ep.get("quiz") or []
    for i, q in enumerate(quiz, 1):
        if not quiz_ok(q):
            out.append(("quiz", f"第 {i} 題沒有合法答案（a={q.get('a')}，{len(q.get('opts') or [])} 個選項），網頁上不計分"))
        elif any(not str(o).strip() for o in q["opts"]) or len(set(q["opts"])) != len(q["opts"]):
            out.append(("quiz", f"第 {i} 題有空白或重複的選項"))
    if r.get("q", 0) != len(quiz):
        out.append(("index", f"清單寫 {r.get('q')} 題，集數檔有 {len(quiz)} 題"))
    dur = ep.get("dur") or r.get("s") or 0
    if ep.get("aligned"):
        bad_t = bad_w = 0
        for b in ep.get("story") or []:
            for j, para in enumerate(b.get("paras") or []):
                for k, s in enumerate(para):
                    try:
                        t, e = b["t"][j][k], b["e"][j][k]
                    except (KeyError, IndexError, TypeError):
                        bad_t += 1
                        continue
                    if t is None or e is None:
                        continue
                    if t < 0 or e < t or (dur and e > dur + 3):
                        bad_t += 1
                    w = (b.get("w") or [[]] * (j + 1))[j]
                    w = w[k] if w and k < len(w) else None
                    if w:
                        # 第一個字可以從句子開始前一點點開始（句子時間和逐字時間是兩個模型對的），差到 1 秒以上才算錯
                        span = (e - t) * 100 + 50
                        if len(w) % 2 or w[0] < -100 or any(y < x for x, y in zip(w, w[1:])) or w[-1] > span:
                            bad_w += 1
        if bad_t:
            out.append(("time", f"{bad_t} 句的開始、結束時間不合理"))
        if bad_w:
            out.append(("words", f"{bad_w} 句的逐字時間不合理（順序倒了、或超出那一句）"))
    return out


def main():
    show_all = "--all" in sys.argv
    recent = (dt.datetime.utcnow() + dt.timedelta(hours=8) - dt.timedelta(days=10)).strftime("%Y-%m-%d")
    errors, soft, lines = [], Counter(), []
    shows = json.loads((DATA / "shows.json").read_text("utf-8"))
    for sh in shows:
        sid = sh["id"]
        try:
            idx = json.loads((DATA / sid / "index.json").read_text("utf-8"))["episodes"]
        except Exception as e:
            errors.append(f"{sid}/index.json 讀不了：{e}")
            continue
        for r in idx:
            if not r.get("n"):
                continue
            f = DATA / sid / "ep" / f"{r['d']}.json"
            try:
                ep = json.loads(f.read_text("utf-8"))
                assert isinstance(ep.get("story"), list) and ep["story"], "沒有故事"
            except Exception as e:
                errors.append(f"{sid}/{r['d']}：清單說有字稿，集數檔{'不見了' if not f.exists() else f'壞掉（{e}）'}")
                continue
            for kind, msg in check_ep(ep, r):
                soft[kind] += 1
                if show_all or r["d"] >= recent:
                    lines.append(f"{sid}/{r['d']}：{msg}")

    names = {"quiz": ("沒有合法答案的測驗", "題"), "index": ("清單對不上", "集"), "time": ("句子時間不合理", "集"), "words": ("逐字時間不合理", "集")}
    summary = ["## 資料檢查", "", f"- 硬錯誤：{len(errors)}"] + [f"- {names[k][0]}：{v} {names[k][1]}" for k, v in sorted(soft.items())]
    if lines:
        summary += ["", "最近 10 天：", *[f"- {x}" for x in lines]]
    print("\n".join(summary))
    for x in errors:
        print(f"::error::{x}" if GH else f"錯誤 {x}")
    for x in lines:
        print(f"::warning::{x}" if GH else f"注意 {x}")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write("\n".join(summary + [""] + [f"- 錯誤：{x}" for x in errors]) + "\n")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
