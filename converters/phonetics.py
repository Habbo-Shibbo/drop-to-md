"""音標守門：用 CMUdict（美式發音，約 12.6 萬詞）產生 IPA，不靠 AI 自由發揮。

為什麼要守門：AI 標錯中譯，使用者讀上下文還看得出怪；標錯音標卻完全看不出來，
會直接學到錯的唸法。CMUdict 是卡內基美隆的發音字典，查得到的字一律以字典為準，
查不到的（專有名詞、罕見字、字典沒收的屈折形）才留 AI 的版本。
比照 summarize.to_traditional／fix_annotation_spacing 的既有做法。

CMUdict 用 ARPAbet 記音並在母音後標重音（0 無／1 主／2 次），這裡轉成 IPA，
並用「最大節首」規則把重音記號放到音節開頭，而不是直接貼在母音前
（purview 要寫 /ˈpɝvjˌu/，不是 /pˈɝvjˌu/）。
"""
import re

_CMU = None


def _cmu():
    """載入 CMUdict。server 跑在系統 python（只用 stdlib），cmudict 裝在專案 venv，
    所以直接 import 會失敗——2026-12-14 實測就是這樣靜默退回、整份音標其實都是
    AI 寫的。這裡補一段把 venv 的 site-packages 掛進 sys.path 的後備路徑。
    真的載不到時回空字典（守門失效但不炸），並由 dict_loaded() 對外說明。"""
    global _CMU
    if _CMU is not None:
        return _CMU
    try:
        import cmudict
        _CMU = cmudict.dict()
        return _CMU
    except Exception:
        pass
    import sys
    from pathlib import Path as _P
    venv = _P(__file__).resolve().parent.parent / "venv" / "lib"
    for sp in sorted(venv.glob("python3.*/site-packages")):
        if str(sp) not in sys.path:
            sys.path.append(str(sp))
    try:
        import cmudict
        _CMU = cmudict.dict()
    except Exception:
        _CMU = {}
    return _CMU


def dict_loaded() -> bool:
    """CMUdict 是否真的載到了。守門失效時要讓呼叫端知道，不要默默放行。"""
    return bool(_cmu())


# ARPAbet → IPA（General American）
ARPA_TO_IPA = {
    "AA": "ɑ", "AE": "æ", "AH": "ʌ", "AO": "ɔ", "AW": "aʊ", "AY": "aɪ",
    "EH": "ɛ", "ER": "ɝ", "EY": "eɪ", "IH": "ɪ", "IY": "i", "OW": "oʊ",
    "OY": "ɔɪ", "UH": "ʊ", "UW": "u",
    "B": "b", "CH": "tʃ", "D": "d", "DH": "ð", "F": "f", "G": "ɡ", "HH": "h",
    "JH": "dʒ", "K": "k", "L": "l", "M": "m", "N": "n", "NG": "ŋ", "P": "p",
    # R 用 r 不用嚴式的 ɹ：字典與台灣慣用的 KK 音標都寫 r，寫 ɹ 讀者會覺得不是音標。
    "R": "r", "S": "s", "SH": "ʃ", "T": "t", "TH": "θ", "V": "v", "W": "w",
    "Y": "j", "Z": "z", "ZH": "ʒ",
}
VOWELS = {"AA", "AE", "AH", "AO", "AW", "AY", "EH", "ER", "EY",
          "IH", "IY", "OW", "OY", "UH", "UW"}

# 合法的英文節首子音串（IPA 形式）。重音記號只能往前移到合法節首之前，
# 否則 contact 會變成 ˈkɑˌntækt（應為 ˈkɑnˌtækt）。
LEGAL_ONSETS = {
    "pl", "bl", "kl", "ɡl", "fl", "sl", "pr", "br", "tr", "dr", "kr", "ɡr",
    "fr", "θr", "ʃr", "tw", "dw", "kw", "ɡw", "sw", "θw", "sp", "st", "sk",
    "sm", "sn", "sf", "pj", "bj", "kj", "ɡj", "fj", "vj", "mj", "nj", "lj",
    "hj", "spl", "spr", "str", "skr", "skw", "skj", "spj",
}


def arpabet_to_ipa(phones) -> str:
    """ARPAbet 音素串 → IPA，重音記號放在音節開頭。"""
    units = []  # (ipa, is_vowel, stress)
    for ph in phones:
        stress = ""
        if ph and ph[-1].isdigit():
            stress, ph = ph[-1], ph[:-1]
        ipa = ARPA_TO_IPA.get(ph)
        if ipa is None:
            continue
        is_vowel = ph in VOWELS
        if ph == "AH" and stress == "0":
            ipa = "ə"          # 非重音的 AH 是 schwa
        elif ph == "ER" and stress == "0":
            ipa = "ɚ"
        units.append([ipa, is_vowel, stress])

    out = []
    for i, (ipa, is_vowel, stress) in enumerate(units):
        if is_vowel and stress in ("1", "2"):
            mark = "ˈ" if stress == "1" else "ˌ"
            # 往前吃連續子音，取「仍是合法節首」的最長一段
            j = i
            while j > 0 and not units[j - 1][1]:
                j -= 1
            onset_start = i
            for k in range(j, i):
                # 以「音素個數」判斷，不能用字元數：tʃ／dʒ 是兩個字元的單一音素，
                # 用 len(字串)==1 會讓 churches 變成 tʃˈɝtʃɪz。
                if (i - k) == 1 or "".join(u[0] for u in units[k:i]) in LEGAL_ONSETS:
                    onset_start = k
                    break
            out.insert(len(out) - (i - onset_start), mark)
        out.append(ipa)
    return "".join(out)


def _sibilant_suffix(ipa: str) -> str:
    """規則變化的 -s 尾音：嘶音後 /ɪz/、清音後 /s/、其餘 /z/。"""
    if ipa.endswith(("tʃ", "dʒ")) or ipa[-1] in "szʃʒ":
        return "ɪz"
    return "s" if ipa[-1] in "ptkfθ" else "z"


def lookup(word: str):
    """查一個字的美式 IPA；查不到回 None。

    順序：完整形 → 去掉所有格／規則複數後查原形再補尾音 → 連字號取前段。
    注意不能用 rstrip("'s") 砍字尾：那會把 mistress's 砍成 mistre，
    也會把 antelopes 砍成 antelope 卻忘了補回 /s/（2026-12-14 實測踩到）。
    """
    w = (word or "").strip().strip(".").lower().replace("’", "'")
    if not w:
        return None
    d = _cmu()

    def ipa_of(key):
        return arpabet_to_ipa(d[key][0]) if (key in d and d[key]) else None

    ipa = ipa_of(w)
    if ipa:
        return ipa

    base = None
    if w.endswith("'s"):
        base = w[:-2]
    elif w.endswith("s") and len(w) > 3:
        base = w[:-1]
    if base:
        ipa = ipa_of(base)
        if ipa:
            return ipa + _sibilant_suffix(ipa)

    if "-" in w:
        # 複合字逐段查再接起來。原本只取前半段（hunter-gatherers → /ˈhʌntɚ/），
        # 那是給了一個錯的、不完整的音標，比不給還糟。
        parts = [ipa_of(x) for x in w.split("-") if x]
        return " ".join(parts) if parts and all(parts) else None
    return None


# A：英文在括號外（全英文逐字稿）— word（/ipa/ 中譯）
# 片語裡不重讀的功能詞。逐字查字典會讓每個字都帶主重音
# （keep it close to the family → ˈkip ˈɪt ˈkloʊs ˈtu ðə ˈfæməli），
# 但實際唸法只有內容詞重讀，而且主重音落在最後一個內容詞。
FUNCTION_WORDS = {
    "a", "an", "the", "to", "of", "in", "on", "at", "for", "from", "with",
    "by", "as", "and", "or", "but", "it", "its", "is", "are", "was", "were",
    "be", "been", "am", "he", "she", "they", "them", "him", "her", "his",
    "you", "your", "i", "me", "my", "we", "us", "our", "that", "this",
    "there", "into", "than", "then", "up", "out", "off", "over", "so",
}


def join_phrase_ipa(words, ipas) -> str:
    """把逐字查到的音標接成片語音標，並套上英語的片語重音。

    功能詞去掉重音記號；內容詞只有最後一個保留主重音 ˈ，前面的降成次重音 ˌ。
    keep it close to the family → ˌkip ɪt ˌkloʊs tu ðə ˈfæməli
    """
    content = [i for i, w in enumerate(words) if w.lower().strip(".,!?") not in FUNCTION_WORDS]
    last = content[-1] if content else len(words) - 1
    out = []
    for i, (w, ipa) in enumerate(zip(words, ipas)):
        if w.lower().strip(".,!?") in FUNCTION_WORDS:
            ipa = ipa.replace("ˈ", "").replace("ˌ", "")
        elif i != last:
            ipa = ipa.replace("ˈ", "ˌ")
        out.append(ipa)
    return " ".join(out)


_ANNOT_AFTER = re.compile(r"([A-Za-z][A-Za-z'’\-]*)\s*（([^（）]*)）")
# C：片語行 — ▸ fall through /fɔl θru/：說明
_IDIOM = re.compile(r"^(\s*▸\s*)([A-Za-z][A-Za-z'’\- ]*?)\s*(?:/[^/：]*/)?\s*：")
# B：英文在括號內（全中文逐字稿）— 中譯（word /ipa/）
_ANNOT_INSIDE = re.compile(r"（\s*([A-Za-z][A-Za-z'’\- ]*?)\s*(/[^/）]*/)?\s*）")


def fill_phonetics(text: str) -> str:
    """把就地標註裡的音標換成 CMUdict 的版本（查得到才換）。

    兩種標註版式都要處理：
      A 全英文逐字稿：magnate（/ˈmæɡnət/ 大亨）— 英文在括號外
      B 全中文逐字稿：大亨（magnate /ˈmæɡnət/）— 英文在括號內
    括號內既有的 /.../ 視為 AI 的猜測：字典查得到就覆蓋，查不到就原樣留著。
    """
    def sub_after(m):
        word, inner = m.group(1), m.group(2)
        rest = re.sub(r"^\s*/[^/]*/\s*", "", inner).strip()
        ipa = lookup(word)
        if not ipa:
            return m.group(0)          # 字典沒有，保留 AI 原樣
        return f"{word}（/{ipa}/ {rest}）" if rest else f"{word}（/{ipa}/）"

    def sub_inside(m):
        phrase = m.group(1).strip()
        words = phrase.split()
        ipas = [lookup(w) for w in words]
        if not words or not all(ipas):
            return m.group(0)          # 整串都查得到才動，免得半邊有音標半邊沒有
        return f"（{phrase} /{join_phrase_ipa(words, ipas)}/）"

    # 只處理正文。標題、來源行、引言裡的全形括號不是註解——2026-12-14 實測
    # 標題「…status games（就地標註版）」被當成註解，標成了 games（/ˈɡeɪmz/ 就地標註版）。
    def sub_idiom(m):
        phrase = m.group(2).strip()
        ipas = [lookup(w) for w in phrase.split()]
        words = phrase.split()
        if not ipas or not all(ipas):
            return m.group(0)
        return f"{m.group(1)}{phrase} /{join_phrase_ipa(words, ipas)}/："

    out = []
    for line in text.splitlines():
        if line.lstrip().startswith("▸"):
            # 片語行也要校正音標（使用者要求片語一律附音標），但只動 ▸ 到冒號
            # 這一段，後面的中文說明不碰。
            out.append(_IDIOM.sub(sub_idiom, line))
            continue
        if line.lstrip().startswith(("#", ">", "來源：")):
            out.append(line)
            continue
        line = _ANNOT_AFTER.sub(sub_after, line)
        line = _ANNOT_INSIDE.sub(sub_inside, line)
        out.append(line)
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


# 單字清單的表格列：| 單字 | 音標 | 中譯 |
_TABLE_ROW = re.compile(r"^(\s*\|\s*)([A-Za-z][A-Za-z'’\- ]*?)(\s*\|\s*)([^|]*?)(\s*\|)")


def fill_table_phonetics(text: str) -> str:
    """把單字清單表格第二欄的音標換成 CMUdict 的版本（查得到才換）。

    與 fill_phonetics 同一個理由：音標標錯讀者看不出來。這裡處理的是
    表格版式，第一欄是單字、第二欄是音標。查不到就保留 AI 原樣。
    """
    out = []
    for line in text.splitlines():
        m = _TABLE_ROW.match(line)
        if not m:
            out.append(line)
            continue
        word = m.group(2).strip()
        if word in ("單字", "---"):          # 表頭與分隔列
            out.append(line)
            continue
        words = word.split()
        ipas = [lookup(w) for w in words]
        if not words or not all(ipas):
            out.append(line)
            continue
        ipa = "/" + join_phrase_ipa(words, ipas) + "/"
        indent = m.group(1)[:len(m.group(1)) - len(m.group(1).lstrip())]
        out.append(f"{indent}| {word} | {ipa} |{line[m.end():]}")
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")
