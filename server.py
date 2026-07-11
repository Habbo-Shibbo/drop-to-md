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
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from converters.file_convert import convert_file, AUDIO_VIDEO_EXTS  # noqa: F401 (exts re-export)
from converters.youtube import probe as youtube_probe, convert as youtube_convert

ROOT = Path(__file__).resolve().parent
PORT = 8771
CONFIG_PATH = ROOT / "config.json"
UPLOADS_DIR = ROOT / "uploads"
OUTPUTS_DIR = ROOT / "outputs"
WORK_DIR = ROOT / "work"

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


def safe_stem(name):
    base = re.sub(r"[\\/:*?\"<>|]+", "", Path(name).stem).strip()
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


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if "json" in ctype or "html" in ctype else ""))
        self.send_header("Content-Length", str(len(data)))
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
            return self._send(200, {"ok": True, "config": load_config()})
        if path == "/api/pick-file":
            return self._send(200, {"paths": pick_file()})
        if path == "/api/outputs":
            items = []
            if OUTPUTS_DIR.exists():
                for p in sorted(OUTPUTS_DIR.glob("*.md"), key=lambda x: x.stat().st_mtime, reverse=True):
                    items.append({"name": p.name, "mtime": p.stat().st_mtime})
            return self._send(200, {"items": items})
        if path.startswith("/api/outputs/"):
            name = path[len("/api/outputs/"):]
            name = Path(name).name  # strip any path traversal
            fp = OUTPUTS_DIR / name
            if not fp.exists():
                return self._send(404, {"error": "not found"})
            return self._send(200, {"name": name, "content": fp.read_text(encoding="utf-8")})
        # --- Phase 3+ placeholders ---
        if path in ("/api/check-updates",):
            return self._send(501, {"error": "not implemented yet (Phase 7)"})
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
                return self._send(200, {"ok": True, "saved": out_path.name})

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
                if not url:
                    return self._send(400, {"error": "缺少 YouTube 網址"})
                cfg = load_config()
                result = youtube_convert(url, mode, WORK_DIR, OUTPUTS_DIR, cfg, use_whisper=use_whisper)
                return self._send(200, result)

            if path == "/api/update-ytdlp":
                proc = subprocess.run(["brew", "upgrade", "yt-dlp"], capture_output=True, text=True, timeout=180)
                ok = proc.returncode == 0
                return self._send(200 if ok else 500, {
                    "ok": ok,
                    "output": (proc.stdout or "") + (proc.stderr or ""),
                })

            # --- Phase 4+ placeholders ---
            if path in (
                "/api/audio/convert",
                "/api/summarize",
                "/api/update-markitdown",
            ):
                return self._send(501, {"error": "not implemented yet (later phase)"})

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
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}/"
    print(f"drop-to-md 執行中 → {url}")
    print("關閉：在這個視窗按 Ctrl+C")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\ndrop-to-md 已關閉。")


if __name__ == "__main__":
    main()
