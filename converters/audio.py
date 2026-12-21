"""功能 D（錄音檔／本地影片→逐字稿）的共用底座＋YouTube whisper fallback 共用。

whisper（`--model turbo`）產生 txt＋srt，
srt 拿時間戳 → segment.py 純規則合併句子、每約 200 字插 [MM:SS]。
whisper 自帶標點，這條路徑不經 AI。
"""
import re
import subprocess
from pathlib import Path

from converters.segment import parse_srt, segment_with_timestamps

ROOT = Path(__file__).resolve().parent.parent


def _run(cmd, timeout, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)


def download_audio_mp3(url: str, work_dir: Path, vid: str, timeout: int = 1800,
                       start_sec: float = 0, end_sec: float = 0):
    """yt-dlp -x --audio-format mp3 下載音軌（給 YouTube 無字幕 whisper fallback 用）。

    指定範圍時用 --download-sections 只抓那一段。原本是整支下載完再用 ffmpeg 剪，
    「只要前 10 分鐘」卻得先把兩小時的音軌抓完，等待時間全花在之後要丟掉的部分
    （2026-12-21 使用者指出）。轉錄與 AI 階段本來就只吃剪完的片段，沒有浪費。

    回傳 (mp3_path, pre_clipped)。pre_clipped=True 表示檔案已經是該區間，
    呼叫端不要再剪一次。yt-dlp 太舊或該格式不支援分段時，退回整支下載並回 False。
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    ranged = bool(start_sec or end_sec)

    if ranged:
        tag = f"{int(start_sec)}-{int(end_sec) if end_sec else 'end'}"
        mp3_path = work_dir / f"{vid}.{tag}.mp3"
        if mp3_path.exists():
            return mp3_path, True
        section = f"*{int(start_sec)}-{int(end_sec) if end_sec else 'inf'}"
        proc = _run(
            # 不加 --force-keyframes-at-cuts：那是給影片切割減少偽影用的，會強制
            # 重新編碼（yt-dlp 自己標註 "slow due to needing a re-encode"）。
            # 這裡只要音軌，加了反而把分段下載省下的時間又賠回去。
            ["yt-dlp", "-x", "--audio-format", "mp3",
             "--download-sections", section,
             "-o", str(work_dir / f"{vid}.{tag}.%(ext)s"), url],
            timeout=timeout, cwd=str(ROOT),
        )
        if proc.returncode == 0 and mp3_path.exists():
            return mp3_path, True
        # 分段下載失敗就退回整支，不要讓使用者直接拿到錯誤
    mp3_path = work_dir / f"{vid}.mp3"
    if mp3_path.exists():
        return mp3_path, False
    proc = _run(
        ["yt-dlp", "-x", "--audio-format", "mp3",
         "-o", str(work_dir / f"{vid}.%(ext)s"), url],
        timeout=timeout, cwd=str(ROOT),
    )
    if proc.returncode != 0 or not mp3_path.exists():
        raise RuntimeError("下載音軌失敗：\n" + (proc.stderr or proc.stdout)[-2000:])
    return mp3_path, False


def audio_duration_sec(audio_path: Path) -> float:
    """用 ffprobe 取音檔長度（秒）；失敗回 0（呼叫端就不顯示百分比）。"""
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(audio_path)],
            capture_output=True, text=True, timeout=30,
        )
        return float(proc.stdout.strip()) if proc.returncode == 0 else 0.0
    except Exception:
        return 0.0


def _mmss(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 60}:{sec % 60:02d}"


# whisper 逐段輸出 "[00:12.340 --> 00:15.900]  文字"，抓段末時間當進度
_TS_RE = re.compile(r"-->\s*(?:(\d+):)?(\d{1,2}):(\d{2}(?:\.\d+)?)]")


VENV_PY = ROOT / "venv" / "bin" / "python"
_MLX_CACHE = {}

# openai-whisper 用 "Chinese"，mlx-whisper 用 ISO 代碼
_MLX_LANG = {"Chinese": "zh", "English": "en", "Japanese": "ja", "Korean": "ko"}


def mlx_available() -> bool:
    """venv 裡有沒有 mlx-whisper（Apple GPU 加速版）。結果快取，避免每次轉檔都探測。

    2026-08-02 實測（3 分鐘音檔）：CPU whisper 184 秒 vs mlx 14 秒，約 13 倍差距。
    """
    if "ok" in _MLX_CACHE:
        return _MLX_CACHE["ok"]
    ok = False
    if VENV_PY.exists():
        try:
            proc = subprocess.run([str(VENV_PY), "-c", "import mlx_whisper"],
                                   capture_output=True, timeout=60)
            ok = proc.returncode == 0
        except Exception:
            ok = False
    _MLX_CACHE["ok"] = ok
    return ok


def _stream_progress(proc, total: float, phase_cb, engine_label: str):
    """讀子程序 stdout（whisper／mlx 皆為 [MM:SS.mmm --> MM:SS.mmm] 格式），回報進度。"""
    lines = []
    for line in proc.stdout:
        lines.append(line)
        m = _TS_RE.search(line)
        if not m or not phase_cb:
            continue
        h, mnt, sec = m.group(1), m.group(2), m.group(3)
        done = int(h or 0) * 3600 + int(mnt) * 60 + float(sec)
        if total:
            phase_cb(f"{engine_label} 轉錄中 {_mmss(done)} / {_mmss(total)}"
                     f"（{min(99, int(done / total * 100))}%）")
        else:
            phase_cb(f"{engine_label} 轉錄中（已完成 {_mmss(done)} 的音訊）")
    return lines


def collapse_repetitions(text: str, max_repeat: int = 3) -> str:
    """把連續重複超過 max_repeat 次的同一個詞收斂掉。

    關掉 condition_on_previous_text 已能擋掉絕大多數重複迴圈，這是第二道保險：
    萬一仍有殘留，至少不會讓使用者看到整頁同一個詞。
    只處理「連續完全相同」的情形，正常語句（如 very very good）不受影響。
    """
    def _fix(segment: str) -> str:
        words = segment.split()
        if len(words) < max_repeat * 2:
            return segment
        out, run, prev = [], 0, None
        for w in words:
            if w == prev:
                run += 1
                if run >= max_repeat:
                    continue          # 超過上限就不再收錄
            else:
                run = 1
                prev = w
            out.append(w)
        return " ".join(out)

    # 逐行處理，保留原本的換行與時間標記結構
    return "\n".join(_fix(line) for line in text.split("\n"))


def clip_audio(src: Path, work_dir: Path, start_sec: float, end_sec: float = 0) -> Path:
    """剪出指定區間的音檔，回傳新檔路徑。

    只轉需要的那一段，Whisper 的工作量按比例減少——10 分鐘的片段不必等整支兩小時跑完。
    用 -c copy 直接複製串流，不重新編碼，所以幾乎瞬間完成。
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    tag = f"{int(start_sec)}-{int(end_sec) if end_sec else 'end'}"
    out = work_dir / f"{src.stem}.clip{tag}{src.suffix}"
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", str(start_sec), "-i", str(src)]
    if end_sec and end_sec > start_sec:
        cmd += ["-t", str(end_sec - start_sec)]
    cmd += ["-c", "copy", str(out)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if proc.returncode != 0 or not out.exists():
        raise RuntimeError("剪輯音檔失敗：\n" + (proc.stderr or "")[-500:])
    return out


def shift_srt(srt_text: str, offset_sec: float) -> str:
    """把 srt 的時間軸整體後移 offset 秒。

    剪輯過的音檔，Whisper 給的時間是從 0 開始；加回起點才會對應原影片的時間，
    使用者拿著 [12:34] 回影片裡才找得到。
    """
    if not offset_sec:
        return srt_text

    def _shift(m):
        def conv(h, mi, sec, ms):
            total = int(h) * 3600 + int(mi) * 60 + int(sec) + int(ms) / 1000 + offset_sec
            hh = int(total // 3600)
            mm = int((total % 3600) // 60)
            ss = int(total % 60)
            mmm = int(round((total - int(total)) * 1000))
            return f"{hh:02d}:{mm:02d}:{ss:02d},{mmm:03d}"
        return conv(*m.groups()[:4]) + " --> " + conv(*m.groups()[4:])

    return re.sub(
        r"(\d{2}):(\d{2}):(\d{2}),(\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2}),(\d{3})",
        _shift, srt_text)


def run_whisper(audio_path: Path, work_dir: Path, language: str = "auto",
                 timeout: int = 7200, phase_cb=None, cfg: dict = None) -> dict:
    """本機語音轉文字，輸出 txt＋srt 到 work_dir。回 {txt_path, srt_path, engine}。

    引擎選擇（config `whisper_engine`：auto｜mlx｜cpu，預設 auto）：
      mlx-whisper（Apple GPU）可用就優先——2026-08-02 實測 3 分鐘音檔 14 秒 vs
      CPU whisper 184 秒，約 13 倍；失敗自動退回 CPU whisper，不讓使用者卡住。

    phase_cb(str)：串流讀 stdout 回報「轉錄中 12:34 / 21:43（57%）」這種真實進度
    ——長影片若只顯示「轉錄中」＋秒數，使用者會以為當機（2026-08-02 回饋）。
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    stem = audio_path.stem
    total = audio_duration_sec(audio_path)
    engine_pref = (cfg or {}).get("whisper_engine", "auto")

    txt_path = work_dir / f"{stem}.txt"
    srt_path = work_dir / f"{stem}.srt"

    def _outputs_ok():
        return txt_path.exists()

    # ---- 首選：mlx-whisper（Apple GPU）----
    if engine_pref in ("auto", "mlx") and mlx_available():
        # language="auto" → 傳空字串讓 mlx_runner 交給模型自行偵測。
        # 寫死 Chinese 會讓英文影片被逼著用中文解讀開頭的音樂／雜訊，
        # 產生「遊遊遊遊…」這種重複字幻覺（2026-10-03 實測踩到）。
        mlx_lang = "" if language == "auto" else _MLX_LANG.get(language, "zh")
        # -u：子程序 stdout 對 pipe 預設是塊緩衝，不加會讓所有進度堆到結束才吐出，
        # 前端整段時間只看得到「轉錄中」（2026-08-02 實測 21 分鐘音檔踩到）
        mlx_prompt = "以下是繁體中文的內容，請加上標點符號。" if language == "Chinese" else ""
        cmd = [str(VENV_PY), "-u", "-m", "converters.mlx_runner",
               str(audio_path), str(work_dir), mlx_lang, mlx_prompt]
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, bufsize=1, cwd=str(ROOT))
            lines = _stream_progress(proc, total, phase_cb, "Whisper(GPU)")
            proc.wait(timeout=timeout)
            if proc.returncode == 0 and _outputs_ok():
                return {"txt_path": txt_path, "srt_path": srt_path if srt_path.exists() else None,
                        "engine": "mlx"}
            mlx_err = "".join(lines[-20:])
        except Exception as e:
            mlx_err = str(e)
        if engine_pref == "mlx":
            raise RuntimeError("mlx-whisper 轉錄失敗：\n" + mlx_err[-2000:])
        # auto：退回 CPU whisper
        if phase_cb:
            phase_cb("GPU 轉錄失敗，改用 CPU Whisper（較慢）")

    # ---- 退路：openai-whisper（CPU）----
    prompt = "以下是繁體中文的內容。" if language == "Chinese" else None
    cmd = [
        "whisper", str(audio_path),
        "--model", "turbo",
        "--output_format", "all",
        "--output_dir", str(work_dir),
    ]
    if language != "auto":        # auto 就不指定，讓 whisper 自行偵測
        cmd += ["--language", language]
    if prompt:
        cmd += ["--initial_prompt", prompt]

    if not phase_cb:
        proc = _run(cmd, timeout=timeout)
        rc, tail = proc.returncode, (proc.stderr or proc.stdout or "")
    else:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, bufsize=1)
        lines = _stream_progress(proc, total, phase_cb, "Whisper")
        proc.wait(timeout=timeout)
        rc, tail = proc.returncode, "".join(lines[-40:])

    if rc != 0 or not _outputs_ok():
        raise RuntimeError("whisper 轉錄失敗：\n" + tail[-2000:])
    return {"txt_path": txt_path, "srt_path": srt_path if srt_path.exists() else None,
            "engine": "cpu"}


def transcribe_and_segment(audio_path: Path, work_dir: Path, cfg: dict,
                            language: str = "auto", phase_cb=None,
                            start_sec: float = 0, end_sec: float = 0,
                            pre_clipped: bool = False) -> tuple:
    """whisper 轉錄 → 用 srt 時間戳跑 segment.py 合併成每約 200 字一個 [MM:SS]。

    start_sec／end_sec：只轉這個區間（秒）。剪過的音檔 Whisper 從 0 計時，
    輸出前會把時間軸加回起點，使用者看到的 [MM:SS] 仍對應原影片。
    pre_clipped=True 表示音檔下載時就只抓了該區間（yt-dlp --download-sections），
    這裡不再剪一次，但時間軸一樣要加回起點。

    回傳 (plain_transcript_text, segmented_text_with_timestamps)。
    """
    if (start_sec or end_sec) and not pre_clipped:
        if phase_cb:
            phase_cb(f"剪出 {_mmss(start_sec)}–{_mmss(end_sec) if end_sec else '結束'} 的片段")
        audio_path = clip_audio(audio_path, work_dir, start_sec, end_sec)

    result = run_whisper(audio_path, work_dir, language=language, phase_cb=phase_cb, cfg=cfg)
    plain_text = result["txt_path"].read_text(encoding="utf-8").strip()

    if result["srt_path"]:
        srt_text = result["srt_path"].read_text(encoding="utf-8")
        srt_text = shift_srt(srt_text, start_sec)   # 時間軸對回原影片
        cues = parse_srt(srt_text)
        segmented = segment_with_timestamps(cues, target_chars=200)
    else:
        segmented = plain_text

    # whisper 對中國口音／用語的內容常直接吐簡體（這條路徑不經 AI，summarize 的
    # 繁體守門管不到）→ 補 OpenCC 轉繁。2026-08-02 實測「納瓦爾原則」那支逐字稿
    # 出現「没有想過／视频／制造」等簡繁混雜。
    # 自動偵測語言後，不能再用參數判斷要不要轉繁——改看輸出內容實際有多少中日韓字。
    # 英文逐字稿不該經過 OpenCC（無作用但多花時間），中文才轉。
    plain_text = collapse_repetitions(plain_text)
    segmented = collapse_repetitions(segmented)

    cjk = len(re.findall(r"[\u4e00-\u9fff]", plain_text[:3000]))
    if cjk > 30:
        from converters.summarize import to_traditional
        plain_text = to_traditional(plain_text)
        segmented = to_traditional(segmented)

    return plain_text, segmented


def convert_audio_file(src: Path, outputs_dir: Path, work_dir: Path, cfg: dict,
                        phase_cb=None) -> dict:
    """功能 D 主流程：本地錄音檔／影片檔 → whisper → segment → 存 outputs/<stem>.transcript.md。

    phase_cb(str)：背景 job 進度回報用（Phase 10 async 化），可省略。
    """
    outputs_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    if phase_cb:
        phase_cb("Whisper 轉錄中")
    plain_text, segmented_text = transcribe_and_segment(src, work_dir, cfg, phase_cb=phase_cb)

    stem = src.stem
    out_path = outputs_dir / f"{stem}.transcript.md"
    content = f"# {stem}\n\n來源：本機音檔／影片轉錄（Whisper）\n\n## 逐字稿\n\n{segmented_text}\n"
    out_path.write_text(content, encoding="utf-8")

    return {
        "outputMd": out_path.name,
        "content": content,
        "meta": {"charCount": len(plain_text.replace(" ", "").replace("\n", "")), "source": "whisper"},
    }
