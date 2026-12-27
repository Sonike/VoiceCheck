#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
port="${VC_PORT:-8765}"
address="http://127.0.0.1:$port"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$PWD/.cache/uv}"
export XDG_CACHE_HOME="${XDG_CACHE_HOME:-$PWD/.cache}"
export HF_HOME="${HF_HOME:-$PWD/.cache/hf}"
export PYTHONDONTWRITEBYTECODE=1
umask 077
browser() {
  if [ "${VC_NO_BROWSER:-0}" != 1 ] && [ "$(uname -s)" = Darwin ]; then /usr/bin/open "$address"; fi
}
healthy() {
  curl -fsS --max-time 1 "$address/api/health" 2>/dev/null | grep -q '"voicecheck"'
}
if healthy && [ "${1:-}" != "--models" ]; then echo "VoiceCheck 正在运行 $address"; browser; exit 0; fi
runtime="$PWD/.venv"
if [ ! -x "$runtime/bin/python" ] || ! "$runtime/bin/python" -c 'import fastapi,langgraph,uvicorn,pypdf,numpy' >/dev/null 2>&1; then
  echo "首次启动将创建隔离环境并下载依赖。"
  lock=requirements.lock
  if [ "$(uname -sm)" = 'Darwin arm64' ]; then lock=requirements-mac.lock; fi
  if command -v uv >/dev/null; then
    export UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$PWD/.cache/python}"
    if [ ! -x "$runtime/bin/python" ]; then uv venv --python 3.12 "$runtime"; fi
    uv pip install --python "$runtime/bin/python" -r "$lock"
  elif command -v python3.12 >/dev/null; then
    python3.12 -m venv "$runtime"
    "$runtime/bin/python" -m pip install -r "$lock"
  else
    echo "请安装 uv 或 Python 3.12，再运行此文件。"; exit 1
  fi
fi
if [ "${1:-}" = "--models" ]; then
  "$runtime/bin/python" tools/models.py
  if healthy; then echo "本机模型已就绪，请刷新工作台。"; browser; exit 0; fi
fi
echo "VoiceCheck  $address"
echo "按 Control+C 停止。当前终端需要保持开启。"
if [ "${VC_NO_BROWSER:-0}" != 1 ] && [ "$(uname -s)" = Darwin ]; then
  (for n in {1..60}; do if healthy; then browser; break; fi; sleep 1; done) &
fi
exec "$runtime/bin/python" -m uvicorn voicecheck.app:app --host 127.0.0.1 --port "$port"
