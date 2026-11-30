#!/usr/bin/env bash
# macOS / Linux 安装入口：找到 Python 3.9 以上的版本，交给 install.py。参数见 ./install.sh --help
# Windows 请双击 install.cmd（或在 PowerShell 里运行 install.ps1）。
for py in python3 python; do
  if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
    exec "$py" "$(dirname "$0")/install.py" "$@"
  fi
done
echo "没有找到 Python 3.9 以上的版本。" >&2
echo "  macOS：在「终端」里运行 xcode-select --install，装完再运行本脚本" >&2
echo "  Linux：sudo apt install python3 python3-pip" >&2
exit 1
