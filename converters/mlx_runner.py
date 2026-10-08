"""mlx-whisper 執行器（在專案 venv 內跑，由 audio.py 以 subprocess 呼叫）。

為什麼要獨立成檔：server 以系統 python3 執行，mlx_whisper 只裝在專案 venv，
所以必須用 venv/bin/python 另起程序（同 OpenCC 守門的做法）。

verbose=True 的輸出格式與 openai-whisper 相同（[MM:SS.mmm --> MM:SS.mmm] 文字），
因此 audio.py 既有的進度解析可直接沿用。
用法：venv/bin/python -m converters.mlx_runner <audio_path> <output_dir> <language> [initial_prompt]
"""
import sys
from pathlib import Path

import mlx_whisper
from mlx_whisper.writers import get_writer

MODEL_REPO = "mlx-community/whisper-turbo"


def main():
    audio_path, output_dir, language = sys.argv[1], sys.argv[2], sys.argv[3]
    initial_prompt = sys.argv[4] if len(sys.argv) > 4 else None
    # initial_prompt 會誘導模型輸出標點與正體字；沒帶的話中文逐字稿會整段沒有標點，
    # 「可讀性逐字稿」就失去意義（2026-08-02 實測 CPU 版有標點、mlx 版沒有）
    result = mlx_whisper.transcribe(
        audio_path,
        path_or_hf_repo=MODEL_REPO,
        language=language or None,   # 空字串＝讓模型自行偵測語言
        # Whisper 預設會參考自己前一段的輸出來預測下一段，一旦在靜音或片尾音卡住
        # 就會無限重複同一個詞（實測吐出「遊遊遊」「waters waters」「необ необ」）。
        # 關掉這個回饋迴圈是官方建議的解法，代價是跨段落的上下文稍弱，值得。
        condition_on_previous_text=False,
        initial_prompt=initial_prompt or None,
        verbose=True,          # 逐段印出，讓呼叫端解析進度
    )
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = Path(audio_path).stem
    for fmt in ("txt", "srt"):
        get_writer(fmt, str(out))(result, stem + ".x")  # 副檔名由 writer 換掉
    # writer 會產生 <stem>.x.txt / <stem>.x.srt，改回 <stem>.txt / <stem>.srt
    for fmt in ("txt", "srt"):
        src = out / f"{stem}.x.{fmt}"
        if src.exists():
            src.replace(out / f"{stem}.{fmt}")


if __name__ == "__main__":
    main()
