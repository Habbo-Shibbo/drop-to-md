"""共用純函式：把「句子＋時間戳」序列合併成「每約 200 字插一個 [MM:SS]」的可讀逐字稿。

C（YouTube whisper fallback）與 D（錄音檔／本地影片）共用這個模組。
純規則，不經 AI：句子合併、每約 200 字（±100 容忍）在自然斷點插入時間標記。
"""
import re


def parse_srt(srt_text: str) -> list:
    """解析 srt → [{start:"HH:MM:SS", end:"HH:MM:SS", text:str}, ...]。"""
    blocks = re.split(r"\n\s*\n", srt_text.strip())
    cues = []
    time_re = re.compile(r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})")
    for block in blocks:
        lines = [l for l in block.splitlines() if l.strip()]
        if len(lines) < 2:
            continue
        time_line_idx = None
        for idx, line in enumerate(lines):
            if time_re.search(line):
                time_line_idx = idx
                break
        if time_line_idx is None:
            continue
        m = time_re.search(lines[time_line_idx])
        start = f"{m.group(1)}:{m.group(2)}:{m.group(3)}"
        end = f"{m.group(5)}:{m.group(6)}:{m.group(7)}"
        text = " ".join(lines[time_line_idx + 1:]).strip()
        if text:
            cues.append({"start": start, "end": end, "text": text})
    return cues


SENTENCE_END_RE = re.compile(r'[。！？!?\.]["\')、。]?\s*$')


def segment_with_timestamps(cues: list, target_chars: int = 200) -> str:
    """把 cue 序列合併成連續文章，約每 target_chars 字在自然句界插一個 [MM:SS]。

    規則：
      - 逐句累積字數（依中文字元計，不含空白）
      - 累積達 target_chars 且目前正好在句尾（句號/問號/驚嘆號結尾）→ 插入下一段的 [MM:SS] 並換行
      - 若累積超過 target_chars * 1.5 仍未遇到句界，強制在下一個 cue 邊界斷開，避免無限拖長
    """
    if not cues:
        return ""

    out_parts = []
    buf = []
    buf_chars = 0
    first_start = cues[0]["start"][3:]  # HH:MM:SS -> MM:SS（假設 <100 小時）

    def flush(next_start_label):
        nonlocal buf, buf_chars
        if buf:
            out_parts.append("".join(buf))
            if next_start_label:
                out_parts.append(f"\n\n[{next_start_label}] ")
        buf = []
        buf_chars = 0

    out_parts.append(f"[{first_start}] ")
    for i, cue in enumerate(cues):
        text = cue["text"].strip()
        if not text:
            continue
        buf.append((" " if buf and not _is_cjk(text[0]) else "") + text)
        buf_chars += len(re.sub(r"\s", "", text))
        at_sentence_end = bool(SENTENCE_END_RE.search(text))
        next_cue = cues[i + 1] if i + 1 < len(cues) else None
        if buf_chars >= target_chars and at_sentence_end and next_cue:
            next_label = next_cue["start"][3:]
            flush(next_label)
        elif buf_chars >= target_chars * 1.5 and next_cue:
            next_label = next_cue["start"][3:]
            flush(next_label)

    if buf:
        out_parts.append("".join(buf))
    else:
        # 最後一次 flush 已經印了空的 [MM:SS] 前綴，若無殘留內容要修掉
        if out_parts and out_parts[-1].startswith("\n\n["):
            out_parts.pop()

    return "".join(out_parts).strip()


def _is_cjk(ch: str) -> bool:
    return "一" <= ch <= "鿿"
