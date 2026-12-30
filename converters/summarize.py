"""headless AI 封裝：呼叫使用者自己的 claude / codex CLI 做摘要與標點。

呼叫模式：
  claude:  ["claude", "-p", prompt, "--allowedTools", "Read", "Write"]
  codex:   ["codex", "exec", "--skip-git-repo-check", prompt]
兩者都在 cwd=專案根執行，讓 AI 用相對路徑 Read/Write work/ 底下的暫存檔。

長文本一律「寫 work/ 暫存檔＋prompt 給相對路徑叫 AI 用 Read 工具讀」，不塞 argv。
timeout 依文字量動態：max(900, chars/20) 秒。
"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPTS_DIR = ROOT / "prompts"


def to_traditional(text: str) -> str:
    """簡體守門：AI（尤其小模型讀外語來源時）偶爾違反 prompt 輸出簡體——
    用 venv 裡的 OpenCC（s2twp，含台灣用語）做確定性轉繁。2026-08-01 實測
    haiku 讀英文逐字稿出了整份簡體摘要，此守門為治本。
    對英文內容是 no-op；opencc 不在時原樣返回。"""
    venv_py = ROOT / "venv" / "bin" / "python"
    if not venv_py.exists():
        return text
    try:
        proc = subprocess.run(
            [str(venv_py), "-c",
             "import sys; from opencc import OpenCC; sys.stdout.write(OpenCC('s2twp').convert(sys.stdin.read()))"],
            input=text, capture_output=True, text=True, timeout=120,
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout
    except Exception:
        pass
    return text


def fix_annotation_spacing(text: str) -> str:
    """就地標註守門：全形括號後面若緊接英文字母，補一個半形空格。

    prompt 已明寫「括號後保留原本的空格」，但 2026-12-02 實測 14 處標註仍漏 1 處
    （loose（放養）upon），剝掉註解後英文單字會黏成 looseupon。這類確定性的格式
    要求不該靠模型自律，比照 to_traditional 做成守門。
    只處理「）＋英文字母」，）＋中文／標點／行尾一律不動。
    """
    return re.sub(r"）(?=[A-Za-z])", "） ", text)


def load_prompt_template(name: str) -> str:
    path = PROMPTS_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"找不到 prompt 模板：{name}")
    return path.read_text(encoding="utf-8")


def ai_timeout_for(char_count: int) -> int:
    """AI timeout 依文字量動態：max(1800, chars/3) 秒。

    逐字稿類任務輸出長度≈輸入長度（全文重寫），900 秒對 8 千字實測不夠（2026-07-11
    真跑被砍），故基準拉到 1800 並以 chars/3 隨量放大。這是上限不是預期時長。
    """
    return max(1800, int(char_count / 3))


def run_headless_ai(prompt: str, cfg: dict, timeout: int) -> subprocess.CompletedProcess:
    """呼叫 headless AI（engine 讀 config.json），cwd=專案根，讓相對路徑 Read/Write 生效。"""
    engine = (cfg or {}).get("engine", "claude")
    model = (cfg or {}).get("ai_model", "")  # 空字串＝用訂閱預設；可設 "haiku" 等省額度
    if engine == "codex":
        cmd = ["codex", "exec", "--skip-git-repo-check", prompt]
        if model:
            cmd = ["codex", "exec", "--skip-git-repo-check", "-m", model, prompt]
    else:
        cmd = ["claude", "-p", prompt, "--allowedTools", "Read", "Write"]
        if model:
            cmd += ["--model", model]
    return subprocess.run(cmd, capture_output=True, text=True, cwd=str(ROOT), timeout=timeout)


def run_prompt_to_file(template_name: str, params: dict, output_rel_path: str, cfg: dict,
                        char_count: int, phase_cb=None) -> str:
    """組 prompt（模板 + 參數置換）、呼叫 headless AI、驗證輸出檔存在，回傳輸出檔絕對路徑內容。

    params 必須含 output_path=output_rel_path（模板會引用 {output_path}）。
    phase_cb(str)：背景 job 進度回報用（Phase 10 async 化），可省略。
    """
    template = load_prompt_template(template_name)
    prompt = template.format(**params)
    timeout = ai_timeout_for(char_count)
    engine = (cfg or {}).get("engine", "claude")

    out_path = ROOT / output_rel_path
    if out_path.exists():
        try:
            out_path.unlink()
        except OSError:
            pass

    if phase_cb:
        phase_cb("AI 整理中")
    proc = run_headless_ai(prompt, cfg, timeout)

    if not out_path.exists():
        tail = (proc.stdout or proc.stderr or "")[-2000:]
        raise RuntimeError(f"AI（引擎 {engine}）未寫出檔案 {output_rel_path}。輸出：\n{tail}")

    content = out_path.read_text(encoding="utf-8")
    if not content.strip():
        raise RuntimeError(f"AI（引擎 {engine}）寫出的檔案是空的：{output_rel_path}")

    converted = to_traditional(content)
    if converted != content:
        content = converted
        out_path.write_text(content, encoding="utf-8")
    return content


_QUOTE_MAP = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "-", "\u2026": " ",
})


def _norm_quote(s: str) -> str:
    return re.sub(r"\s+", " ", s.translate(_QUOTE_MAP).lower()).strip()


def unverified_quotes(table_md: str, source_text: str) -> list:
    """找出單字清單裡「原文沒有這一句」的例句。

    例句欄要求一字不改地從原文複製，但 prompt 保證不了這件事，AI 很容易
    順手改寫成更通順的句子。改寫過的句子讀者看不出來，卻會以為原文就這樣寫。
    這裡做的只是回報，不動內容——誤判好過自作主張刪掉正確的句子。

    回傳 [(單字, 例句原文片段), ...]，全部對得上就是空的。
    """
    hay = _norm_quote(source_text)
    bad = []
    for line in table_md.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 4 or cells[0] in ("單字", "---") or set(cells[0]) <= set("-: "):
            continue
        en = re.split(r"<br\s*/?>", cells[3])[0].strip()
        # 切頭尾的 … 之後再比，省略號本來就代表句子被截過
        en = en.strip("\u2026. ")
        if len(en) < 8:
            continue
        if _norm_quote(en) not in hay:
            bad.append((cells[0], en))
    return bad
