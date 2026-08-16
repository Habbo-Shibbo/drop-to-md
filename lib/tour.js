// lib/tour.js — 首次使用導覽，機制搬自 talk-to-minutes/build_viewer.py:831-916
// （原生 <dialog>、步驟陣列、dots、prev/next）。localStorage key 改用 dropmd_tour。
//
// 用法：
//   <dialog id="tour"> ... 同 talk-to-minutes 結構 ... </dialog>
//   <script src="/lib/tour.js"></script>
// 頁面需提供以下 id 的元素：tour（dialog）、tour-title、tour-body、tdots、t-prev、t-next。
// 右上角「怎麼使用？」按鈕 onclick="openTour()" 即可重看。

const TOUR_KEY = "dropmd_tour";

const TOUR = [
  {
    t: "這是什麼？三欄怎麼用",
    h:
      '<p>drop-to-md 把「檔案／YouTube／錄音」變成你可以直接用的 Markdown。三欄分工：</p>' +
      '<div class="role"><b>左欄（操作）</b>：拖檔案、選檔案、貼 YouTube 網址、技術棧、摘要選項都在這裡。</div>' +
      '<div class="role"><b>中欄（預覽）</b>：轉出來的 Markdown 排版後長什麼樣子，唯讀。</div>' +
      '<div class="role"><b>右欄（編輯）</b>：可直接改文字，開「Trace 對照」能看到跟原文差在哪裡（紅刪除、綠新增），改完存檔。</div>' +
      '<div class="kpoint">全部在你自己的電腦上跑，網頁只是儀表板——server 只綁 127.0.0.1，不對外開放。</div>',
  },
  {
    t: "支援哪些檔案？三種丟法",
    h:
      '<p>支援 markitdown 涵蓋的常見格式：pdf／docx／pptx／xlsx．xls／csv／html／json／xml／txt／epub／' +
      'ipynb／zip／Outlook .msg／圖片（jpg/png…）；另外音檔（mp3/m4a/wav…）與影片檔（mp4/mov/webm…）' +
      '會走 Whisper 逐字稿管線；YouTube 網址則抓字幕做摘要或逐字稿。</p>' +
      '<div class="role"><b>拖放</b>：檔案直接拖進左欄的虛線框。</div>' +
      '<div class="role"><b>選檔案</b>：按「選檔案…」跳系統選檔視窗，可一次選多個。</div>' +
      '<div class="role"><b>YouTube</b>：貼網址按「轉換」——有字幕就直接用；完全沒字幕才會問你要不要改用 Whisper 語音轉錄（較慢）。</div>' +
      '<div class="kpoint">掃描版 PDF／純圖片會自動用本機 OCR（tesseract）辨識，辨識結果會標註「可能有誤」提醒覆核。</div>',
  },
  {
    t: "技術棧：誠實告訴你什麼在本機、什麼上雲",
    h:
      '<p>口徑照實講，不誇稱「完全不上傳」：</p>' +
      '<table style="width:100%; border-collapse:collapse; font-size:14.5px; margin:10px 0;">' +
      '<tr><td style="padding:5px 4px; border-bottom:1px solid #e3e0da;">markitdown（檔案轉檔）</td>' +
      '<td style="padding:5px 4px; border-bottom:1px solid #e3e0da; text-align:right;">本地</td></tr>' +
      '<tr><td style="padding:5px 4px; border-bottom:1px solid #e3e0da;">tesseract（OCR）</td>' +
      '<td style="padding:5px 4px; border-bottom:1px solid #e3e0da; text-align:right;">本地</td></tr>' +
      '<tr><td style="padding:5px 4px; border-bottom:1px solid #e3e0da;">mlx-whisper／whisper（逐字稿）</td>' +
      '<td style="padding:5px 4px; border-bottom:1px solid #e3e0da; text-align:right;">本地</td></tr>' +
      '<tr><td style="padding:5px 4px; border-bottom:1px solid #e3e0da;">OpenCC（簡轉繁）</td>' +
      '<td style="padding:5px 4px; border-bottom:1px solid #e3e0da; text-align:right;">本地</td></tr>' +
      '<tr><td style="padding:5px 4px; border-bottom:1px solid #e3e0da;">yt-dlp（YouTube 字幕／音軌）</td>' +
      '<td style="padding:5px 4px; border-bottom:1px solid #e3e0da; text-align:right;">本地執行／連 YouTube 下載</td></tr>' +
      '<tr><td style="padding:5px 4px;">Claude／Codex（摘要、加標點）</td>' +
      '<td style="padding:5px 4px; text-align:right;">雲端（你自己的訂閱）</td></tr>' +
      '</table>' +
      '<div class="kpoint">檔案本體與聲音／影像全程留在你的電腦，不會上傳。<b>只有</b>在你按「產生摘要」或' +
      '需要幫字幕加標點／簡轉繁時，那段「文字」才會送到你自己登入的 Claude 或 Codex（用你既有的訂閱，' +
      '沒有另外的 API 費用）。yt-dlp 會連上 YouTube 下載公開影片的字幕／音軌，這是唯一對外連線的步驟。</div>',
  },
  {
    t: "Summary 面板怎麼調",
    h:
      '<p>中欄有內容之後，左欄「摘要選項」面板會亮起：</p>' +
      '<div class="role"><b>長度</b>：滑桿，相對原文 20%～100%，即時顯示約略字數。</div>' +
      '<div class="role"><b>語氣</b>：正式／隨和／精簡俐落／說服．行銷／中立客觀，五選一。</div>' +
      '<div class="role"><b>讀者角色</b>：決策主管／技術實作者／業務．客戶溝通／財務．營運／完全外行／自訂…。</div>' +
      '<p>按「產生摘要」，結果會自動填進右欄編輯區——不會馬上落地存檔，你可以反覆調整參數重跑，' +
      '滿意再按存檔。</p>' +
      '<div class="kpoint"><b>注意</b>：YouTube 那顆「AI 摘要」鈕是固定格式，<b>不吃這個面板的設定</b>。' +
      '要客製長度／語氣／對象，請先按「可讀逐字稿」，等它出來後再用這個面板產生摘要。</div>',
  },
  {
    t: "編輯器與 Edit Trace",
    h:
      '<p>右欄可以直接修改轉出的 Markdown：</p>' +
      '<div class="role"><b>Trace 對照開</b>：左邊顯示原文（唯讀），右邊是你在改的 textarea，' +
      '下方即時渲染紅綠 diff——刪掉的字紅色刪除線，新增的字綠色。</div>' +
      '<div class="role"><b>Trace 對照關</b>：純 textarea 全寬編輯，不算 diff（長文件即時比對較慢，關掉更順手）。</div>' +
      '<div class="role"><b>存檔</b>：「存為 &lt;原檔名&gt;.md」會覆寫原始轉檔結果，這個有二次確認；' +
      '「存為 &lt;原檔名&gt;.edit.md」存成編輯後的副本，不會動到原始檔，不用確認。</div>' +
      '<div class="kpoint">所有產出存在專案的 <b>outputs/</b> 資料夾，存檔後會顯示完整路徑，' +
      '可直接按「開啟檔案」或「在 Finder 顯示」。左欄「最近產出」每列的 ✕ 會把檔案' +
      '<b>移到垃圾桶</b>（不是永久刪除，救得回來）。</div>',
  },
  {
    t: "詳細說明看「使用手冊」",
    h:
      '<p>這份導覽只是快速上手。想知道細節——每個參數的意思、檔案存在哪、命名規則、' +
      '技術棧與隱私界線、設定檔怎麼調、遇到問題怎麼辦——按右上角的 <b>「使用手冊」</b>，' +
      '會直接在這個視窗裡打開，不用另外開檔案。</p>' +
      '<p>安裝步驟（brew 裝各引擎、markitdown venv 建置、claude／codex CLI 登入）寫在專案的 ' +
      '<b>README.md</b>，第一次設定或環境壞了回去查它。</p>' +
      '<div class="kpoint">日常使用只要雙擊 <span style="font-family:ui-monospace,Menlo,monospace">drop-to-md.command</span> 就會啟動 server 並打開這個頁面，不用碰終端機。</div>' +
      '<p style="margin-top:10px;">隨時想重看這份導覽，按右上角「怎麼使用？」。</p>',
  },
];

let tstep = 0;

function showTour(i) {
  tstep = Math.max(0, Math.min(TOUR.length - 1, i));
  document.getElementById("tour-title").textContent = (tstep + 1) + " / " + TOUR.length + "　" + TOUR[tstep].t;
  document.getElementById("tour-body").innerHTML = TOUR[tstep].h;
  document.getElementById("tdots").innerHTML = TOUR.map((_, x) =>
    '<div class="tdot' + (x === tstep ? " on" : "") + '"></div>').join("");
  document.getElementById("t-prev").style.visibility = tstep === 0 ? "hidden" : "visible";
  document.getElementById("t-next").textContent = tstep === TOUR.length - 1 ? "開始使用" : "下一步";
}

function tourNext() {
  if (tstep >= TOUR.length - 1) { document.getElementById("tour").close(); return; }
  showTour(tstep + 1);
}

function tourPrev() {
  showTour(tstep - 1);
}

function openTour() {
  document.getElementById("tour").showModal();
  showTour(0);
}

document.addEventListener("DOMContentLoaded", () => {
  const dlg = document.getElementById("tour");
  if (!dlg) return;
  dlg.addEventListener("close", () => localStorage.setItem(TOUR_KEY, "1"));
  if (localStorage.getItem(TOUR_KEY) !== "1") openTour();
});
