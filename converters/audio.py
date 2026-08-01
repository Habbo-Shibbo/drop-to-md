"""功能 D（錄音檔／本地影片→逐字稿）的共用底座＋YouTube whisper fallback 共用。

whisper（`--model turbo`，參數比照 ~/Claude/sanhui/transcribe.sh）產生 txt＋srt，
srt 拿時間戳 → segment.py 純規則合併句子、每約 200 字插 [MM:SS]。
whisper 自帶標點，這條路徑不經 AI。
"""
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


def run_whisper(audio_path: Path, work_dir: Path, language: str = "Chinese",
                 timeout: int = 7200) -> dict:
    """呼叫本機 whisper（--model turbo），輸出 txt＋srt 到 work_dir。回 {txt_path, srt_path}。"""
    work_dir.mkdir(parents=True, exist_ok=True)
    stem = audio_path.stem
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
    proc = _run(cmd, timeout=timeout)
    txt_path = work_dir / f"{stem}.txt"
    srt_path = work_dir / f"{stem}.srt"
    if proc.returncode != 0 or not txt_path.exists():
        raise RuntimeError("whisper 轉錄失敗：\n" + (proc.stderr or proc.stdout)[-2000:])
    return {"txt_path": txt_path, "srt_path": srt_path if srt_path.exists() else None}


def transcribe_and_segment(audio_path: Path, work_dir: Path, cfg: dict,
                            language: str = "Chinese") -> tuple:
    """whisper 轉錄 → 用 srt 時間戳跑 segment.py 合併成每約 200 字一個 [MM:SS]。

    回傳 (plain_transcript_text, segmented_text_with_timestamps)。
    """
    result = run_whisper(audio_path, work_dir, language=language)
    plain_text = result["txt_path"].read_text(encoding="utf-8").strip()

    if result["srt_path"]:
        srt_text = result["srt_path"].read_text(encoding="utf-8")
        cues = parse_srt(srt_text)
        segmented = segment_with_timestamps(cues, target_chars=200)
    else:
        segmented = plain_text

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
    plain_text, segmented_text = transcribe_and_segment(src, work_dir, cfg)

    stem = src.stem
    out_path = outputs_dir / f"{stem}.transcript.md"
    content = f"# {stem}\n\n來源：本機音檔／影片轉錄（Whisper）\n\n## 逐字稿\n\n{segmented_text}\n"
    out_path.write_text(content, encoding="utf-8")

    return {
        "outputMd": out_path.name,
        "content": content,
        "meta": {"charCount": len(plain_text.replace(" ", "").replace("\n", "")), "source": "whisper"},
    }
