// lib/manual.js — 使用手冊。內容直接注入 app 內的覆蓋層顯示，
// 不開新分頁、不另外給 .md 檔，使用者不用離開這個視窗。
// 觸發：header 的「使用手冊」按鈕 → openManual()；Esc 或右上角 ✕ 關閉。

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

function buildManual() {
  const nav = MANUAL_SECTIONS.map(
    (s) => `<a href="#man-${s.id}" data-mid="${s.id}">${s.t}</a>`
  ).join("");
  const body = MANUAL_SECTIONS.map(
    (s) => `<section id="man-${s.id}"><h3>${s.t}</h3>${s.h}</section>`
  ).join("");
  document.getElementById("manual-nav").innerHTML = nav;
  document.getElementById("manual-body").innerHTML = body;

  // 目錄點擊：在手冊內容區內捲動（不要讓整頁跳走）
  document.getElementById("manual-nav").addEventListener("click", (e) => {
    const a = e.target.closest("a[data-mid]");
    if (!a) return;
    e.preventDefault();
    const el = document.getElementById("man-" + a.dataset.mid);
    if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
  });
}

function openManual() {
  const ov = document.getElementById("manual");
  if (!ov.dataset.built) {
    buildManual();
    ov.dataset.built = "1";
  }
  // 顯示這台電腦上的真實絕對路徑，不要只寫 outputs/
  const pathEl = document.getElementById("manual-outputs-path");
  // STATE 是 inline script 的 const（不掛在 window 上），直接參照全域繫結
  try {
    if (pathEl && STATE && STATE.outputsPath) pathEl.textContent = STATE.outputsPath;
  } catch (e) { /* STATE 還沒建立就維持預設文字 */ }
  ov.classList.add("open");
  document.getElementById("manual-body").scrollTop = 0;
}

function closeManual() {
  document.getElementById("manual").classList.remove("open");
}

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeManual();
});
