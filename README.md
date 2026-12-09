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
| 跟讀 | 播放畫面左下「跟讀」：一句一句「聽原音 → 換你念（聽完自動錄音，念完停一下自動結束）→ 看分數」。分數卡：總分＋發音、流暢、語調、完整四項；每個字照念對沒有上色，點字看每個音（KK 音標）念成什麼、怎麼改，可以分別聽原音和自己念的那個字；最多 4 個要注意的地方（th 念成 s、字尾子音沒念、多加了「ㄜ」…）；節奏圖（每個字一塊，停頓太久標出來，和原音比快慢）；語調曲線（音高起伏和原音疊在一起）。每句記住最高分 |
| 主題、難度 | 列表第二排：簡單／中等／較難（說話速度、少見的字、句子長短，和同一個節目的其他集比）＋ 16 個主題（動物、太空、運動…），可以一起篩；播放畫面標題下也有，點主題就看那個主題的所有集數 |
| 相關新聞 | 每集最後：同一個節目裡內容最像的 3 集 |
| 紀錄 | 聽到哪、聽完沒、測驗答案都存在這台裝置（localStorage），不用登入 |
| 其他 | 深淺色（跟系統，按了記住）、鎖定畫面控制（Media Session：上一集／下一集）、可以加到主畫面 |

## 資料流程

`.github/workflows/daily.yml` 每天跑幾次：

1. `tools/fetch.py`：讀官方 Podcast RSS（集數、音檔、中文一句），再到 ICRT News Lunchbox 抓每天的文字稿，拆成故事句子＋段落翻譯、單字（含例句）、測驗（含答案），存成 `site/data/<節目>/ep/日期.json`（節目清單在 `tools/shows.json`，以後加別的節目只要加一筆）。News Bites 的字稿格式不同（`"format": "bites"`）：兩三則新聞各有中英標題、句子裡夾括號中文註解、沒有測驗，最後的 NEWS FLASH 做成一張單字卡；`parse_bites()` 處理 2021 年以來幾種版本（Have Your Say、Tasty Tidbit、NEWS FLASH）。新的一集一定先抓，剩下的額度從新到舊回補；查過沒有文字稿的日期記在 `missing.json`。
2. `tools/align.py`：faster-whisper 聽音檔（先用快的 `base.en`，對上不到 90% 的字再用 `small.en` 重對）拿到每個字的秒數，和字稿逐字對齊（difflib，單獨一個字的對應不採用），寫回每句的開始、結束時間。用英文模型是故意的：中文旁白它會直接跳過，不會把英文句子拉錯位置。一般對上 90% 以上的字。順序：最近 7 天的新集數先做，舊集數照 `shows.json` 的節目順序（國小先）從新到舊回補；早上兩次排程只對 5 集讓新集數早點上線，其他時段一次 45 集。對上不到 60% 時，多半是 ICRT 把別天的字稿貼到這天（差一兩天或兩天互換）：會到前後一週的頁面找真正對得上這集音檔的那份，明顯比較好才換，並在集數檔記 `srcDate`。國中字稿偶爾被整份貼兩三次，同一則新聞標題再出現就截掉。
3. `site/data/<節目>/index.json`：全部集數的輕量清單；`search.json`：字面搜尋用的全文。
4. `tools/embed.py`：語意搜尋的向量（BAAI/bge-m3，一律用 CPU 算：Mac 的 MPS 算短句會錯），存成 `vec.bin`＋`vec.json`；線上 `functions/api/search.js` 用 Cloudflare Workers AI 的同一個模型把搜尋字轉成向量比對。
5. `tools/derive.py`：難度（每集的 `lv`、`wpm`，寫回 `index.json`）、主題（`tp`；舊集數照 `tools/topic_labels.json`，新集數照意思最像的 9 集投票）、相關新聞（`rel.json`）、跟讀用的發音表（`ph/日期.json`：CMU 發音字典，查不到的字用 g2p_en 猜）。
6. 有新資料才提交，`cloudflare.yml` 接著部署到 Cloudflare Pages。

本機：

```bash
python3 tools/fetch.py --max-new 10
pip install -r tools/requirements.txt && python3 tools/align.py --limit 5
python3 -m http.server 8791 --directory site
```

## 跟讀評分（全部在手機上算）

錄音不離開手機。`site/speak/`：

- `model/phone.onnx.part*`：音素辨識模型 [HuBERT-base phoneme](https://huggingface.co/Peacockery/hubert-base-phoneme-en)（Apache-2.0，LibriSpeech 訓練，39 個 ARPAbet 音素），轉成 ONNX 再壓成 4 位元（卷積層 8 位元），63MB 切成四塊（Cloudflare Pages 單檔上限 25MB）。每次打開網站、畫面出來幾秒後先檢查手機裡的模型還在不在，不在就在背景下載（不問；也請瀏覽器不要自動清除這個網站的資料），存在瀏覽器的 Cache Storage，按「跟讀」時通常已經好了；念完時還沒下載完，分數卡先顯示進度，好了自動評分；下載失敗時，進跟讀會再試一次，還是不行就在字稿上方顯示「下載評分模型」按鈕，網路恢復也會自動再試。麥克風每句錄完就關（試過一直開著，iPhone 會把播放切到聽筒、聲音變很小）；iPhone Safari 沒設「永遠允許」時每次開麥克風都會問，網頁從打開麥克風花多久（超過 1.5 秒＝剛跳出詢問）判斷，有問過就在分數卡最上面教使用者設成允許（偵測不一定準，所以 iPhone 第一次跟讀也一定會出現一次；從主畫面打開時看不到 Safari 選單，改教 iPhone「設定」→ Safari →「麥克風」）；不開回音消除，免得 iPhone 改用通話模式把播放聲音壓小；錄音用一個自己的 AudioContext、錄完就關掉（接過麥克風的 AudioContext 留著，iPhone 會停在通話模式），再把聲音模式設回播放（navigator.audioSession），讓聲音回到喇叭。原音片段 `/api/clip` 從第一個完整的 MP3 音框開始給（iPhone Safari 解碼切在音框中間的 MP3 會失敗，「原音的某個字」按鈕就不見）。教學小卡的「知道了」只收起這一次跟讀，設好允許後就不會再被問、也不會再看到。換模型時改 `worker.js` 裡的 `MODEL.v`，舊快取會自動刪掉。
- `ort/`：onnxruntime-web（WASM，單執行緒：多執行緒要跨來源隔離，會擋掉 ICRT 的音檔）。
- `worker.js`：背景執行緒。模型算出每 20 毫秒每個音素的機率 → CTC 強制對齊拿到每個字的時間 → 每個音念對的機率（GOP：把這個音換成其他 38 個音或拿掉，看哪個最像），順便找「字尾多加了 ㄜ」；YIN 算音高。
- `speak.js`：麥克風錄音、拿原音片段、把引擎的數字變成分數和中文講評（台灣學生常見的混淆：th→s、v→b、字尾 n/ng、l/r…）。
- `functions/api/clip.js`：ICRT 的音檔沒有開放跨網域，原音那一句由這支 Pages Function 照秒數切 MP3 的位元組範圍轉給網頁（只接受 data 裡有的集數，不是開放代理），快取一年。

分數是參考：模型用大人的錄音訓練，小朋友的聲音偶爾會判得比較嚴。

## 設計規則

寫在 `site/index.html` 開頭的註解：主色薄荷綠（淺 #14B88A／深 #3BE3B0）只標「現在」；答錯的珊瑚紅只出現在測驗；手機優先、彈簧動效、尊重減少動態。
