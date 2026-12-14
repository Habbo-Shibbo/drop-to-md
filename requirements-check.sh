#!/bin/bash
# drop-to-md 環境檢查：檢查 venv markitdown / yt-dlp / whisper / tesseract(chi_tra) / pdftoppm / claude|codex
# 每項 OK/FAIL；全過 exit 0，任一 FAIL exit 1。

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_MARKITDOWN="$SCRIPT_DIR/venv/bin/markitdown"

pass=0
fail=0

check() {
  local label="$1"
  local ok="$2"
  local detail="$3"
  if [ "$ok" = "1" ]; then
    echo "[OK]   $label${detail:+ ($detail)}"
    pass=$((pass + 1))
  else
    echo "[FAIL] $label${detail:+ ($detail)}"
    fail=$((fail + 1))
  fi
}

# 1. venv markitdown
if [ -x "$VENV_MARKITDOWN" ]; then
  ver="$("$VENV_MARKITDOWN" --version 2>&1)"
  check "venv markitdown" 1 "$ver"
else
  check "venv markitdown" 0 "not found at $VENV_MARKITDOWN — 詳見 README.md「安裝指南」"
fi

# 1.5 venv cmudict（英文標註的音標來源；沒有只是退回 AI 推測）
if "$SCRIPT_DIR/venv/bin/python" -c "import cmudict" >/dev/null 2>&1; then
  check "venv cmudict（音標字典）" 1
else
  check "venv cmudict（音標字典）" 0 "venv/bin/pip install cmudict — 選配，沒有則音標改由 AI 推測"
fi

# 2. yt-dlp
if command -v yt-dlp >/dev/null 2>&1; then
  check "yt-dlp" 1 "$(yt-dlp --version 2>&1)"
else
  check "yt-dlp" 0 "brew install yt-dlp"
fi

# 3. whisper
if command -v whisper >/dev/null 2>&1; then
  check "whisper" 1 "$(command -v whisper)"
else
  check "whisper" 0 "brew install openai-whisper"
fi

# 4. tesseract + chi_tra
if command -v tesseract >/dev/null 2>&1; then
  tess_ver="$(tesseract --version 2>&1 | head -1)"
  check "tesseract" 1 "$tess_ver"
  if tesseract --list-langs 2>&1 | grep -q '^chi_tra$'; then
    check "tesseract chi_tra 語言包" 1
  else
    check "tesseract chi_tra 語言包" 0 "brew install tesseract-lang"
  fi
else
  check "tesseract" 0 "brew install tesseract"
  check "tesseract chi_tra 語言包" 0 "需先裝 tesseract"
fi

# 5. pdftoppm
if command -v pdftoppm >/dev/null 2>&1; then
  check "pdftoppm (poppler)" 1 "$(command -v pdftoppm)"
else
  check "pdftoppm (poppler)" 0 "brew install poppler"
fi

# 6. claude 或 codex CLI 至少其一
if command -v claude >/dev/null 2>&1 || command -v codex >/dev/null 2>&1; then
  found=""
  command -v claude >/dev/null 2>&1 && found="claude"
  command -v codex >/dev/null 2>&1 && found="${found:+$found, }codex"
  check "headless AI CLI (claude/codex 至少其一)" 1 "$found"
else
  check "headless AI CLI (claude/codex 至少其一)" 0 "需安裝 claude 或 codex CLI"
fi

echo ""

# mlx-whisper（選配）：Apple GPU 加速，實測比 CPU whisper 快約 13 倍
if [ -x "venv/bin/python" ] && venv/bin/python -c "import mlx_whisper" 2>/dev/null; then
  echo "[OK]   mlx-whisper（Apple GPU 加速，選配）"
else
  echo "[--]   mlx-whisper 未安裝（選配）：venv/bin/pip install mlx-whisper 可讓轉錄快約 13 倍"
fi
echo "通過 $pass 項，失敗 $fail 項"

if [ "$fail" -eq 0 ]; then
  exit 0
else
  exit 1
fi
