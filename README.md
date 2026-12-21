# drop-to-md

> **丟進來，變 Markdown。**
> 文件、簡報、圖片一鍵轉 MD；YouTube、影片與錄音變成可讀逐字稿；任何產出一鍵摘要。
>
> **Drop it in, get Markdown.**
> Docs, slides and images to MD; YouTube, video and audio to readable transcripts;
> everything one click from a summary.

什麼都能變 Markdown——文件直接轉，影音變逐字稿，全部可以一鍵摘要。全程在你自己的
電腦上跑：檔案與聲音／影像不會上傳；只有在你按「產生摘要」或需要幫字幕加標點／
簡轉繁時，那段「文字」會送到你自己登入的 Claude 或 Codex（用你既有的訂閱，沒有
額外 API 費用）。yt-dlp 會連上 YouTube 下載公開影片的字幕／音軌，這是唯一對外連線
的步驟。

---

## 安裝指南

以下步驟只需做一次。全部在「終端機」(Terminal) app 裡執行
（Launchpad 搜「終端機」或「Terminal」就找得到）。

### 0. 下載 drop-to-md 本身

```bash
git clone https://github.com/Habbo-Shibbo/drop-to-md ~/drop-to-md
cd ~/drop-to-md
```

（不熟 git 的話：GitHub 頁面右上角綠色「Code」→「Download ZIP」，解壓縮後
在終端機 `cd` 進那個資料夾也一樣。）

### 1. 裝 Homebrew（如果還沒有）

到 [brew.sh](https://brew.sh) 照首頁指令貼一次。已經有就跳過。

### 2. 用 brew 裝各引擎

```bash
brew install yt-dlp openai-whisper tesseract tesseract-lang poppler
```

- `yt-dlp`：抓 YouTube 字幕／音軌
- `openai-whisper`：本機語音辨識（錄音檔／影片逐字稿）
- `tesseract` + `tesseract-lang`：本機 OCR（含 `chi_tra`/`chi_sim`/`eng`，掃描版
  PDF／圖片用）
- `poppler`：提供 `pdftoppm`/`pdftotext`，PDF 轉圖供 OCR 用

裝完可以驗證一下：

```bash
yt-dlp --version
which whisper
tesseract --list-langs   # 應該看得到 chi_tra
pdftoppm -v
```

### 3. 抓 markitdown 原始碼

drop-to-md 不依賴系統 PATH 或 pipx，而是自帶一個 venv、從 markitdown 原始碼安裝
（pipx 版本常常太舊，跟新版 Python 有相容性問題）：

```bash
git clone https://github.com/microsoft/markitdown ~/markitdown
```

### 4. 建立本專案的 venv 並安裝依賴

在 drop-to-md 專案根目錄（就是這個 README 所在的資料夾）執行：

```bash
python3 -m venv venv
venv/bin/pip install 'youtube-transcript-api>=1.0.0'
venv/bin/pip install "$HOME/markitdown/packages/markitdown[pptx,docx,xlsx,xls,pdf,outlook,audio-transcription]"
```

> 注意第三行要用雙引號：單引號會讓 `~`／`$HOME` 不被展開，pip 會報
> 「File does not exist」。

> 為什麼先裝 `youtube-transcript-api`：markitdown 的某些 extras 在解析依賴時，先把
> 這個套件裝好可以避開一個安裝順序的小麻煩。兩行指令都跑完、沒有紅字報錯即可。

裝完驗證：

```bash
venv/bin/markitdown --version
```

看到版本號（例如 `markitdown 0.1.6`）就代表成功。

### 4.5 選配：裝 mlx-whisper（強烈建議，Apple Silicon 專用）

沒有字幕的 YouTube 影片與本機錄音要靠 Whisper 語音轉錄，CPU 版很慢。
`mlx-whisper` 走 Apple GPU，實測快約 13 倍（3 分鐘音檔：184 秒 → 14 秒）：

```bash
venv/bin/pip install mlx-whisper
```

裝好後 app 會自動優先使用它，失敗才退回 CPU 版；不裝也能用，只是慢。
第一次執行會下載模型（約 1.5GB，只需一次）。

### 4.6 選配：裝 cmudict（英文標註要顯示音標才需要）

「英文難字就地標註」會在難字後面加上美式 IPA 音標，段落下方的片語（idiom）
說明也一樣附音標。音標由 CMUdict（卡內基美隆發音字典，約 12.6 萬詞）查出，
不讓 AI 自己寫——AI 標錯中譯你讀上下文看得出來，標錯音標卻完全看不出來，
會直接學到錯的唸法。多字片語會套用英語的片語重音：功能詞不標重音，主重音
只落在最後一個內容詞，不會變成每個字都帶重音的 /ˈkip ˈɪt ˈkloʊs/。

```bash
venv/bin/pip install cmudict
```

不裝也能用，標註照常產出，只是音標改由 AI 推測，且產出檔頂端會明寫
「音標為 AI 推測、未經字典校正」。

### 5. 裝 AI CLI（Claude Code 或 Codex，擇一或都裝）

摘要與字幕加標點靠這個。先裝 Node（如果還沒有）：

```bash
brew install node
```

Claude Code（需要 Claude Pro 以上方案）：

```bash
npm install -g @anthropic-ai/claude-code
```

Codex（ChatGPT 免費帳號即可用，付費方案額度較大）：

```bash
npm install -g @openai/codex
```

裝好後第一次啟動（在終端機打 `claude` 或 `codex`）會請你登入帳號，瀏覽器會跳出
授權頁面。用你既有的訂閱，不用另外付 API 費用。

### 6. 驗證環境

```bash
./requirements-check.sh
```

全部 `[OK]` 才算裝好。任何一項 `[FAIL]`，照該行附的提示指令補裝即可，補完再跑一次。

### 7. 啟動

雙擊 `drop-to-md.command`（第一次可能會跳「無法驗證開發者」，右鍵→打開一次即可）。
瀏覽器會自動開啟 `http://127.0.0.1:8771`（若該埠被佔用會自動往上換成 8772、8773…，
以終端機印出的網址為準）。之後每次要用，一樣雙擊這個檔案即可，
不用再碰終端機。

伺服器只綁 `127.0.0.1`，不會對外部網路開放。

---

## 支援的格式

pdf、docx、pptx、xlsx/xls、csv、html/htm、json、xml、txt、epub、ipynb、zip、
Outlook `.msg`、圖片（jpg/png/…）、音檔（mp3/m4a/wav/aac/flac/ogg）、
影片檔（mp4/mov/m4v/webm/mkv，走 Whisper 逐字稿）、YouTube 網址（摘要／逐字稿）。

掃描版 PDF 或純圖片會自動觸發本機 OCR（tesseract），辨識結果會加註「可能有誤」
提醒覆核。

## 技術棧：本地 vs 雲端

| 引擎 | 位置 | 說明 |
|---|---|---|
| markitdown | 本地 | 檔案轉 Markdown |
| tesseract | 本地 | OCR 辨識掃描件 |
| mlx-whisper／whisper | 本地 | 音檔／影片逐字稿。裝了 mlx-whisper 就走 Apple GPU（快約 13 倍），否則用 CPU 版；首次使用會從 Hugging Face 下載模型檔（約 1.5GB，只需一次） |
| OpenCC | 本地 | 簡體轉繁體（台灣用字），確保產出不會混進簡體 |
| yt-dlp | 本地執行／連 YouTube | 只下載公開影片的字幕／音軌，不上傳任何內容 |
| Claude / Codex（headless） | 雲端（你自己的訂閱） | **只有**在產生摘要、或字幕加標點／簡轉繁時，把該段「文字」送出去；檔案本體、聲音、影像全程不離開你的電腦 |

## 更新 markitdown

啟動時會自動檢查 `~/markitdown` 是否落後上游（離線或逾時會靜默跳過，不打擾你）。
落後時左欄技術棧區塊會亮黃色徽章，按「更新」會 `git pull` 並重裝 venv；更新前會
記下舊版本的 commit hash，更新完可以按「回滾」退回更新前的版本。

手動操作等效指令：

```bash
cd ~/markitdown && git pull
cd ~/drop-to-md   # 換成你放這個專案的資料夾
venv/bin/pip install --upgrade "$HOME/markitdown/packages/markitdown[pptx,docx,xlsx,xls,pdf,outlook,audio-transcription]"
```

## yt-dlp 更新

字幕抓取若失敗，介面會出現「yt-dlp 可能過舊，按此更新」按鈕，等同執行：

```bash
brew upgrade yt-dlp
```

## 暫存資料夾清理

`work/` 資料夾存放字幕、逐字稿等中間暫存檔，方便除錯與重跑，不會自動清空
（OCR 用的中間 PNG 例外，用完即刪）。想清空可以直接刪除 `work/` 目錄內容，
下次轉檔會自動重建。`uploads/`、`outputs/`、`venv/` 皆已列入 `.gitignore`。
