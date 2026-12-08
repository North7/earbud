# Earbud 小耳朵

**用手機好好聽 ICRT News for Kids（國小）和 News Bites（國中）。** 打開就是今天那一集，播到哪句亮哪句，點一句從那句開始。

網站：<https://earbud.aronlab.dev/>（Aron Lab No.11）

非官方播放器，和 ICRT 沒有關係。新聞、音檔、文字稿、單字和測驗的版權都屬於 ICRT（台北國際社區廣播電台）的 [News for Kids、News Bites](https://www.icrt.com.tw/news_lunchbox.php?mlevel1=7&mlevel2=96)。音檔直接播放 ICRT 官方 Podcast 的檔案。

## 功能

| 地方 | 內容 |
|---|---|
| 首頁 | 國小／國中切換（手機上取代節目資訊）→ 今天這一集的大卡片（句數、單字數、題數、分鐘）→ 全部集數 |
| 集數列表 | 搜尋：字面（英文、中文、日期，含字稿全文）＋意思相近（搜「森林大火」也找到 bushfire 那集）、篩選（還沒聽完／聽完的／有字稿）、月份快速跳；每列一顆「▶ 5 分鐘」直接播，聽到一半顯示進度 |
| 播放畫面 | 像 Apple Podcasts 的逐字稿：正在播的句子亮、播過的變淡、自動跟著捲（手指一滑就先不搶，出現「回到正在播的句子」）；點句子跳過去 |
| 控制 | 上一句／下一句（取代傳統的前後 15 秒）、速度 1 → 0.9 → 0.75 → 0.6 → 1.2、單句重複、連續播放（播完自動接下一集） |
| 中文 | 預設藏起來：段落翻譯點「看中文」才出現、單字的中文模糊、點一下才看；右上「中文」一次全開 |
| 單字、測驗 | 4 個單字卡（含例句，「聽」直接跳到那段）、3 題選擇題（點了馬上對錯、答對幾題記下來） |
| 紀錄 | 聽到哪、聽完沒、測驗答案都存在這台裝置（localStorage），不用登入 |
| 其他 | 深淺色（跟系統，按了記住）、鎖定畫面控制（Media Session：上一集／下一集）、可以加到主畫面 |

## 資料流程

`.github/workflows/daily.yml` 每天跑幾次：

1. `tools/fetch.py`：讀官方 Podcast RSS（集數、音檔、中文一句），再到 ICRT News Lunchbox 抓每天的文字稿，拆成故事句子＋段落翻譯、單字（含例句）、測驗（含答案），存成 `site/data/<節目>/ep/日期.json`（節目清單在 `tools/shows.json`，以後加別的節目只要加一筆）。News Bites 的字稿格式不同（`"format": "bites"`）：兩三則新聞各有中英標題、句子裡夾括號中文註解、沒有測驗，最後的 NEWS FLASH 做成一張單字卡；`parse_bites()` 處理 2021 年以來幾種版本（Have Your Say、Tasty Tidbit、NEWS FLASH）。新的一集一定先抓，剩下的額度從新到舊回補；查過沒有文字稿的日期記在 `missing.json`。
2. `tools/align.py`：faster-whisper 聽音檔（先用快的 `base.en`，對上不到 90% 的字再用 `small.en` 重對）拿到每個字的秒數，和字稿逐字對齊（difflib，單獨一個字的對應不採用），寫回每句的開始、結束時間。用英文模型是故意的：中文旁白它會直接跳過，不會把英文句子拉錯位置。一般對上 90% 以上的字。順序：最近 7 天的新集數先做，舊集數照 `shows.json` 的節目順序（國小先）從新到舊回補；早上兩次排程只對 5 集讓新集數早點上線，其他時段一次 45 集。對上不到 60% 時，多半是 ICRT 把別天的字稿貼到這天（差一兩天或兩天互換）：會到前後一週的頁面找真正對得上這集音檔的那份，明顯比較好才換，並在集數檔記 `srcDate`。國中字稿偶爾被整份貼兩三次，同一則新聞標題再出現就截掉。
3. `site/data/<節目>/index.json`：全部集數的輕量清單；`search.json`：字面搜尋用的全文。
4. `tools/embed.py`：語意搜尋的向量（BAAI/bge-m3，一律用 CPU 算：Mac 的 MPS 算短句會錯），存成 `vec.bin`＋`vec.json`；線上 `functions/api/search.js` 用 Cloudflare Workers AI 的同一個模型把搜尋字轉成向量比對。
5. 有新資料才提交，`cloudflare.yml` 接著部署到 Cloudflare Pages。

本機：

```bash
python3 tools/fetch.py --max-new 10
pip install -r tools/requirements.txt && python3 tools/align.py --limit 5
python3 -m http.server 8791 --directory site
```

## 設計規則

寫在 `site/index.html` 開頭的註解：主色薄荷綠（淺 #14B88A／深 #3BE3B0）只標「現在」；答錯的珊瑚紅只出現在測驗；手機優先、彈簧動效、尊重減少動態。
