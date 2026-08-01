"""headless AI 封裝：呼叫使用者自己的 claude / codex CLI 做摘要與標點。

模式（比照 sanhui server.py :117-137）：
  claude:  ["claude", "-p", prompt, "--allowedTools", "Read", "Write"]
  codex:   ["codex", "exec", "--skip-git-repo-check", prompt]
兩者都在 cwd=專案根執行，讓 AI 用相對路徑 Read/Write work/ 底下的暫存檔。

長文本一律「寫 work/ 暫存檔＋prompt 給相對路徑叫 AI 用 Read 工具讀」，不塞 argv。
timeout 依文字量動態：max(900, chars/20) 秒。
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPTS_DIR = ROOT / "prompts"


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
    return content
