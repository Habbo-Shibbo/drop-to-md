#!/usr/bin/env python3
"""drop-to-md — 本機伺服器：把各種檔案／YouTube／錄音變成 Markdown，全程在你的電腦上。

啟動：python3 server.py（會自動打開瀏覽器介面）
只綁 127.0.0.1，不對外開放。
"""
import json
import re
import subprocess
import sys
import threading
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, unquote

from converters.file_convert import convert_file, AUDIO_VIDEO_EXTS  # noqa: F401 (exts re-export)
from converters.youtube import probe as youtube_probe, convert as youtube_convert, video_id_from_url
from converters.audio import convert_audio_file
from converters.summarize import (run_prompt_to_file, fix_annotation_spacing,
                                   unverified_quotes)
from converters.phonetics import fill_phonetics, fill_table_phonetics, dict_loaded

TONE_INSTRUCTIONS = {
    "auto": "由你判斷：讀完來源後，採用最適合這份內容的語氣（新聞稿走中立、教學走親切、"
            "商業提案走精準）。不要為了套用某種風格而扭曲原意。",
    "formal": "正式（書面語，適合存檔）：用完整書面句子，避免口語詞，適合直接存檔或轉發。",
    "casual": "隨和（像跟同事聊天）：可以用「你」，語氣輕鬆自然，像口頭跟同事講重點。",
    "concise": "精簡俐落（最短句、多條列）：盡量用條列式，句子越短越好，零修飾詞。",
    "persuasive": "說服．行銷：強調價值主張與利益點，語氣要有畫面感、能打動人。",
    "neutral": "中立客觀（記者式）：只陳述事實與數據，不帶主觀評論，語氣中立。",
}

AUDIENCE_INSTRUCTIONS = {
    "auto": "由你判斷：依這份內容的性質，推測誰最可能需要讀它，並依那個讀者的關注點"
            "決定保留什麼、略過什麼、怎麼排序。不確定時就寫給一般讀者看。",
    "exec": "決策主管：只要結論、影響、建議行動，開頭第一句就講結論，細節放後面。",
    "tech": "技術實作者：關注方法、限制、實作上的坑，可以用術語。",
    "sales": "業務．客戶溝通：關注賣點與可以對客戶講的話術，避免內部術語。",
    "finance": "財務．營運：關注數字、成本效益、對營運的影響。",
    "layperson": "完全外行：用白話與生活化比喻解釋，遇到術語要隨手解釋一下是什麼意思。",
}

ROOT = Path(__file__).resolve().parent
PORT = 8771              # 預設埠；被佔用時往上找（見 main()）
PORT_FALLBACK_TRIES = 10  # 最多試 8771～8780
CONFIG_PATH = ROOT / "config.json"
UPLOADS_DIR = ROOT / "uploads"
OUTPUTS_DIR = ROOT / "outputs"
WORK_DIR = ROOT / "work"
MARKITDOWN_SRC = Path.home() / "markitdown"
VENV_PIP = ROOT / "venv" / "bin" / "pip"

DEFAULT_CONFIG = {
    "engine": "claude",          # claude | codex
    "ocr_threshold": {
        "pdf_chars_per_page": 50,
        "image_chars": 20,
    },
    "sub_langs": "zh-TW,zh-Hant,zh,zh-Hans,zh-CN,en",
}


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))  # deep copy
    if CONFIG_PATH.exists():
        try:
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
        except Exception:
            pass
    return cfg


def save_config(cfg):
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------- 背景 job 系統（Phase 10：長任務 async 化）----------
# 問題：Chrome 對長時間無回應的 fetch 會放棄（Failed to fetch），whisper 級任務（幾十分鐘）
# 必炸——任務其實在 server 跑完，只是頁面收不到。改法：長任務 endpoint 立即回 jobId，
# 工作丟背景 thread，前端每 3 秒輪詢 GET /api/job/<jobId>。
#
# job 表存記憶體 dict：server 重啟就沒了（可接受——長任務本來就該重新觸發，不做持久化
# 避免過度工程）。JOBS_BY_KEY 用來做同 key（同影片 id／同音檔路徑等）重複觸發防護：
# 已有 running job 就回同一個 jobId，不開新工作（2026-08-01 實測疊了兩個 whisper
# 程序白燒 CPU 166 分鐘，這裡就是修這個）。
JOBS_LOCK = threading.Lock()
JOBS = {}          # jobId -> {status:"running"|"done"|"error", phase, result, error, key}
JOBS_BY_KEY = {}    # dedup key -> jobId，只在該 job 還在跑（running）時存在


def start_job(key=None):
    """建立新 job；若同 key 已有 running job，回傳既有 jobId、不開新工作。回 (jobId, isNew)。"""
    with JOBS_LOCK:
        if key and key in JOBS_BY_KEY:
            existing_id = JOBS_BY_KEY[key]
            existing = JOBS.get(existing_id)
            if existing and existing["status"] == "running":
                return existing_id, False
        job_id = uuid.uuid4().hex[:12]
        JOBS[job_id] = {"status": "running", "phase": "準備中", "result": None, "error": None, "key": key}
        if key:
            JOBS_BY_KEY[key] = job_id
        return job_id, True


def set_job_phase(job_id, phase):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job:
            job["phase"] = phase


def finish_job(job_id, result):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            return
        job["status"] = "done"
        job["result"] = result
        job["phase"] = "完成"
        key = job.get("key")
        if key and JOBS_BY_KEY.get(key) == job_id:
            del JOBS_BY_KEY[key]


def fail_job(job_id, error_msg):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            return
        job["status"] = "error"
        job["error"] = error_msg
        job["phase"] = "錯誤"
        key = job.get("key")
        if key and JOBS_BY_KEY.get(key) == job_id:
            del JOBS_BY_KEY[key]


def trash_output(name: str) -> dict:
    """把 outputs/ 裡的單一檔案移到「垃圾桶」（不是直接消滅，誤刪救得回來）。

    路徑鎖在 outputs/ 內：resolve 後檢查父層，擋掉 ../ 之類的穿越。
    macOS 用 Finder 的 delete（進垃圾桶）；非 macOS 或 Finder 失敗則退回直接刪除。
    """
    outputs_resolved = OUTPUTS_DIR.resolve()
    target = (OUTPUTS_DIR / Path(name).name).resolve()
    if target.parent != outputs_resolved:
        raise ValueError("路徑必須在 outputs/ 目錄內")
    if not target.exists():
        raise FileNotFoundError(f"檔案不存在：{target.name}")

    if sys.platform == "darwin":
        script = f'tell application "Finder" to delete POSIX file "{target}"'
        proc = subprocess.run(["osascript", "-e", script],
                               capture_output=True, text=True, timeout=30)
        if proc.returncode == 0:
            return {"ok": True, "trashed": target.name, "method": "trash"}
    target.unlink()
    return {"ok": True, "trashed": target.name, "method": "delete"}


def pick_file():
    """跳系統原生檔案選擇器（可複選），回真實路徑陣列（Mac）。取消回空陣列。"""
    if sys.platform != "darwin":
        return []  # Windows/Linux 之後再補
    script = (
        'set fs to choose file with prompt "選擇檔案" with multiple selections allowed\n'
        'set outStr to ""\n'
        'repeat with f in fs\n'
        '  set outStr to outStr & POSIX path of f & linefeed\n'
        'end repeat\n'
        'return outStr'
    )
    proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    if proc.returncode != 0:
        return []
    return [line for line in proc.stdout.splitlines() if line.strip()]


def _git(args, timeout=20):
    """在 ~/markitdown 跑 git 指令，回 CompletedProcess；找不到目錄則丟 FileNotFoundError。"""
    if not MARKITDOWN_SRC.is_dir():
        raise FileNotFoundError(f"找不到 {MARKITDOWN_SRC}")
    return subprocess.run(
        ["git", "-C", str(MARKITDOWN_SRC)] + args,
        capture_output=True, text=True, timeout=timeout,
    )


def check_markitdown_updates():
    """git fetch 後比對 HEAD 與上游；離線／逾時／找不到目錄一律靜默回 behind:false。"""
    try:
        cur = _git(["rev-parse", "HEAD"], timeout=10)
        if cur.returncode != 0:
            return {"markitdownBehind": False, "currentHash": None}
        current_hash = cur.stdout.strip()

        fetch = _git(["fetch", "--quiet"], timeout=15)
        if fetch.returncode != 0:
            # 離線或網路異常：靜默跳過，不當錯誤
            return {"markitdownBehind": False, "currentHash": current_hash}

        branch = _git(["rev-parse", "--abbrev-ref", "HEAD"], timeout=10)
        branch_name = branch.stdout.strip() if branch.returncode == 0 else "HEAD"
        upstream = _git(["rev-parse", f"origin/{branch_name}"], timeout=10)
        if upstream.returncode != 0:
            return {"markitdownBehind": False, "currentHash": current_hash}
        upstream_hash = upstream.stdout.strip()

        behind = current_hash != upstream_hash
        return {"markitdownBehind": behind, "currentHash": current_hash, "upstreamHash": upstream_hash}
    except (FileNotFoundError, subprocess.TimeoutExpired, Exception):
        return {"markitdownBehind": False, "currentHash": None}


def reinstall_markitdown_venv():
    """把 venv 裡的 markitdown 從 ~/markitdown 原始碼重裝（pip install -e 風格的路徑安裝）。"""
    extra = "[pptx,docx,xlsx,xls,pdf,outlook,audio-transcription]"
    pkg_path = str(MARKITDOWN_SRC / "packages" / "markitdown") + extra
    proc = subprocess.run(
        [str(VENV_PIP), "install", "--upgrade", pkg_path],
        capture_output=True, text=True, timeout=300,
    )
    return proc.returncode == 0, (proc.stdout or "") + (proc.stderr or "")


def update_markitdown(rollback_to=None):
    """更新前記舊 hash；git pull（或 checkout <hash> 回滾）＋ venv 重裝。"""
    cur = _git(["rev-parse", "HEAD"], timeout=10)
    old_hash = cur.stdout.strip() if cur.returncode == 0 else None

    if rollback_to:
        co = _git(["checkout", rollback_to], timeout=20)
        if co.returncode != 0:
            raise RuntimeError(f"git checkout 失敗：{co.stderr}")
    else:
        # 回滾後 HEAD 是 detached（checkout <hash>），直接 pull 會死在
        # 「not currently on a branch」——先回主分支再拉
        head = _git(["symbolic-ref", "--quiet", "HEAD"], timeout=10)
        if head.returncode != 0:
            branch = _git(["rev-parse", "--abbrev-ref", "origin/HEAD"], timeout=10)
            default = branch.stdout.strip().split("/")[-1] if branch.returncode == 0 else "main"
            co = _git(["checkout", default], timeout=20)
            if co.returncode != 0:
                raise RuntimeError(f"git checkout {default} 失敗：{co.stderr}")
        pull = _git(["pull", "--ff-only"], timeout=30)
        if pull.returncode != 0:
            raise RuntimeError(f"git pull 失敗：{pull.stderr}")

    ok, log = reinstall_markitdown_venv()
    if not ok:
        raise RuntimeError(f"venv 重裝失敗：{log[-2000:]}")

    new_cur = _git(["rev-parse", "HEAD"], timeout=10)
    new_hash = new_cur.stdout.strip() if new_cur.returncode == 0 else None
    return {"ok": True, "oldHash": old_hash, "newHash": new_hash}


def safe_stem(name):
    """清掉檔名不安全字元，不用 Path().stem（會在第一個句點截斷，對
    <名>.transcript 或 <名>-summary-40pct 這類含句點/連字號的檔名會誤砍)。"""
    base = re.sub(r"[\\/:*?\"<>|]+", "", str(name)).strip()
    return base or "untitled"


def parse_multipart(body: bytes, boundary: str):
    """極簡 multipart/form-data 解析，只抓第一個 file part。回 (filename, content_bytes) 或 None。"""
    boundary_bytes = ("--" + boundary).encode()
    parts = body.split(boundary_bytes)
    for part in parts:
        part = part.strip(b"\r\n")
        if not part or part == b"--":
            continue
        if b"\r\n\r\n" not in part:
            continue
        header_blob, content = part.split(b"\r\n\r\n", 1)
        headers = header_blob.decode(errors="replace")
        m = re.search(r'filename="([^"]*)"', headers)
        if not m:
            continue
        filename = m.group(1)
        if not filename:
            continue
        # trailing boundary marker leaves a trailing \r\n before next boundary
        if content.endswith(b"\r\n"):
            content = content[:-2]
        return filename, content
    return None


def source_en_line(source_md: str) -> str:
    """翻譯稿的外語原文側錄（work/<stem>.source.txt），有就一起讀。

    沒有側錄時回空字串，prompt 會退回「只標有把握的字」那條規則。
    側錄放 work/ 不放 outputs/，使用者的檔案清單不會因此變多。
    """
    stem = Path(source_md).stem
    side = WORK_DIR / f"{stem}.source.txt"
    if not side.is_file():
        return ""
    return ("1b. 這份是翻譯稿，外語原稿在這裡，也用 Read 讀進來對照："
            f"{side.relative_to(ROOT)}")


def detect_transcript_form(source_md: str, text: str) -> str:
    """判斷這份逐字稿是哪一種形式，交給標註 prompt 決定標法。

    讓程式判斷而不是叫 AI 自己看：檔名與表頭是產生時就寫死的事實，
    比模型臆測可靠。三種形式的標註方式完全不同（英文在括號外／括號內／只標英文行）。
    """
    name = source_md or ""
    head = (text or "")[:400]
    if "-中英對照" in name or "對照" in head.split("\n")[0]:
        return "一段原文、一段中文的對照稿。"
    if "-translated" in name or "本逐字稿為 AI 翻譯" in head:
        return "全中文逐字稿（原文是外語，已由 AI 翻譯成中文）。"
    letters = sum(c.isascii() and c.isalpha() for c in (text or ""))
    cjk = sum("\u4e00" <= c <= "\u9fff" for c in (text or ""))
    if cjk > letters:
        return "全中文逐字稿（來源本身就是中文，不是翻譯）。"
    return "全英文逐字稿。"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if "json" in ctype or "html" in ctype else ""))
        self.send_header("Content-Length", str(len(data)))
        # 不給快取：前端改版後使用者的分頁若沿用舊的 index.html，看到的按鈕與
        # 說明會跟後端對不上（2026-12-14 使用者截圖就是 12/02 以前的舊介面）。
        self.send_header("Cache-Control", "no-store, must-revalidate")
        self.end_headers()
        try:
            self.wfile.write(data)
        except BrokenPipeError:
            pass

    def _body_json(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def _body_raw(self):
        n = int(self.headers.get("Content-Length", 0))
        return self.rfile.read(n)

    # ---------- GET ----------
    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            html = ROOT / "app" / "index.html"
            if html.exists():
                return self._send(200, html.read_bytes(), "text/html")
            return self._send(200, b"<h1>app/index.html not found</h1>", "text/html")
        if path.startswith("/lib/"):
            return self._serve_static(path, ROOT)
        if path == "/api/ping":
            return self._send(200, {"ok": True, "app": "drop-to-md"})
        if path == "/api/config":
            # 附帶目前語音引擎：前端用它算 whisper 預估時間（GPU 與 CPU 差約 13 倍）
            from converters.audio import mlx_available
            cfg = load_config()
            pref = cfg.get("whisper_engine", "auto")
            engine = "mlx" if (pref in ("auto", "mlx") and mlx_available()) else "cpu"
            return self._send(200, {"ok": True, "config": cfg, "whisperEngine": engine,
                                     "outputsPath": str(OUTPUTS_DIR)})
        if path == "/api/pick-file":
            return self._send(200, {"paths": pick_file()})
        if path == "/api/outputs":
            items = []
            if OUTPUTS_DIR.exists():
                for p in sorted(OUTPUTS_DIR.glob("*.md"), key=lambda x: x.stat().st_mtime, reverse=True):
                    items.append({"name": p.name, "mtime": p.stat().st_mtime})
            return self._send(200, {"items": items})
        if path.startswith("/api/outputs/"):
            name = unquote(path[len("/api/outputs/"):])  # 中文檔名經 encodeURIComponent 而來
            name = Path(name).name  # strip any path traversal
            fp = OUTPUTS_DIR / name
            if not fp.exists():
                return self._send(404, {"error": "not found"})
            return self._send(200, {"name": name, "content": fp.read_text(encoding="utf-8")})
        if path == "/api/check-updates":
            return self._send(200, check_markitdown_updates())
        if path.startswith("/api/job/"):
            job_id = path[len("/api/job/"):]
            with JOBS_LOCK:
                job = JOBS.get(job_id)
                if not job:
                    return self._send(404, {"error": "job not found"})
                resp = {"status": job["status"], "phase": job.get("phase", "")}
                if job["status"] == "done":
                    resp["result"] = job["result"]
                elif job["status"] == "error":
                    resp["error"] = job["error"]
            return self._send(200, resp)
        return self._send(404, {"error": "not found"})

    def _serve_static(self, path, root):
        fp = (root / path.lstrip("/")).resolve()
        if root not in fp.parents and fp != root:
            return self._send(403, {"error": "forbidden"})
        if not fp.exists() or not fp.is_file():
            return self._send(404, {"error": "not found"})
        ctype = "text/javascript" if fp.suffix == ".js" else "text/css" if fp.suffix == ".css" else "application/octet-stream"
        return self._send(200, fp.read_bytes(), ctype)

    # ---------- POST ----------
    def do_POST(self):
        path = urlparse(self.path).path
        try:
            if path == "/api/config":
                cfg = load_config()
                cfg.update(self._body_json())
                save_config(cfg)
                return self._send(200, {"ok": True, "config": cfg})

            if path == "/api/upload":
                return self._handle_upload()

            if path == "/api/convert-file":
                b = self._body_json()
                src = Path(b["path"]).expanduser()
                if not src.is_file():
                    return self._send(400, {"error": f"找不到檔案：{src}"})
                cfg = load_config()
                result = convert_file(src, OUTPUTS_DIR, WORK_DIR, cfg)
                return self._send(200, result)

            if path == "/api/save":
                b = self._body_json()
                filename = safe_stem(b["filename"])
                variant = b.get("variant", "main")
                suffix = ".edit.md" if variant == "edit" else ".md"
                out_path = OUTPUTS_DIR / f"{filename}{suffix}"
                OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
                out_path.write_text(b.get("content", ""), encoding="utf-8")
                return self._send(200, {
                    "ok": True,
                    "saved": out_path.name,
                    "path": f"outputs/{out_path.name}",
                })

            if path == "/api/youtube/probe":
                b = self._body_json()
                url = (b.get("url") or "").strip()
                if not url:
                    return self._send(400, {"error": "缺少 YouTube 網址"})
                cfg = load_config()
                try:
                    result = youtube_probe(url, WORK_DIR, cfg)
                except subprocess.TimeoutExpired:
                    return self._send(504, {"error": "抓取字幕逾時，yt-dlp 可能過舊或網路異常"})
                return self._send(200, result)

            if path == "/api/youtube/convert":
                b = self._body_json()
                url = (b.get("url") or "").strip()
                mode = b.get("mode", "summary")
                use_whisper = bool(b.get("useWhisper"))
                subtitle_mode = b.get("subtitleMode") or "original"
                # 使用者在對話框選的語言；預設 auto（能自動判斷就不該來煩使用者）。
                # 選了中文也只是「主要語言」的提示，夾雜的英文仍會照實轉錄。
                whisper_lang = b.get("whisperLang") or "auto"
                # 只處理影片的某一段：字幕路徑篩 cue、Whisper 路徑先剪音檔
                start_sec = float(b.get("startSec") or 0)
                end_sec = float(b.get("endSec") or 0)
                if not url:
                    return self._send(400, {"error": "缺少 YouTube 網址"})
                cfg = load_config()
                vid = video_id_from_url(url)
                # dedup key 含 mode／useWhisper／subtitleMode：同一支影片＋同一組參數的
                # 重複觸發（例如連點兩下）回同一個 jobId，不開新工作／不重跑 whisper
                key = f"youtube:{vid}:{mode}:{use_whisper}:{subtitle_mode}:{whisper_lang}:{start_sec}:{end_sec}"
                job_id, is_new = start_job(key)
                if is_new:
                    def _worker(job_id=job_id, url=url, mode=mode, use_whisper=use_whisper,
                                subtitle_mode=subtitle_mode, cfg=cfg,
                                whisper_lang=whisper_lang,
                                start_sec=start_sec, end_sec=end_sec):
                        try:
                            result = youtube_convert(
                                url, mode, WORK_DIR, OUTPUTS_DIR, cfg,
                                use_whisper=use_whisper, subtitle_mode=subtitle_mode,
                                whisper_lang=whisper_lang,
                                start_sec=start_sec, end_sec=end_sec,
                                phase_cb=lambda p: set_job_phase(job_id, p),
                            )
                            finish_job(job_id, result)
                        except Exception as e:
                            fail_job(job_id, str(e))
                    threading.Thread(target=_worker, daemon=True).start()
                return self._send(200, {"jobId": job_id})

            if path == "/api/update-ytdlp":
                # 先比對版本：已經是最新就不要讓使用者空等一輪 brew
                # （2026-10-08 實測：yt-dlp 已是最新，更新鈕仍跑了 180 秒才逾時）
                cur = ""
                try:
                    v = subprocess.run(["yt-dlp", "--version"], capture_output=True,
                                        text=True, timeout=30)
                    cur = (v.stdout or "").strip()
                except Exception:
                    pass
                latest = ""
                try:
                    info = subprocess.run(["brew", "info", "--json=v2", "yt-dlp"],
                                           capture_output=True, text=True, timeout=120)
                    if info.returncode == 0:
                        data = json.loads(info.stdout)["formulae"][0]
                        latest = data["versions"]["stable"]
                except Exception:
                    pass

                def _norm(x):
                    return ".".join(str(int(p)) for p in x.split(".") if p.isdigit())

                if cur and latest and _norm(cur) == _norm(latest):
                    return self._send(200, {
                        "ok": True, "alreadyLatest": True, "version": cur,
                        "message": f"yt-dlp 已經是最新版（{cur}），問題不在這裡。",
                    })

                # brew 可能要更新索引、下載套件，180 秒常常不夠
                try:
                    proc = subprocess.run(["brew", "upgrade", "yt-dlp"],
                                           capture_output=True, text=True, timeout=900)
                except subprocess.TimeoutExpired:
                    return self._send(500, {
                        "ok": False,
                        "error": "brew 更新超過 15 分鐘仍未完成。請在終端機自己跑一次："
                                 "brew upgrade yt-dlp",
                    })
                ok = proc.returncode == 0
                return self._send(200 if ok else 500, {
                    "ok": ok,
                    "output": (proc.stdout or "") + (proc.stderr or ""),
                })

            if path == "/api/audio/convert":
                b = self._body_json()
                src = Path(b["path"]).expanduser()
                if not src.is_file():
                    return self._send(400, {"error": f"找不到檔案：{src}"})
                cfg = load_config()
                # dedup key＝解析後的絕對路徑：同一音檔重複觸發回同一個 jobId
                key = f"audio:{src.resolve()}"
                job_id, is_new = start_job(key)
                if is_new:
                    def _worker(job_id=job_id, src=src, cfg=cfg):
                        try:
                            result = convert_audio_file(
                                src, OUTPUTS_DIR, WORK_DIR, cfg,
                                phase_cb=lambda p: set_job_phase(job_id, p),
                            )
                            finish_job(job_id, result)
                        except Exception as e:
                            fail_job(job_id, str(e))
                    threading.Thread(target=_worker, daemon=True).start()
                return self._send(200, {"jobId": job_id})

            if path == "/api/summarize":
                b = self._body_json()
                source_md = (b.get("sourceMd") or "").strip()
                if not source_md:
                    return self._send(400, {"error": "缺少 sourceMd（來源檔名）"})
                length_pct = int(b.get("lengthPct") or 40)
                tone_key = b.get("tone") or "auto"
                audience_key = b.get("audience") or "auto"
                tone_custom = (b.get("toneCustom") or "").strip()
                audience_custom = (b.get("audienceCustom") or "").strip()

                src_path = OUTPUTS_DIR / Path(source_md).name
                if not src_path.is_file():
                    return self._send(400, {"error": f"找不到來源檔：{source_md}"})
                source_text = src_path.read_text(encoding="utf-8")
                source_char_count = len(re.sub(r"\s", "", source_text))
                target_char_count = max(1, round(source_char_count * length_pct / 100))

                if tone_key == "custom" and tone_custom:
                    tone_instruction = tone_custom
                else:
                    tone_instruction = TONE_INSTRUCTIONS.get(tone_key, TONE_INSTRUCTIONS["auto"])
                if audience_key == "custom" and audience_custom:
                    audience_instruction = audience_custom
                else:
                    audience_instruction = AUDIENCE_INSTRUCTIONS.get(audience_key, AUDIENCE_INSTRUCTIONS["auto"])

                cfg = load_config()
                # dedup key：同一份來源＋同一組摘要參數重複觸發（例如連點「產生摘要」）
                # 回同一個 jobId
                key = f"summarize:{source_md}:{length_pct}:{tone_key}:{tone_custom}:{audience_key}:{audience_custom}"
                job_id, is_new = start_job(key)
                if is_new:
                    WORK_DIR.mkdir(parents=True, exist_ok=True)
                    # 檔名含 jobId：避免併發的多個摘要 job 互搶同一份 work/ 暫存檔
                    # （改 async 前是固定檔名 summarize-input.txt，只有一個 job 在跑時沒事，
                    # 但 async 化後使用者可能同時觸發不同來源的摘要，固定檔名會互相覆寫）
                    input_path = WORK_DIR / f"summarize-input-{job_id}.txt"
                    input_path.write_text(source_text, encoding="utf-8")
                    output_rel = f"work/summarize-output-{job_id}.md"

                    def _worker(job_id=job_id, input_path=input_path, output_rel=output_rel, cfg=cfg):
                        try:
                            params = {
                                "source_path": str(input_path.relative_to(ROOT)),
                                "source_char_count": source_char_count,
                                "length_pct": length_pct,
                                "target_char_count": target_char_count,
                                "tone_instruction": tone_instruction,
                                "audience_instruction": audience_instruction,
                                "output_path": output_rel,
                            }
                            content = run_prompt_to_file(
                                "general_summary.txt", params, output_rel, cfg, source_char_count,
                                phase_cb=lambda p: set_job_phase(job_id, p),
                            )
                            # 摘要直接落地到 outputs/，與轉檔／逐字稿一致。
                            # 先前只回傳內容不存檔，使用者以為東西不見了（2026-08-17 回饋）。
                            stem = safe_stem(source_md[:-3] if source_md.endswith(".md") else source_md)
                            out_name = f"{stem}-summary-{length_pct}pct.md"
                            (OUTPUTS_DIR / out_name).write_text(content, encoding="utf-8")
                            finish_job(job_id, {"content": content, "outputMd": out_name})
                        except Exception as e:
                            fail_job(job_id, str(e))
                    threading.Thread(target=_worker, daemon=True).start()
                return self._send(200, {"jobId": job_id})

            if path == "/api/vocab":
                b = self._body_json()
                source_md = (b.get("sourceMd") or "").strip()
                if not source_md:
                    return self._send(400, {"error": "缺少 sourceMd（來源檔名）"})
                src_path = OUTPUTS_DIR / Path(source_md).name
                if not src_path.is_file():
                    return self._send(400, {"error": f"找不到來源檔：{source_md}"})
                source_text = src_path.read_text(encoding="utf-8")
                source_char_count = len(re.sub(r"\s", "", source_text))
                level = (b.get("level") or "C1").upper()
                if level not in ("B1", "B2", "C1"):
                    level = "C1"

                cfg = load_config()
                key = f"vocab:{source_md}:{level}"
                job_id, is_new = start_job(key)
                if not is_new:
                    return self._send(200, {"jobId": job_id})

                WORK_DIR.mkdir(parents=True, exist_ok=True)
                input_path = WORK_DIR / f"vocab-input-{job_id}.txt"
                input_path.write_text(source_text, encoding="utf-8")
                output_rel = f"work/vocab-output-{job_id}.md"

                def _worker(job_id=job_id, input_path=input_path, output_rel=output_rel,
                            cfg=cfg, source_md=source_md, source_char_count=source_char_count,
                            level=level):
                    try:
                        params = {
                            "source_path": str(input_path.relative_to(ROOT)),
                            "output_path": output_rel,
                            "form_label": detect_transcript_form(source_md, source_text),
                            "source_en_line": source_en_line(source_md),
                            "level": level,
                        }
                        content = run_prompt_to_file(
                            "vocab_extract.txt", params, output_rel, cfg, source_char_count,
                            phase_cb=lambda p: set_job_phase(job_id, p),
                        )
                        content = fill_phonetics(fix_annotation_spacing(content))
                        if not dict_loaded():
                            # 守門失效時要說出來。2026-12-14 踩過一次靜默退回，
                            # 產出看起來正常但音標全是 AI 推測的。
                            content = content.replace(
                                "## 逐字稿",
                                "> ⚠️ 發音字典未載入，音標為 AI 推測、未經字典校正。\n\n## 逐字稿", 1)
                        stem = safe_stem(source_md[:-3] if source_md.endswith(".md") else source_md)
                        out_name = f"{stem}-annotated-{level}.md"
                        (OUTPUTS_DIR / out_name).write_text(content, encoding="utf-8")
                        finish_job(job_id, {"content": content, "outputMd": out_name})
                    except Exception as e:
                        fail_job(job_id, str(e))
                threading.Thread(target=_worker, daemon=True).start()
                return self._send(200, {"jobId": job_id})

            if path == "/api/vocab-list":
                b = self._body_json()
                source_md = (b.get("sourceMd") or "").strip()
                level = (b.get("level") or "B2").upper()
                if level not in ("B1", "B2", "C1"):
                    level = "B2"
                if not source_md:
                    return self._send(400, {"error": "缺少 sourceMd（來源檔名）"})
                src_path = OUTPUTS_DIR / Path(source_md).name
                if not src_path.is_file():
                    return self._send(400, {"error": f"找不到來源檔：{source_md}"})
                source_text = src_path.read_text(encoding="utf-8")
                source_char_count = len(re.sub(r"\s", "", source_text))

                cfg = load_config()
                job_id, is_new = start_job(f"vocablist:{source_md}:{level}")
                if not is_new:
                    return self._send(200, {"jobId": job_id})

                WORK_DIR.mkdir(parents=True, exist_ok=True)
                input_path = WORK_DIR / f"vocablist-input-{job_id}.txt"
                input_path.write_text(source_text, encoding="utf-8")
                output_rel = f"work/vocablist-output-{job_id}.md"

                def _worker(job_id=job_id, input_path=input_path, output_rel=output_rel,
                            cfg=cfg, source_md=source_md, source_text=source_text,
                            source_char_count=source_char_count, level=level):
                    try:
                        params = {
                            "source_path": str(input_path.relative_to(ROOT)),
                            "output_path": output_rel,
                            "level": level,
                            "form_label": detect_transcript_form(source_md, source_text),
                        }
                        content = run_prompt_to_file(
                            "vocab_list.txt", params, output_rel, cfg, source_char_count,
                            phase_cb=lambda p: set_job_phase(job_id, p),
                        )
                        content = fill_table_phonetics(content)
                        notes = []
                        if not dict_loaded():
                            notes.append("⚠️ 發音字典未載入，音標為 AI 推測、未經字典校正。")
                        bad = unverified_quotes(content, source_text)
                        if bad:
                            listed = "；".join(f"{w}（{q[:40]}…）" for w, q in bad[:5])
                            more = f" 等 {len(bad)} 句" if len(bad) > 5 else ""
                            notes.append("⚠️ 這幾列的例句在原文裡找不到一模一樣的句子，"
                                         f"可能被 AI 改寫過：{listed}{more}。")
                        if notes:
                            content += "\n\n" + "\n>\n".join("> " + n for n in notes) + "\n"
                        stem = safe_stem(source_md[:-3] if source_md.endswith(".md") else source_md)
                        out_name = f"{stem}-wordlist-{level}.md"
                        (OUTPUTS_DIR / out_name).write_text(content, encoding="utf-8")
                        finish_job(job_id, {"content": content, "outputMd": out_name})
                    except Exception as e:
                        fail_job(job_id, str(e))
                threading.Thread(target=_worker, daemon=True).start()
                return self._send(200, {"jobId": job_id})

            if path == "/api/update-markitdown":
                b = self._body_json()
                rollback_to = (b.get("rollbackTo") or "").strip() or None
                result = update_markitdown(rollback_to=rollback_to)
                return self._send(200, result)

            if path == "/api/delete-output":
                b = self._body_json()
                name = (b.get("name") or "").strip()
                if not name:
                    return self._send(400, {"error": "缺少 name"})
                try:
                    return self._send(200, trash_output(name))
                except ValueError as e:
                    return self._send(403, {"error": str(e)})
                except FileNotFoundError as e:
                    return self._send(404, {"error": str(e)})

            if path == "/api/reveal":
                b = self._body_json()
                raw_path = (b.get("path") or "").strip()
                mode = b.get("mode", "reveal")
                if not raw_path:
                    return self._send(400, {"error": "缺少 path"})
                if mode not in ("open", "reveal"):
                    return self._send(400, {"error": "mode 必須是 open 或 reveal"})
                outputs_resolved = OUTPUTS_DIR.resolve()
                target = Path(raw_path).expanduser()
                if not target.is_absolute():
                    target = OUTPUTS_DIR / target
                target = target.resolve()
                if outputs_resolved != target and outputs_resolved not in target.parents:
                    return self._send(403, {"error": "路徑必須在 outputs/ 目錄內"})
                if not target.exists():
                    return self._send(404, {"error": f"檔案不存在：{target}"})
                cmd = ["open", "-R", str(target)] if mode == "reveal" else ["open", str(target)]
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
                if proc.returncode != 0:
                    return self._send(500, {"error": proc.stderr or "open 指令失敗"})
                return self._send(200, {"ok": True})

            return self._send(404, {"error": "not found"})
        except Exception as e:
            return self._send(500, {"error": str(e)})

    def _handle_upload(self):
        ctype = self.headers.get("Content-Type", "")
        m = re.search(r'boundary=([^;]+)', ctype)
        if "multipart/form-data" not in ctype or not m:
            return self._send(400, {"error": "expected multipart/form-data"})
        boundary = m.group(1).strip('"')
        body = self._body_raw()
        parsed = parse_multipart(body, boundary)
        if not parsed:
            return self._send(400, {"error": "no file part found"})
        filename, content = parsed
        UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        safe_name = re.sub(r"[\\/:*?\"<>|]+", "", Path(filename).name) or "upload.bin"
        dest = UPLOADS_DIR / safe_name
        # avoid clobbering existing files with same name
        if dest.exists():
            stem, suf = Path(safe_name).stem, Path(safe_name).suffix
            i = 1
            while dest.exists():
                dest = UPLOADS_DIR / f"{stem}-{i}{suf}"
                i += 1
        dest.write_bytes(content)
        return self._send(200, {"ok": True, "path": str(dest), "name": dest.name})


def main():
    if not CONFIG_PATH.exists():
        save_config(DEFAULT_CONFIG)
    for d in (UPLOADS_DIR, OUTPUTS_DIR, WORK_DIR):
        d.mkdir(parents=True, exist_ok=True)
    # 埠號自動避讓：8771 若被其他程式（或沒關乾淨的舊 server）佔用，往上找可用的，
    # 使用者不用改設定也不會看到一堆紅字。實際網址以下面印出的為準。
    srv = None
    for candidate in range(PORT, PORT + PORT_FALLBACK_TRIES):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", candidate), Handler)
            break
        except OSError as e:
            if e.errno not in (48, 98):  # 48=macOS EADDRINUSE, 98=Linux
                raise
            print(f"（埠 {candidate} 被佔用，改試 {candidate + 1}）")
    if srv is None:
        print(f"啟動失敗：{PORT}～{PORT + PORT_FALLBACK_TRIES - 1} 都被佔用。")
        print("請先關掉其他佔用這些埠的程式，或重開機後再試。")
        sys.exit(1)

    actual_port = srv.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/"
    print(f"drop-to-md 執行中 → {url}")
    if actual_port != PORT:
        print(f"（預設的 {PORT} 被佔用，這次改用 {actual_port}）")
    print("關閉：在這個視窗按 Ctrl+C")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\ndrop-to-md 已關閉。")


if __name__ == "__main__":
    main()
