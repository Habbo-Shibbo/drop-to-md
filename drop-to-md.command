#!/bin/bash
# 雙擊這個檔案就能啟動 drop-to-md。第一次可能要右鍵→打開（繞過 Gatekeeper）。
cd "$(dirname "$0")"
if [ -x "venv/bin/python3" ]; then
  venv/bin/python3 server.py
else
  python3 server.py
fi
