"""功能 D（錄音檔／本地影片→逐字稿）的共用底座＋YouTube whisper fallback 共用。

whisper（`--model turbo`，參數比照 ~/Claude/sanhui/transcribe.sh）產生 txt＋srt，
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


def download_audio_mp3(url: str, work_dir: Path, vid: str, timeout: int = 1800) -> Path:
    """yt-dlp -x --audio-format mp3 下載音軌到 work/<vid>.mp3（給 YouTube 無字幕 whisper fallback 用）。"""
    work_dir.mkdir(parents=True, exist_ok=True)
    out_template = str(work_dir / f"{vid}.%(ext)s")
    proc = _run(
        ["yt-dlp", "-x", "--audio-format", "mp3", "-o", out_template, url],
        timeout=timeout, cwd=str(ROOT),
    )
    mp3_path = work_dir / f"{vid}.mp3"
    if proc.returncode != 0 or not mp3_path.exists():
        raise RuntimeError("下載音軌失敗：\n" + (proc.stderr or proc.stdout)[-2000:])
    return mp3_path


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


def run_whisper(audio_path: Path, work_dir: Path, language: str = "Chinese",
                 timeout: int = 7200, phase_cb=None) -> dict:
    """呼叫本機 whisper（--model turbo），輸出 txt＋srt 到 work_dir。回 {txt_path, srt_path}。

    phase_cb(str)：串流讀 whisper stdout，回報「轉錄中 12:34 / 21:43（57%）」這種
    真實進度——長影片若只顯示「轉錄中」＋秒數，使用者會以為當機（2026-08-02 回饋）。
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    stem = audio_path.stem
    total = audio_duration_sec(audio_path) if phase_cb else 0.0
    prompt = "以下是繁體中文的內容。" if language == "Chinese" else None
    cmd = [
        "whisper", str(audio_path),
        "--model", "turbo",
        "--language", language,
        "--output_format", "all",
        "--output_dir", str(work_dir),
    ]
    if prompt:
        cmd += ["--initial_prompt", prompt]

    if not phase_cb:
        proc = _run(cmd, timeout=timeout)
        rc, tail = proc.returncode, (proc.stderr or proc.stdout or "")
    else:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, bufsize=1)
        lines = []
        for line in proc.stdout:
            lines.append(line)
            m = _TS_RE.search(line)
            if not m:
                continue
            h, mnt, s = m.group(1), m.group(2), m.group(3)
            done = int(h or 0) * 3600 + int(mnt) * 60 + float(s)
            if total:
                phase_cb(f"Whisper 轉錄中 {_mmss(done)} / {_mmss(total)}"
                         f"（{min(99, int(done / total * 100))}%）")
            else:
                phase_cb(f"Whisper 轉錄中（已完成 {_mmss(done)} 的音訊）")
        proc.wait(timeout=timeout)
        rc, tail = proc.returncode, "".join(lines[-40:])

    txt_path = work_dir / f"{stem}.txt"
    srt_path = work_dir / f"{stem}.srt"
    if rc != 0 or not txt_path.exists():
        raise RuntimeError("whisper 轉錄失敗：\n" + tail[-2000:])
    return {"txt_path": txt_path, "srt_path": srt_path if srt_path.exists() else None}


def transcribe_and_segment(audio_path: Path, work_dir: Path, cfg: dict,
                            language: str = "Chinese", phase_cb=None) -> tuple:
    """whisper 轉錄 → 用 srt 時間戳跑 segment.py 合併成每約 200 字一個 [MM:SS]。

    回傳 (plain_transcript_text, segmented_text_with_timestamps)。
    """
    result = run_whisper(audio_path, work_dir, language=language, phase_cb=phase_cb)
    plain_text = result["txt_path"].read_text(encoding="utf-8").strip()


    if result["srt_path"]:
        srt_text = result["srt_path"].read_text(encoding="utf-8")
        cues = parse_srt(srt_text)
        segmented = segment_with_timestamps(cues, target_chars=200)
    else:
        segmented = plain_text

    # whisper 對中國口音／用語的內容常直接吐簡體（這條路徑不經 AI，summarize 的
    # 繁體守門管不到）→ 補 OpenCC 轉繁。2026-08-02 實測「納瓦爾原則」那支逐字稿
    # 出現「没有想過／视频／制造」等簡繁混雜。
    if language == "Chinese":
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
