"""功能 C（YouTube 字幕鏈）。

Pipeline:
  probe：實跑 yt-dlp --skip-download --write-subs --write-auto-subs
         --sub-langs "<config sub_langs>" -o "work/%(id)s" <url>
         看 work/ 有無 .vtt 判斷有無字幕（不 parse --list-subs 表格）。
         probe 存下的字幕檔 convert 直接用，不重下。
  convert：vtt 解析＋自動字幕去重 → 字幕全文＋時間資訊寫 work/<id>.subtitle.txt
         → mode=summary 走 prompts/youtube_summary.txt
           mode=transcript 走 prompts/transcript_punctuate.txt
         → headless AI Write 到 work/ 再讀回、存 outputs/。
  無字幕 → 前端問使用者是否要 whisper → yt-dlp -x --audio-format mp3 下載音軌
         → 走 audio.py 的 whisper 管線。
"""
import json
import re
import subprocess
import time
from pathlib import Path

from converters.summarize import run_prompt_to_file

ROOT = Path(__file__).resolve().parent.parent

TIME_RE = re.compile(r"(\d{2}):(\d{2}):(\d{2})\.(\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})\.(\d{3})")
TAG_RE = re.compile(r"</?c[^>]*>")  # <c>, <c.colorFFFFFF>, </c>
TIMESTAMP_TAG_RE = re.compile(r"<\d{2}:\d{2}:\d{2}\.\d{3}>")  # per-word timing tags


# emoji／symbol／pictograph 區塊（涵蓋常見 YouTube 標題 emoji），檔名要濾掉
_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"  # symbols & pictographs（含臉部表情、物件等）
    "\U00002600-\U000027BF"  # misc symbols / dingbats
    "\U0001F1E6-\U0001F1FF"  # regional indicator（國旗）
    "\U00002190-\U000021FF"  # arrows
    "\U00002B00-\U00002BFF"  # misc symbols and arrows
    "\U0000FE0F"              # variation selector-16
    "]+"
)


def slugify(name: str) -> str:
    """title → 安全檔名 slug：去 emoji、去全形／半形標點符號等特殊字元，
    空白轉底線，保留中英文與數字，截長度避免路徑過長。"""
    base = (name or "").strip()
    base = _EMOJI_RE.sub("", base)
    # 去除檔名不安全字元＋常見全形標點（？！「」『』：，。、～·…（）())
    base = re.sub(r"[\\/:*?\"<>|？！「」『』：，。、～·…（）]+", "", base)
    base = re.sub(r"\s+", "_", base).strip("_")
    base = re.sub(r"_{2,}", "_", base)
    base = base.strip("._") or "youtube"
    return base[:80]


def video_id_from_url(url: str) -> str:
    """從常見 YouTube URL 形式抓出 video id，抓不到就回原字串的安全片段。"""
    m = re.search(r"(?:v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{6,})", url)
    if m:
        return m.group(1)
    return slugify(url)[:20] or "video"


def _run(cmd, timeout, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)


def get_video_info(url: str, timeout: int = 60) -> dict:
    """一次 yt-dlp 呼叫取回標題與長度（秒）。長度給前端算 whisper 預估時間用
    ——沒字幕的長片轉錄約 0.9 倍實時，先告知才不會讓人乾等（2026-08-02 回饋）。"""
    proc = _run(["yt-dlp", "--skip-download", "-J", url], timeout=timeout)
    try:
        d = json.loads(proc.stdout or "{}")
    except ValueError:
        d = {}
    try:
        duration = int(float(d.get("duration") or 0))
    except (TypeError, ValueError):
        duration = 0
    return {
        "title": d.get("title") or url,
        "duration": duration,
        # 影片原文語言。拿它挑字幕軌，不要照偏好順序挑——YouTube 的自動字幕
        # 會提供上百種機翻語言，照「中文優先」挑的話，英文影片永遠抓到機翻中文。
        "language": (d.get("language") or "").strip(),
        "subtitles": sorted((d.get("subtitles") or {}).keys()),
        "autoCaptions": sorted((d.get("automatic_captions") or {}).keys()),
    }


def pick_track(orig: str, available: list, prefer_zh_fallback: list) -> str:
    """從 available 裡挑一條字幕軌，優先原文語言。

    原文是 en 時 available 可能只有 en-GB，`--sub-langs en` 匹配不到（yt-dlp
    不做前綴匹配），所以這裡自己做：完全相同 → <orig>-orig（自動字幕的原始軌，
    其餘都是它的機翻）→ 前綴相同（en 對上 en-GB）。原文語言不明或都沒有，
    才退回偏好清單。
    """
    if not available:
        return ""
    o = (orig or "").lower()
    if o:
        for want in (o, f"{o}-orig"):
            for k in available:
                if k.lower() == want:
                    return k
        for k in available:
            kl = k.lower()
            if kl.split("-")[0] == o.split("-")[0] and not kl.endswith("-orig"):
                return k
    for want in prefer_zh_fallback:
        for k in available:
            if k.lower() == want.lower():
                return k
    return available[0]


def get_video_title(url: str, timeout: int = 60) -> str:
    return get_video_info(url, timeout=timeout)["title"]


def fetch_subtitles(url: str, work_dir: Path, cfg: dict, timeout: int = 90) -> dict:
    """probe：實跑 yt-dlp 抓字幕存到 work/，回 {vid, hasSubs, hasAutoSubs, subLang, vttPath, source}。

    yt-dlp 對「同時要求官方＋自動字幕」時，若官方字幕存在會優先寫官方字幕檔（檔名不含 .a. 標記）；
    自動字幕檔名同樣是 <id>.<lang>.vtt（yt-dlp 不會另外加 auto 標記到檔名，因此用「這次 run 只
    要求 --write-auto-subs 且 --skip-download 沒有 --write-subs」二階段 probe 分辨官方／自動）。
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    vid = video_id_from_url(url)
    sub_langs = (cfg or {}).get("sub_langs", "zh-TW,zh-Hant,zh,zh-Hans,zh-CN,en")

    # 清掉這個 id 舊的殘留字幕，避免誤判為這次抓到的
    for old in work_dir.glob(f"{vid}.*.vtt"):
        try:
            old.unlink()
        except OSError:
            pass

    # 先問清楚這支有哪些字幕軌、原文是什麼語言，再決定抓哪一條。
    # 舊版是「照偏好清單 zh-TW,...,en 直接要」，有兩個錯：en 匹配不到 en-GB，
    # 而且自動字幕有上百種機翻語言、中文必定存在，英文影片會抓到機翻中文。
    vinfo = get_video_info(url, timeout=timeout)
    title = vinfo["title"]
    orig = vinfo.get("language") or ""
    prefer = [s.strip() for s in sub_langs.split(",") if s.strip()]

    source = None
    vtt_path = None
    sub_lang = None

    want = pick_track(orig, vinfo.get("subtitles") or [], prefer)
    if want:
        _run(["yt-dlp", "--skip-download", "--write-subs", "--sub-langs", want,
              "-o", f"work/{vid}", url], timeout=timeout, cwd=str(ROOT))
        got = sorted(work_dir.glob(f"{vid}.*.vtt"))
        if got:
            vtt_path, source = got[0], "subs"

    if not vtt_path:
        want = pick_track(orig, vinfo.get("autoCaptions") or [], prefer)
        if want:
            _run(["yt-dlp", "--skip-download", "--write-auto-subs", "--sub-langs", want,
                  "-o", f"work/{vid}", url], timeout=timeout, cwd=str(ROOT))
            got = sorted(work_dir.glob(f"{vid}.*.vtt"))
            if got:
                vtt_path, source = got[0], "auto-subs"

    if vtt_path:
        sub_lang = vtt_path.suffixes[-2].lstrip(".") if len(vtt_path.suffixes) >= 2 else ""

    return {
        "vid": vid,
        "title": title,
        "hasSubs": source == "subs",
        "hasAutoSubs": source == "auto-subs",
        "subLang": sub_lang or "",
        "vttPath": str(vtt_path) if vtt_path else "",
        "source": source,  # "subs" | "auto-subs" | None
        "duration": vinfo["duration"],
    }


def _clean_cue_text(raw: str) -> str:
    """去掉 <c>...</c> 樣式標記與逐字時間戳 <00:00:01.234>，保留純文字，去頭尾空白。"""
    text = TIMESTAMP_TAG_RE.sub("", raw)
    text = TAG_RE.sub("", text)
    text = text.replace("&nbsp;", " ")
    text = re.sub(r"[ \t]+", " ", text).strip()
    return text


def parse_vtt(vtt_path: Path) -> list:
    """解析 vtt → [{start:"HH:MM:SS", end:"HH:MM:SS", text:str}, ...]（未去重）。"""
    raw = vtt_path.read_text(encoding="utf-8", errors="replace")
    lines = raw.splitlines()
    cues = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        m = TIME_RE.search(line)
        if m:
            start = f"{m.group(1)}:{m.group(2)}:{m.group(3)}"
            end = f"{m.group(5)}:{m.group(6)}:{m.group(7)}"
            i += 1
            text_lines = []
            while i < n and lines[i].strip() != "" and not TIME_RE.search(lines[i]):
                text_lines.append(lines[i])
                i += 1
            text = _clean_cue_text(" ".join(text_lines))
            if text:
                cues.append({"start": start, "end": end, "text": text})
        else:
            i += 1
    return cues


def range_tag(start_sec: float = 0, end_sec: float = 0) -> str:
    """區間標記，用在檔名與標頭：沒指定回空字串。"""
    if not start_sec and not end_sec:
        return ""
    def mmss(x):
        x = int(x)
        return f"{x // 60}m{x % 60:02d}s"
    return f"-{mmss(start_sec)}到{mmss(end_sec) if end_sec else '結束'}"


def range_label(start_sec: float = 0, end_sec: float = 0) -> str:
    """給人看的區間說明，放進產出檔的標頭。"""
    if not start_sec and not end_sec:
        return ""
    def mmss(x):
        x = int(x)
        return f"{x // 60}:{x % 60:02d}"
    return f"（只擷取 {mmss(start_sec)}–{mmss(end_sec) if end_sec else '結束'} 這段）"


def _hms_to_sec(hms: str) -> float:
    """"HH:MM:SS" → 秒。"""
    parts = [float(x) for x in hms.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0.0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def filter_cues_by_range(cues: list, start_sec: float = 0, end_sec: float = 0) -> list:
    """只留下落在指定區間內的字幕。

    字幕本身就帶時間軸，不必剪檔，直接篩掉區間外的即可；時間標記維持原影片的值。
    """
    if not start_sec and not end_sec:
        return cues
    out = []
    for c in cues:
        t = _hms_to_sec(c["start"])
        if t < start_sec:
            continue
        if end_sec and t > end_sec:
            break
        out.append(c)
    return out


def dedup_cues(cues: list) -> list:
    """自動字幕去重：YouTube 自動字幕常見「滾動式」重疊——下一段字幕的文字是
    上一段的延續，且前一段整段或大部分文字會重複出現在下一段開頭。

    規則（起步版，Phase 3 已用真實影片＋合成樣本肉眼校驗）：
      1. 若目前 cue 文字完全等同前一則 → 丟棄（原地重複）
      2. 若前一則文字是目前 cue 文字的「前綴子字串」→ 說明目前 cue 是前一則的滾動延伸，
         只取目前 cue 扣掉前綴後「新增」的部分，時間用目前 cue 的 start～end
      3. 若目前 cue 文字是前一則的子字串（被前一則完整包含）→ 目前 cue 是重複/收尾，丟棄
      4. 否則視為新內容，原樣保留
    去重後把「新增片段」重新組回一則 cue（沿用原本的 start 時間、新增片段的實際內容），
    確保最終輸出既不重複疊字也不誤刪語意。
    """
    if not cues:
        return []
    result = []
    prev_text = ""
    for cue in cues:
        text = cue["text"]
        if not text:
            continue
        if text == prev_text:
            continue  # 完全重複
        if prev_text and text.startswith(prev_text):
            # 滾動延伸：只取新增部分
            new_part = text[len(prev_text):].strip()
            if not new_part:
                continue
            result.append({"start": cue["start"], "end": cue["end"], "text": new_part})
            prev_text = text
            continue
        if prev_text and prev_text.endswith(text):
            # 目前 cue 整段是前一則的子字串（收尾重複）→ 丟棄
            continue
        # 找不到前綴關係：檢查是否有「部分重疊」（前一則尾巴 == 目前開頭一部分）
        overlap = _longest_overlap(prev_text, text)
        if overlap and len(overlap) >= 2:
            new_part = text[len(overlap):].strip()
            if new_part:
                result.append({"start": cue["start"], "end": cue["end"], "text": new_part})
            prev_text = text
            continue
        # 全新內容
        result.append({"start": cue["start"], "end": cue["end"], "text": text})
        prev_text = text
    return result


def _longest_overlap(a: str, b: str) -> str:
    """找 a 的尾段與 b 的開頭段的最長重疊字串（處理捲動字幕的部分重疊，非嚴格前綴）。"""
    max_check = min(len(a), len(b), 60)
    for length in range(max_check, 1, -1):
        if a[-length:] == b[:length]:
            return b[:length]
    return ""


def build_subtitle_text(cues: list) -> str:
    """組成字幕全文＋粗時間資訊，寫入 work/<id>.subtitle.txt 的內容格式。"""
    lines = []
    for cue in cues:
        lines.append(f"[{cue['start']}] {cue['text']}")
    return "\n".join(lines)


def _cjk_ratio(text: str) -> float:
    """粗估文字中 CJK 字元佔比（排除空白），用於判斷字幕是否為外語（issue 5）。"""
    if not text:
        return 0.0
    non_space = [ch for ch in text if not ch.isspace()]
    if not non_space:
        return 0.0
    cjk = sum(1 for ch in non_space if "一" <= ch <= "鿿")
    return cjk / len(non_space)


def probe(url: str, work_dir: Path, cfg: dict) -> dict:
    """POST /api/youtube/probe 的核心邏輯。回傳前端要的欄位。

    2026-08-01 實測：YouTube 對 auto-subs 的回應偶發不穩，第一次 probe 有時抓不到
    任何字幕、重按才抓到。偵測不到任何字幕時，等 2 秒重試一次再宣告無字幕。
    """
    info = fetch_subtitles(url, work_dir, cfg)
    if not info["hasSubs"] and not info["hasAutoSubs"]:
        time.sleep(2)
        info = fetch_subtitles(url, work_dir, cfg)

    # 外語字幕判斷（issue 5）：subLang 非 zh 開頭，或字幕內容 CJK 比例低（保險起見雙重判斷，
    # 因為 subLang 有時是空字串或不精確的語系代碼）
    foreign_likely = False
    if info["vttPath"]:
        try:
            cues = parse_vtt(Path(info["vttPath"]))
            sample = " ".join(c["text"] for c in cues[:30])
            lang = (info["subLang"] or "").lower()
            lang_foreign = not lang.startswith("zh")
            content_foreign = _cjk_ratio(sample) < 0.2
            foreign_likely = lang_foreign or content_foreign
        except Exception:
            foreign_likely = not (info["subLang"] or "").lower().startswith("zh")

    return {
        "title": info["title"],
        "hasSubs": info["hasSubs"],
        "hasAutoSubs": info["hasAutoSubs"],
        "subLang": info["subLang"],
        "vid": info["vid"],
        "foreignLikely": foreign_likely,
        "durationSec": info.get("duration", 0),
    }


PROMPT_BY_MODE = {
    "summary": "youtube_summary.txt",
    "transcript": "transcript_punctuate.txt",
}

# 外語字幕逐字稿的翻譯模式模板（issue 5）：只在 mode="transcript" 且
# subtitle_mode="translate" 時取代 PROMPT_BY_MODE["transcript"]。
TRANSCRIPT_TRANSLATE_TEMPLATE = "transcript_translate.txt"
# subtitle_mode="bilingual"：一行原文、一行中文的對照稿
TRANSCRIPT_BILINGUAL_TEMPLATE = "transcript_bilingual.txt"

SOURCE_LABEL = {
    "subs": "YouTube 官方字幕",
    "auto-subs": "YouTube 自動字幕",
    "whisper": "本機 Whisper 語音辨識",
}


def _noop_phase(_phase):
    pass


def convert(url: str, mode: str, work_dir: Path, outputs_dir: Path, cfg: dict,
             whisper_lang: str = "auto", start_sec: float = 0, end_sec: float = 0,
            use_whisper: bool = False, subtitle_mode: str = "original",
            phase_cb=None) -> dict:
    """POST /api/youtube/convert 核心邏輯。回 {outputMd, content, meta}。

    有字幕（probe 已存於 work/）→ 直接用，不重下。
    無字幕且 use_whisper=True → yt-dlp -x --audio-format mp3 下載音軌 → 走 audio.py 的 whisper 管線。
    subtitle_mode（issue 5，只影響 mode="transcript" 且來源為字幕）：
      "original" （預設）→ 只加標點分段，嚴禁翻譯與改寫；中文字幕照舊簡轉繁
      "translate" → 翻成繁體中文，metadata 標明「本逐字稿為 AI 翻譯」
    phase_cb(str)：背景 job 進度回報用（Phase 10 async 化），可省略。
    """
    phase_cb = phase_cb or _noop_phase
    if mode not in PROMPT_BY_MODE:
        raise ValueError(f"未知的 mode：{mode}")

    work_dir.mkdir(parents=True, exist_ok=True)
    outputs_dir.mkdir(parents=True, exist_ok=True)

    phase_cb("確認字幕")
    vid = video_id_from_url(url)
    existing = sorted(work_dir.glob(f"{vid}.*.vtt"))
    source = None
    vtt_path = None
    if existing:
        vtt_path = existing[0]
        # 判斷 source：probe 階段已經決定過，這裡用檔案是否為官方語系猜不準，
        # 所以 probe 回傳時前端會把 source 一併帶回來；這裡保守重新 probe 一次確認。
        info = fetch_subtitles(url, work_dir, cfg)
        source = info["source"]
        vtt_path = Path(info["vttPath"]) if info["vttPath"] else vtt_path
    else:
        info = fetch_subtitles(url, work_dir, cfg)
        source = info["source"]
        vtt_path = Path(info["vttPath"]) if info["vttPath"] else None

    title = get_video_title(url)

    if not vtt_path or not vtt_path.exists():
        if not use_whisper:
            raise RuntimeError("這支影片沒有可用字幕（官方／自動皆無）。")
        return _convert_via_whisper(url, vid, title, mode, work_dir, outputs_dir, cfg,
                                     whisper_lang=whisper_lang, phase_cb=phase_cb,
                                     start_sec=start_sec, end_sec=end_sec,
                                     subtitle_mode=subtitle_mode)

    cues = parse_vtt(vtt_path)
    if source == "auto-subs":
        cues = dedup_cues(cues)
    if start_sec or end_sec:
        cues = filter_cues_by_range(cues, start_sec, end_sec)
        if not cues:
            raise RuntimeError("指定的時間範圍內沒有字幕內容，請確認範圍是否超出影片長度。")

    subtitle_text = build_subtitle_text(cues)
    char_count = len(re.sub(r"\s", "", subtitle_text))
    if char_count == 0:
        raise RuntimeError("字幕解析後內容為空，可能是格式不相容。")

    subtitle_path = work_dir / f"{vid}.subtitle.txt"
    subtitle_path.write_text(subtitle_text, encoding="utf-8")

    template_override = None
    if mode == "transcript" and subtitle_mode == "translate":
        template_override = TRANSCRIPT_TRANSLATE_TEMPLATE
    elif mode == "transcript" and subtitle_mode == "bilingual":
        template_override = TRANSCRIPT_BILINGUAL_TEMPLATE

    phase_cb("AI 整理中")
    return _run_ai_stage(
        mode=mode, vid=vid, title=title, video_url=url,
        source_label=SOURCE_LABEL.get(source, source or "字幕"),
        subtitle_rel_path=str(subtitle_path.relative_to(ROOT)),
        char_count=char_count, work_dir=work_dir, outputs_dir=outputs_dir, cfg=cfg,
        meta_source=source, template_override=template_override,
        filename_suffix=({"translate": "-translated", "bilingual": "-中英對照"}.get(subtitle_mode, ""))
                        + range_tag(start_sec, end_sec),
        range_note=range_label(start_sec, end_sec),
    )


def _convert_via_whisper(url, vid, title, mode, work_dir, outputs_dir, cfg,
                          whisper_lang="auto", phase_cb=None,
                          start_sec=0, end_sec=0, subtitle_mode="original"):
    """無字幕分支：下載音軌→whisper 逐字稿（純規則加時間軸，不經 AI；符合 D 管線）。

    summary 模式在無字幕＋whisper 情境下，一樣可以把 whisper 逐字稿當「字幕」送進
    AI 摘要 prompt；transcript 模式則直接沿用 audio.py 的 segment 輸出（whisper 已含標點，
    不需要再標點）。

    subtitle_mode="translate" / "bilingual"：2026-12-02 修正。原本這條路徑直接 return，
    翻譯／對照選項只對「有字幕」的影片生效，但沒字幕的外語片才最需要翻譯（實測一支
    中文新聞夾美議員英文訪談的片子，選了翻譯卻拿到純英文逐字稿）。現在改成把 whisper
    的分段稿當字幕文字送進同一組 AI 模板，與字幕路徑共用產出與命名規則。
    """
    phase_cb = phase_cb or _noop_phase
    from converters.audio import download_audio_mp3, transcribe_and_segment

    phase_cb("下載音軌" + (range_label(start_sec, end_sec) or ""))
    mp3_path, pre_clipped = download_audio_mp3(url, work_dir, vid,
                                               start_sec=start_sec, end_sec=end_sec)
    phase_cb("Whisper 轉錄中")
    transcript_text, segmented_text = transcribe_and_segment(mp3_path, work_dir, cfg,
                                                              language=whisper_lang,
                                                              start_sec=start_sec, end_sec=end_sec,
                                                              pre_clipped=pre_clipped,
                                                              phase_cb=phase_cb)

    char_count = len(re.sub(r"\s", "", transcript_text))

    if mode == "transcript" and subtitle_mode in ("translate", "bilingual"):
        # 翻譯／中英對照：把含時間軸的分段稿當「字幕」送進 AI，與字幕路徑共用模板
        subtitle_path = work_dir / f"{vid}.subtitle.txt"
        subtitle_path.write_text(segmented_text, encoding="utf-8")
        phase_cb("AI 整理中")
        return _run_ai_stage(
            mode="transcript", vid=vid, title=title, video_url=url,
            source_label=SOURCE_LABEL["whisper"],
            subtitle_rel_path=str(subtitle_path.relative_to(ROOT)),
            char_count=char_count, work_dir=work_dir, outputs_dir=outputs_dir, cfg=cfg,
            meta_source="whisper",
            template_override=(TRANSCRIPT_TRANSLATE_TEMPLATE if subtitle_mode == "translate"
                               else TRANSCRIPT_BILINGUAL_TEMPLATE),
            filename_suffix=({"translate": "-translated", "bilingual": "-中英對照"}[subtitle_mode]
                             + range_tag(start_sec, end_sec)),
            range_note=range_label(start_sec, end_sec),
        )

    if mode == "transcript":
        out_path = outputs_dir / f"{slugify(title)}.transcript{range_tag(start_sec, end_sec)}.md"
        note = range_label(start_sec, end_sec)
        header = (f"# {title}\n\n來源：{url}（字幕來源：{SOURCE_LABEL['whisper']}）"
                  f"{note}\n\n## 逐字稿\n\n")
        content = header + segmented_text
        out_path.write_text(content, encoding="utf-8")
        return {
            "outputMd": out_path.name,
            "content": content,
            "meta": {"title": title, "videoUrl": url, "source": "whisper"},
        }

    # summary 模式：把 whisper 全文當字幕文字，走 AI 摘要
    subtitle_path = work_dir / f"{vid}.subtitle.txt"
    subtitle_path.write_text(transcript_text, encoding="utf-8")
    phase_cb("AI 整理中")
    return _run_ai_stage(
        mode="summary", vid=vid, title=title, video_url=url,
        source_label=SOURCE_LABEL["whisper"],
        subtitle_rel_path=str(subtitle_path.relative_to(ROOT)),
        char_count=char_count, work_dir=work_dir, outputs_dir=outputs_dir, cfg=cfg,
        meta_source="whisper",
    )


def _run_ai_stage(mode, vid, title, video_url, source_label, subtitle_rel_path, char_count,
                   work_dir, outputs_dir, cfg, meta_source, template_override=None,
                   filename_suffix="", range_note=""):
    template_name = template_override or PROMPT_BY_MODE[mode]
    stem = slugify(title)
    output_rel = f"work/{vid}.{mode}{filename_suffix}-output.md"
    params = {
        "subtitle_path": subtitle_rel_path,
        "title": title,
        "video_url": video_url,
        "source": source_label + range_note,   # 讓產出的來源說明寫明只取了哪一段
        "output_path": output_rel,
    }
    content = run_prompt_to_file(template_name, params, output_rel, cfg, char_count)

    # summary 與 transcript 分開命名，避免同標題互相覆蓋（2026-07-11 實測踩到）；
    # 翻譯模式再加 -translated 尾碼，避免與「原文整理」版本互相覆寫（issue 5）
    out_path = outputs_dir / f"{stem}.{mode}{filename_suffix}.md"
    out_path.write_text(content, encoding="utf-8")

    # 翻譯稿會把外語原文丟掉，之後做「就地標註」時就只能叫 AI 回推原本說的英文字，
    # 可能填進影片根本沒說過的字（2026-12-18 使用者指出）。這裡把原文留一份在
    # work/ 當側錄，標註時可以兩份對讀。放 work/ 不放 outputs/，使用者的檔案清單不變。
    if filename_suffix.startswith("-translated"):   # 對照稿的英文本來就在檔案裡，不用側錄
        try:
            src_text = (ROOT / subtitle_rel_path).read_text(encoding="utf-8")
            (work_dir / f"{out_path.stem}.source.txt").write_text(src_text, encoding="utf-8")
        except OSError:
            pass          # 側錄失敗不影響正常產出，標註會自動退回回推模式

    return {
        "outputMd": out_path.name,
        "content": content,
        "meta": {"title": title, "videoUrl": video_url, "source": meta_source},
    }
