// lib/diff.js — 紅綠 diff 引擎，從 talk-to-minutes/build_viewer.py:693-798 搬出。
// 純函式，無外部依賴；瀏覽器（<script>）與 Node（module.exports）都能用。
//
// 六個核心函式：
//   lcsOps(a, b, ka, kb)   — 最長共同子序列 → 逐行/逐字 op 陣列 [["=",x],["-",x],["+",x]...]
//   lcsLen(a, b)           — LCS 長度（供 simRatio 用）
//   simRatio(x, y)         — 兩字串相似度 0~1（2*LCS長度 / 總長度）
//   pairRow(oldL, newL)    — 兩行配對後的字元級 diff（含「數字開頭行」特例：只 diff 內容部分）
//   pairRun(dels, adds)    — 一段刪除行×一段新增行之間，用相似度動態規劃找最佳配對
//   charSegs(oldS, newS)   — 兩字串的字元級 diff segments
//   renderDiff(oldText, newText) — 組出最終 HTML（<del>/<ins>），新增函式，取代原本綁 DOM 的版本

const NUMLINE = /^(\d+[.).、]\s*)(.*?)(\s*)$/;

function normLine(s) {
  return String(s).replace(/\s+/g, "").toLowerCase();
}

function esc(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function lcsOps(a, b, ka, kb) {
  ka = ka || a;
  kb = kb || b;
  const n = a.length, m = b.length;
  const dp = Array.from({ length: n + 1 }, () => new Int32Array(m + 1));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      dp[i][j] = ka[i] === kb[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const ops = [];
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (ka[i] === kb[j]) { ops.push(["=", b[j]]); i++; j++; }
    else if (dp[i + 1][j] >= dp[i][j + 1]) { ops.push(["-", a[i]]); i++; }
    else { ops.push(["+", b[j]]); j++; }
  }
  while (i < n) { ops.push(["-", a[i]]); i++; }
  while (j < m) { ops.push(["+", b[j]]); j++; }
  return ops;
}

function lcsLen(a, b) {
  const n = a.length, m = b.length;
  if (!n || !m) return 0;
  let prev = new Int32Array(m + 1);
  for (let i = n - 1; i >= 0; i--) {
    const cur = new Int32Array(m + 1);
    for (let j = m - 1; j >= 0; j--) {
      cur[j] = a[i] === b[j] ? prev[j + 1] + 1 : Math.max(prev[j], cur[j + 1]);
    }
    prev = cur;
  }
  return prev[0];
}

function simRatio(x, y) {
  if (!x.length && !y.length) return 1;
  return (2 * lcsLen([...x], [...y])) / (x.length + y.length);
}

function charSegs(oldS, newS) {
  const ops = lcsOps([...oldS], [...newS]);
  const segs = [];
  for (const [t, c] of ops) {
    if (segs.length && segs[segs.length - 1].t === t) segs[segs.length - 1].s += c;
    else segs.push({ t: t, s: c });
  }
  return segs;
}

function pairRow(oldL, newL) {
  const mo = oldL.match(NUMLINE), mn = newL.match(NUMLINE);
  if (mo && mn) {
    const co = mo[3] || "", cn = mn[3] || "";
    const numPart = newL.slice(0, newL.length - cn.length);
    const segs = charSegs(co, cn);
    if (!segs.some((s) => s.t !== "=")) return [{ t: "=", s: newL }];
    return [{ t: "=", s: numPart }].concat(segs);
  }
  return charSegs(oldL, newL);
}

function pairRun(dels, adds) {
  const n = dels.length, m = adds.length, TH = 0.5;
  const S = dels.map((d) => adds.map((a) => simRatio(normLine(d), normLine(a))));
  const f = Array.from({ length: n + 1 }, () => new Float64Array(m + 1));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      let best = Math.max(f[i + 1][j], f[i][j + 1]);
      if (S[i][j] >= TH) best = Math.max(best, S[i][j] + f[i + 1][j + 1]);
      f[i][j] = best;
    }
  }
  const rows = [];
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (S[i][j] >= TH && Math.abs(f[i][j] - (S[i][j] + f[i + 1][j + 1])) < 1e-9) {
      rows.push(pairRow(dels[i], adds[j])); i++; j++;
    } else if (f[i + 1][j] >= f[i][j + 1]) { rows.push([{ t: "-", s: dels[i] }]); i++; }
    else { rows.push([{ t: "+", s: adds[j] }]); j++; }
  }
  while (i < n) { rows.push([{ t: "-", s: dels[i] }]); i++; }
  while (j < m) { rows.push([{ t: "+", s: adds[j] }]); j++; }
  return rows;
}

// renderDiff(oldText, newText) → { html, hunks }
// 與 build_viewer.py 版本不同：不直接綁 DOM，回傳 html 字串＋改動段落數，呼叫端自行塞進畫面。
function renderDiff(oldText, newText) {
  const a = String(oldText).split("\n"), b = String(newText).split("\n");
  const ops = lcsOps(a, b, a.map(normLine), b.map(normLine));
  const rows = [];
  let k = 0;
  while (k < ops.length) {
    if (ops[k][0] === "=") { rows.push([{ t: "=", s: ops[k][1] }]); k++; continue; }
    const dels = [], adds = [];
    while (k < ops.length && ops[k][0] === "-") { dels.push(ops[k][1]); k++; }
    while (k < ops.length && ops[k][0] === "+") { adds.push(ops[k][1]); k++; }
    for (const row of pairRun(dels, adds)) rows.push(row);
  }
  let html = "", hunks = 0, inHunk = false;
  for (const segs of rows) {
    const changed = segs.some((s) => s.t !== "=");
    if (changed && !inHunk) { hunks++; inHunk = true; }
    if (!changed) inHunk = false;
    const full = segs.filter((s) => s.t !== "-").map((s) => s.s).join("") || segs.map((s) => s.s).join("");
    let cls = "";
    if (/^# /.test(full)) cls = "dh1";
    else if (/^#{2,3} /.test(full)) cls = "dh2";
    const inner = segs
      .map((s) => {
        const e = esc(s.s);
        if (s.t === "-") return "<del>" + e + "</del>";
        if (s.t === "+") return "<ins>" + e + "</ins>";
        return e;
      })
      .join("");
    html += '<div class="' + cls + '">' + (inner || "&nbsp;") + "</div>";
  }
  return { html, hunks };
}

const diffApi = { lcsOps, lcsLen, simRatio, pairRow, pairRun, charSegs, renderDiff, normLine, esc };

if (typeof module !== "undefined" && module.exports) {
  module.exports = diffApi;
}
if (typeof window !== "undefined") {
  window.DropDiff = diffApi;
}
