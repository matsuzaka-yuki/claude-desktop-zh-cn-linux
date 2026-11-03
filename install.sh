#!/usr/bin/env bash
# Claude Desktop 中文补丁 —— Linux 一键入口（适配 ion-dist.asar 布局 / Claude 44.x）
#
# 用法:
#   ./install.sh                安装简体中文（会提示输入 sudo 密码）
#   ./install.sh zh-TW          安装繁體中文（台灣）
#   ./install.sh zh-HK          安装繁體中文（香港）
#   ./install.sh --restore      还原英文原版
#
# 详细说明见 README.md；Claude Desktop 升级覆盖后需重新运行本脚本。
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"

case "${1:-}" in
  --restore|uninstall)
    exec python3 "$DIR/linux_patch.py" uninstall
    ;;
  -h|--help)
    sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'
    exit 0
    ;;
esac

exec python3 "$DIR/linux_patch.py" install "${1:-zh-CN}"
