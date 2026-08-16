// lib/manual.js — app 內建說明頁（使用手冊／安裝程序共用同一個覆蓋層）。
// 內容直接注入頁面，不開新分頁、不另外給 .md 檔，也不做多步驟對話框
// ——一頁到底，左側目錄跳章節。
// 觸發：header 的「使用手冊」→ openManual()、「安裝程序」→ openInstall()；
// Esc 或右上角 ✕ 關閉。

const FIRST_RUN_KEY = "dropmd_seen_manual";

const MANUAL_SECTIONS = [
  {
    id: "start",
    t: "1. 這個工具在做什麼",
    h: `
<p>drop-to-md 把「檔案／YouTube／錄音／影片」變成你可以直接用的 Markdown，
再依你的設定濃縮成摘要。整個流程跑在你自己的電腦上，網頁只是操作面板
（server 只綁 <code>127.0.0.1</code>，不對外開放）。</p>
<h4>三欄分工</h4>
<ul>
  <li><b>左欄（操作）</b>：拖檔案／選檔案、貼 YouTube 網址、最近產出、技術棧、摘要選項。</li>
  <li><b>中欄（預覽）</b>：轉出來的 Markdown 排版後的樣子，唯讀。上方「顯示文件」可切換要看哪一份。</li>
  <li><b>右欄（編輯）</b>：直接改文字。「Trace 對照」開著會顯示你改了什麼（<span class="del-demo">紅色刪除</span>、<span class="ins-demo">綠色新增</span>），關掉就是單純的大編輯區。</li>
</ul>
<div class="kpoint">中欄與右欄可以各自選不同文件——例如中欄看摘要、右欄編輯原始逐字稿。</div>
`,
  },
  {
    id: "input",
    t: "2. 四種丟東西進來的方式",
    h: `
<h4>① 拖放</h4>
<p>把檔案拖進左欄的虛線框即可，可一次多個。</p>

<h4>② 選檔案</h4>
<p>按「選檔案…」跳出系統選檔視窗（可複選）。跟拖放的差別只在操作習慣，結果一樣。</p>

<h4>③ YouTube 網址</h4>
<p>貼上網址按「轉換」。詳見第 4 節。</p>

<h4>④ 錄音檔／影片檔</h4>
<p>音檔（mp3／m4a／wav／aac／flac／ogg）與影片檔（mp4／mov／m4v／webm／mkv）
會自動走語音轉逐字稿，不會嘗試用 markitdown 解析。</p>

<h4>支援的檔案格式</h4>
<p><b>文件類</b>：pdf、docx、pptx、xlsx／xls、csv、html／htm、json、xml、txt、epub、ipynb、zip、Outlook .msg<br>
<b>圖片</b>：jpg、png 等常見格式（走 OCR）<br>
<b>影音</b>：上面列的音檔與影片檔（走 Whisper）</p>

<div class="kpoint">掃描版 PDF 或純圖片，文字量低於門檻時會自動改用本機 OCR（tesseract，中文＋英文），
產出會標註「已用 OCR 辨識，可能有誤」提醒你覆核。</div>
`,
  },
  {
    id: "youtube",
    t: "3. YouTube 怎麼處理",
    h: `
<h4>字幕優先順序</h4>
<p>按下「轉換」後，程式會依序嘗試：<b>官方字幕 → 自動字幕</b>。
兩者只要有一個抓得到，就直接用，不會問你。
（YouTube 偶爾會漏回字幕，程式抓不到時會自動等兩秒重試一次才宣告沒有。）</p>

<h4>完全沒有字幕時</h4>
<p>會跳出確認框，並先告訴你影片長度與<b>預估轉錄時間</b>，例如：</p>
<pre>影片長度：21 分 44 秒
預估轉錄時間：約 3 分鐘</pre>
<p>超過 30 分鐘會提醒、超過 1 小時會建議你改找有字幕的版本。按確定才會開始下載音軌並轉錄。</p>

<h4>兩種產出</h4>
<ul>
  <li><b>AI 摘要</b>：固定格式（重點摘要數條＋完整脈絡）。<b>不吃左欄摘要面板的設定</b>，詳見第 5 節。</li>
  <li><b>可讀逐字稿</b>：全文加標點、分段，每約 200 字插一個 <code>[MM:SS]</code> 時間標記，不是每句都標。</li>
</ul>

<h4>外語字幕</h4>
<p>字幕不是中文時（例如英文訪談），逐字稿會多一個選項：</p>
<ul>
  <li><b>原文整理</b>（預設）：只加標點與分段，<b>不翻譯</b>。</li>
  <li><b>翻譯成繁中</b>：翻成繁體中文，檔案開頭會標明「本逐字稿為 AI 翻譯」。</li>
</ul>
<div class="kpoint">建議留在「原文整理」。之後要中文摘要時，AI 讀英文原文直接寫繁中摘要，
只經過一次語言轉換；先翻成中文再摘要會多一層損耗。</div>
`,
  },
  {
    id: "summary",
    t: "4. 兩種摘要的差別（重要）",
    h: `
<p>介面上有兩個地方會產生摘要，行為<b>不一樣</b>：</p>
<table class="mt">
  <tr><th></th><th>YouTube 的「AI 摘要」鈕</th><th>左欄「摘要選項」面板</th></tr>
  <tr><td>吃長度／語氣／角色設定</td><td><b>不吃</b>，固定格式</td><td>吃</td></tr>
  <tr><td>產出結構</td><td>重點摘要＋完整脈絡</td><td>依你選的讀者角色重新組織</td></tr>
  <tr><td>適合什麼時候用</td><td>快速看懂一支影片</td><td>要特定長度、語氣或給特定對象看</td></tr>
</table>
<div class="kpoint">想要客製版本時的做法：YouTube 先按「可讀逐字稿」，等它出來後在左欄調好設定，
再按「產生摘要」。兩份產出會同時留在文件列表裡，可以來回比較。</div>

<h4>摘要面板的三個參數</h4>
<p><b>長度</b>：拉桿 20%／40%／60%／80%／100%，是相對<b>原文字數</b>的比例。
面板上會即時顯示目標字數（例如「40%（約 1,860 字）」）。</p>

<p><b>語氣</b>：正式（書面語）／隨和（像跟同事講話）／精簡俐落（多條列、零修飾）／
說服．行銷（強調價值主張）／中立客觀（記者式，不帶評論）。</p>

<p><b>讀者角色</b>：決策主管（只要結論與行動）／技術實作者（方法、限制、坑）／
業務．客戶溝通（賣點與話術）／財務．營運（數字與成本效益）／完全外行（白話比喻）／
自訂（自己填，例如「給家長看」）。</p>

<h4>摘要的底線規則</h4>
<ul>
  <li>只能整理原文有的內容，<b>不准編造</b>、不補充背景知識、不猜數字。</li>
  <li>金額、百分比、日期照抄原文，<b>不換算幣別或單位</b>。</li>
  <li>一律輸出繁體中文（台灣用字）。即使 AI 偶爾出簡體，本機的 OpenCC 會再轉一次。</li>
</ul>
`,
  },
  {
    id: "edit",
    t: "5. 編輯與 Trace 對照",
    h: `
<p>右欄可以直接修改任何一份文件。上方「編輯對象」選要編哪一份。</p>
<ul>
  <li><b>Trace 對照：開</b> — 左半邊顯示對照底本（唯讀），右半邊是編輯區，
      你的修改會即時以<span class="del-demo">紅色刪除線</span>與<span class="ins-demo">綠色新增</span>標出來。
      「對照底本」可以另外選一份文件，例如拿摘要跟原始逐字稿對照。</li>
  <li><b>Trace 對照：關</b> — 原文欄整個收起來，編輯區放大到全寬，適合專心寫。</li>
</ul>
<div class="kpoint">切換編輯對象時如果有還沒存的修改，會先跳確認框，不會默默弄丟你的東西。</div>
`,
  },
  {
    id: "files",
    t: "6. 檔案存在哪裡、怎麼命名",
    h: `
<h4>存放位置</h4>
<p>所有產出都在專案資料夾的 <code>outputs/</code> 底下：</p>
<pre id="manual-outputs-path">outputs/</pre>
<p>存檔後畫面會顯示完整路徑，旁邊兩顆按鈕：<b>開啟檔案</b>（用預設程式打開）、
<b>在 Finder 顯示</b>（跳到檔案所在資料夾）。</p>

<h4>命名規則</h4>
<table class="mt">
  <tr><th>來源</th><th>檔名</th></tr>
  <tr><td>一般檔案轉換</td><td><code>&lt;原檔名&gt;.md</code></td></tr>
  <tr><td>錄音／影片逐字稿</td><td><code>&lt;原檔名&gt;.transcript.md</code></td></tr>
  <tr><td>YouTube 逐字稿</td><td><code>&lt;影片標題&gt;.transcript.md</code></td></tr>
  <tr><td>YouTube 逐字稿（翻譯版）</td><td><code>&lt;影片標題&gt;.transcript-translated.md</code></td></tr>
  <tr><td>YouTube AI 摘要</td><td><code>&lt;影片標題&gt;.summary.md</code></td></tr>
  <tr><td>面板產生的摘要</td><td><code>&lt;來源檔名&gt;-summary-&lt;比例&gt;pct.md</code></td></tr>
  <tr><td>編輯後另存</td><td><code>&lt;原檔名&gt;.edit.md</code></td></tr>
</table>

<h4>兩個存檔按鈕</h4>
<ul>
  <li><b>存為 …&nbsp;.md（覆寫）</b>：蓋掉原檔，按下去會先跳確認框。</li>
  <li><b>存為 …&nbsp;.edit.md</b>：另存副本，原檔保留。這是比較安全的預設做法。</li>
</ul>

<h4>刪除</h4>
<p>左欄「最近產出」每一列右側有 <b>✕</b>，按下去（確認後）會把檔案<b>移到系統垃圾桶</b>，
不是永久刪除——誤刪可以從垃圾桶救回來。</p>

<h4>暫存資料夾</h4>
<p><code>work/</code> 放字幕、逐字稿、下載的音軌等中間檔，方便重跑與除錯，不會自動清空
（OCR 用的暫存圖片例外，用完就刪）。佔空間了可以直接清掉整個資料夾內容，下次轉檔會自動重建。</p>
`,
  },
  {
    id: "copy",
    t: "7. 複製到社群（粉專／貼文）",
    h: `
<p>中欄上方的「<b>複製</b>」鈕，複製出來的是<b>為社群平台整理過的純文字</b>，跟檔案內容不完全一樣：</p>
<ul>
  <li>Markdown 符號會轉成社群看得懂的排版：大標題變 <code>【標題】</code>、小標題變 <code>▪ 標題</code>、
      粗體星號去掉、清單符號變 <code>•</code>。</li>
  <li>表格會拆成條列（貼到 Facebook 的表格會變成一堆直線符號，所以改成「▪ 項目／欄名：值」）。</li>
  <li>大標題前面會多空一行，滑手機看比較好斷。</li>
  <li><b>來源放在最後面</b>：如果是 YouTube，最後一行就是純網址——貼文預覽才會顯示你的摘要文字，
      同時仍然會長出影片預覽卡片。非 YouTube 來源則標「來源：原始檔名」。</li>
</ul>
<div class="kpoint">中欄預覽刻意保留原始表格（給你自己看比較清楚），只有「複製」出去的版本才轉條列。</div>
`,
  },
  {
    id: "tech",
    t: "8. 技術棧：什麼在本機、什麼會送出去",
    h: `
<p>口徑照實講，不誇稱「完全不上傳」：</p>
<table class="mt">
  <tr><th>引擎</th><th>位置</th><th>做什麼</th></tr>
  <tr><td>markitdown</td><td><span class="badge local">本地</span></td><td>把各種文件格式轉成 Markdown</td></tr>
  <tr><td>tesseract</td><td><span class="badge local">本地</span></td><td>掃描件／圖片的 OCR 文字辨識（中文＋英文）</td></tr>
  <tr><td>mlx-whisper／whisper</td><td><span class="badge local">本地</span></td>
      <td>語音轉逐字稿。裝了 mlx-whisper 就走 Apple GPU，實測比 CPU 版快約 13 倍；
          <b>首次使用會從 Hugging Face 下載模型檔（約 1.5GB，只需一次）</b></td></tr>
  <tr><td>OpenCC</td><td><span class="badge local">本地</span></td><td>簡體轉繁體（台灣用字），確保產出不混進簡體</td></tr>
  <tr><td>yt-dlp</td><td><span class="badge hybrid">本地執行／連 YouTube</span></td>
      <td>下載公開影片的字幕或音軌。只下載，不上傳任何東西</td></tr>
  <tr><td>Claude／Codex</td><td><span class="badge cloud">雲端（你自己的訂閱）</span></td>
      <td>產生摘要、幫字幕加標點與翻譯</td></tr>
</table>

<h4>隱私界線講白</h4>
<ul>
  <li><b>檔案本體、聲音、影像</b>：全程留在這台電腦，不會被上傳到任何地方。</li>
  <li><b>文字</b>：只有在你按「產生摘要」，或請 AI 幫字幕加標點／翻譯時，那段文字會送到
      <b>你自己登入的</b> Claude 或 Codex 帳號處理。用的是你既有的訂閱，沒有額外 API 費用，
      也不經過任何第三方服務。</li>
  <li>不按摘要、不做逐字稿加標點的話（例如單純把 PDF 轉成 MD），<b>全程沒有任何文字離開電腦</b>。</li>
</ul>
`,
  },
  {
    id: "config",
    t: "9. 設定（config.json）",
    h: `
<p>專案根目錄的 <code>config.json</code> 可以調整行為，改完<b>要重啟 server</b> 才生效：</p>
<table class="mt">
  <tr><th>設定</th><th>可填</th><th>說明</th></tr>
  <tr><td><code>engine</code></td><td><code>claude</code>／<code>codex</code></td><td>用哪一家的 CLI 做摘要</td></tr>
  <tr><td><code>ai_model</code></td><td>如 <code>sonnet</code>、<code>haiku</code>，空字串＝訂閱預設</td>
      <td>摘要品質與額度的取捨。haiku 快又省但中文語感較弱，摘要建議至少 sonnet</td></tr>
  <tr><td><code>whisper_engine</code></td><td><code>auto</code>（預設）／<code>mlx</code>／<code>cpu</code></td>
      <td>auto＝有 mlx 就用 GPU、失敗自動退回 CPU</td></tr>
  <tr><td><code>sub_langs</code></td><td>語言代碼清單</td><td>YouTube 字幕的偏好順序</td></tr>
  <tr><td><code>ocr_threshold</code></td><td>數字</td>
      <td>判定「這是掃描件、該用 OCR」的文字量門檻（PDF 每頁字數／圖片字數）</td></tr>
</table>

<h4>重新整理 vs 重啟 server</h4>
<ul>
  <li><b>重新整理（⌘R）</b>：只重載網頁畫面。不會中斷正在跑的工作。</li>
  <li><b>重啟 server</b>：重載後端程式（改了設定或程式碼才需要）。
      <b>會中斷正在跑的轉錄</b>，做法是關掉終端機視窗再雙擊 <code>drop-to-md.command</code>。</li>
</ul>
`,
  },
  {
    id: "maintain",
    t: "10. 更新與疑難排解",
    h: `
<h4>markitdown 更新</h4>
<p>啟動時會自動檢查是否有新版（離線會靜默跳過）。有新版時左欄技術棧區塊會亮黃色徽章，
按「更新」即可；更新前會記下舊版本，出問題可以按「回滾」退回去。</p>

<h4>yt-dlp 更新</h4>
<p>YouTube 是常改版的網站，抓字幕失敗時介面會出現「yt-dlp 可能過舊，按此更新」按鈕。
這是最常需要更新的一個元件。</p>

<hr>
<h4>常見狀況</h4>

<p><b>按了轉換，畫面好像沒動靜？</b><br>
進度條會顯示實際進度，例如「Whisper 轉錄中 12:34 / 21:43（57%）」與已經過的時間。
數字有在跳就是正常的。長影片本來就需要時間。</p>

<p><b>同一支影片按了兩次會不會跑兩份？</b><br>
不會。同一個影片如果已經在處理中，第二次按會接回同一個工作。</p>

<p><b>產出裡出現簡體字？</b><br>
中國口音的影片，語音辨識常直接吐簡體。本機的 OpenCC 會自動轉成繁體，
如果還是看到簡體，請告知以便調整。</p>

<p><b>YouTube 抓字幕突然一直失敗？</b><br>
短時間內密集操作可能被 YouTube 暫時限流，隔一陣子會自然恢復。
若持續失敗，先試「更新 yt-dlp」。</p>

<p><b>轉錄太久想中止？</b><br>
關掉 server 的終端機視窗即可停止，已完成的部分不會存檔。</p>

<p><b>網頁打不開（連線被拒）？</b><br>
表示 server 沒在跑。雙擊 <code>drop-to-md.command</code> 重新啟動，
它會自動打開瀏覽器。那個終端機視窗要一直開著。</p>
`,
  },
];

const INSTALL_SECTIONS = [
  {
    id: "before",
    t: "開始之前",
    h: `
<p>下面的步驟<b>只需要做一次</b>，全部在「終端機」(Terminal) 裡執行
（Launchpad 搜「終端機」或「Terminal」就找得到）。裝好之後日常使用只要雙擊
<code>drop-to-md.command</code>，不用再碰終端機。</p>
<div class="kpoint">已經裝好了想確認狀態？跳到第 7 節的檢查腳本，它會逐項告訴你缺什麼。</div>
`,
  },
  {
    id: "download",
    t: "1. 下載 drop-to-md",
    h: `
<pre>git clone https://github.com/Habbo-Shibbo/drop-to-md ~/drop-to-md
cd ~/drop-to-md</pre>
<p>不熟 git 的話：到 GitHub 頁面按右上角綠色「Code」→「Download ZIP」，
解壓縮後在終端機 <code>cd</code> 進那個資料夾也一樣。</p>
`,
  },
  {
    id: "brew",
    t: "2. 裝 Homebrew 與各引擎",
    h: `
<p>還沒有 Homebrew 的話，到 <b>brew.sh</b> 照首頁指令貼一次。已經有就跳過。</p>
<p>接著裝五個引擎：</p>
<pre>brew install yt-dlp openai-whisper tesseract tesseract-lang poppler</pre>
<table class="mt">
  <tr><th>套件</th><th>做什麼</th></tr>
  <tr><td><code>yt-dlp</code></td><td>抓 YouTube 字幕／音軌</td></tr>
  <tr><td><code>openai-whisper</code></td><td>語音辨識（錄音／影片逐字稿）</td></tr>
  <tr><td><code>tesseract</code> + <code>tesseract-lang</code></td><td>本機 OCR，含中文語言包</td></tr>
  <tr><td><code>poppler</code></td><td>PDF 轉圖給 OCR 用</td></tr>
</table>
<p>裝完可以確認一下：</p>
<pre>yt-dlp --version
which whisper
tesseract --list-langs   # 應該看得到 chi_tra
pdftoppm -v</pre>
`,
  },
  {
    id: "markitdown",
    t: "3. 抓 markitdown 原始碼",
    h: `
<p>drop-to-md 不依賴系統 PATH 或 pipx，而是自帶一個 venv、從原始碼安裝
（pipx 上的版本常常太舊，跟新版 Python 不相容）：</p>
<pre>git clone https://github.com/microsoft/markitdown ~/markitdown</pre>
`,
  },
  {
    id: "venv",
    t: "4. 建立 venv 並安裝",
    h: `
<p>在 drop-to-md 專案資料夾裡執行：</p>
<pre>python3 -m venv venv
venv/bin/pip install 'youtube-transcript-api>=1.0.0'
venv/bin/pip install "$HOME/markitdown/packages/markitdown[pptx,docx,xlsx,xls,pdf,outlook,audio-transcription]"</pre>
<div class="kpoint"><b>第三行要用雙引號</b>。用單引號會讓 <code>$HOME</code> 不被展開，
pip 會報「File does not exist」。</div>
<p>先裝 <code>youtube-transcript-api</code> 是為了避開一個相依版本的解析問題，
兩行都跑完沒有紅字報錯即可。</p>
<p>驗證：</p>
<pre>venv/bin/markitdown --version</pre>
<p>看到版本號（例如 <code>markitdown 0.1.7</code>）就成功了。</p>
`,
  },
  {
    id: "mlx",
    t: "5. 裝 mlx-whisper（選配，強烈建議）",
    h: `
<p>只適用 Apple Silicon（M 系列晶片）的 Mac。沒有字幕的 YouTube 影片與本機錄音
要靠語音辨識，CPU 版很慢；這個走 Apple GPU，<b>實測快約 13 倍</b>
（3 分鐘音檔：184 秒 → 14 秒）。</p>
<pre>venv/bin/pip install mlx-whisper</pre>
<p>裝好後 app 會自動優先使用它，失敗才退回 CPU 版。不裝也能用，只是慢很多。</p>
<div class="kpoint">第一次實際轉錄時會從 Hugging Face 下載模型檔（約 1.5GB，只需一次），
那次會比較久，之後就快了。</div>
`,
  },
  {
    id: "ai",
    t: "6. 裝 AI CLI（摘要用）",
    h: `
<p>摘要與字幕加標點需要這個。兩家擇一或都裝。先裝 Node：</p>
<pre>brew install node</pre>
<p><b>Claude Code</b>（需要 Claude Pro 以上方案）：</p>
<pre>npm install -g @anthropic-ai/claude-code</pre>
<p><b>Codex</b>（ChatGPT 免費帳號即可用，付費方案額度較大）：</p>
<pre>npm install -g @openai/codex</pre>
<p>裝好後在終端機打 <code>claude</code> 或 <code>codex</code> 啟動一次，
會跳瀏覽器請你登入。用的是你既有的訂閱，<b>不用另外付 API 費用</b>。</p>
`,
  },
  {
    id: "check",
    t: "7. 驗證環境",
    h: `
<pre>./requirements-check.sh</pre>
<p>會逐項檢查並回報：</p>
<pre>[OK]   venv markitdown (markitdown 0.1.7)
[OK]   yt-dlp (2026.07.04)
[OK]   whisper
[OK]   tesseract
[OK]   tesseract chi_tra 語言包
[OK]   pdftoppm (poppler)
[OK]   headless AI CLI (claude/codex 至少其一)
[OK]   mlx-whisper（Apple GPU 加速，選配）</pre>
<p>全部 <code>[OK]</code> 就代表裝好了。有 <code>[FAIL]</code> 的話，
照那一行附的提示指令補裝，補完再跑一次。</p>
`,
  },
  {
    id: "launch",
    t: "8. 啟動與日常使用",
    h: `
<p>雙擊專案資料夾裡的 <code>drop-to-md.command</code>。
第一次可能會跳「無法驗證開發者」——右鍵點它 →「打開」一次就好，之後直接雙擊即可。</p>
<p>瀏覽器會自動打開 <code>http://127.0.0.1:8771</code>。</p>
<div class="kpoint">如果 8771 剛好被電腦上其他程式佔用，會自動改用 8772、8773…
以終端機視窗印出的網址為準（它會寫「drop-to-md 執行中 → …」那一行）。</div>
<div class="kpoint">會跳出一個終端機視窗，<b>那是 server，要一直開著</b>。
關掉它 app 就停了（網頁會變成連不上）。用完想關閉就關掉那個視窗。</div>
<p>server 只綁 <code>127.0.0.1</code>，不對外網開放。</p>
<h4>之後怎麼用？</h4>
<p>操作方式、參數意義、檔案存在哪、遇到問題怎麼辦，都寫在右上角的
<b>「使用手冊」</b>裡。</p>
`,
  },
];

const PAGES = {
  manual: { title: "drop-to-md 使用手冊", sections: MANUAL_SECTIONS },
  install: { title: "drop-to-md 安裝程序", sections: INSTALL_SECTIONS },
};

let currentPage = null;

function renderPage(key) {
  const page = PAGES[key];
  if (!page) return;
  document.getElementById("manual-title").textContent = page.title;
  document.getElementById("manual-nav").innerHTML = page.sections
    .map((s) => `<a href="#man-${s.id}" data-mid="${s.id}">${s.t}</a>`)
    .join("");
  document.getElementById("manual-body").innerHTML = page.sections
    .map((s) => `<section id="man-${s.id}"><h3>${s.t}</h3>${s.h}</section>`)
    .join("");
  addCopyButtons();
  currentPage = key;
}

// 每個指令區塊右上角加「複製」——指令要人家自己選取來複製太不友善
function addCopyButtons() {
  for (const pre of document.querySelectorAll("#manual-body pre")) {
    if (pre.parentElement.classList.contains("pre-wrap")) continue;
    const wrap = document.createElement("div");
    wrap.className = "pre-wrap";
    pre.parentNode.insertBefore(wrap, pre);
    wrap.appendChild(pre);

    const btn = document.createElement("button");
    btn.className = "pre-copy";
    btn.textContent = "複製";
    btn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(pre.textContent.trim());
        btn.textContent = "已複製 ✓";
        btn.classList.add("done");
      } catch (e) {
        // 剪貼簿權限被擋時的退路：直接把整段選起來，使用者按 ⌘C 就好
        const range = document.createRange();
        range.selectNodeContents(pre);
        const sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(range);
        btn.textContent = "已選取，按 ⌘C";
      }
      setTimeout(() => { btn.textContent = "複製"; btn.classList.remove("done"); }, 1800);
    });
    wrap.appendChild(btn);
  }
}

function openPage(key) {
  const ov = document.getElementById("manual");
  if (currentPage !== key) renderPage(key);
  // 顯示這台電腦上的真實絕對路徑，不要只寫 outputs/
  const pathEl = document.getElementById("manual-outputs-path");
  try {
    if (pathEl && STATE && STATE.outputsPath) pathEl.textContent = STATE.outputsPath;
  } catch (e) { /* STATE 還沒建立就維持預設文字 */ }
  ov.classList.add("open");
  document.getElementById("manual-body").scrollTop = 0;
}

function openManual() { openPage("manual"); }
function openInstall() { openPage("install"); }

function closeManual() {
  document.getElementById("manual").classList.remove("open");
}

// 目錄點擊：在內容區內捲動（不要讓整頁跳走）
document.addEventListener("DOMContentLoaded", () => {
  const nav = document.getElementById("manual-nav");
  if (nav) {
    nav.addEventListener("click", (e) => {
      const a = e.target.closest("a[data-mid]");
      if (!a) return;
      e.preventDefault();
      const el = document.getElementById("man-" + a.dataset.mid);
      if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }
  // 第一次開啟這個 app：自動打開使用手冊（取代原本的多步驟導覽對話框）
  if (localStorage.getItem(FIRST_RUN_KEY) !== "1") {
    setTimeout(() => { openManual(); localStorage.setItem(FIRST_RUN_KEY, "1"); }, 500);
  }
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeManual();
});
