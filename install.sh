#!/usr/bin/env bash
# 把 shortvideo-toolkit 和 asset-intake 两个 skill 装进 Claude Code（~/.claude/skills/），
# 装好依赖，检查环境，最后运行配置向导（项目文件夹、素材库、品牌要求、音效库）。可以重复运行（用来更新）。
#
# 用法：./install.sh [选项]
#   --library DIR    素材库位置（默认 ~/短视频素材库；不提问模式下使用）
#   --projects DIR   视频项目根目录（默认 ~/短视频项目；不提问模式下使用）
#   --link           用软链接安装：改仓库里的文件立即生效（适合自己改 skill）
#   --no-deps        不装 Python 依赖
#   --no-config      不运行配置向导（以后再运行 scripts/configure.py）
#   -y, --yes        不提问：配置用默认值或上面给的参数，品牌和音效先不设置
#   -h, --help       显示本说明
# 环境变量 CLAUDE_SKILLS_DIR 可以换安装位置（只用于测试；SKILL.md 里写的是 ~/.claude/skills）。
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="${CLAUDE_SKILLS_DIR:-${HOME}/.claude/skills}"
# 旧版本备份放在 skills 目录外面，否则 Claude Code 会把备份也当成同名 skill 加载
BACKUP="$(dirname "${DEST}")/skills-backup"
SKILLS=(shortvideo-toolkit asset-intake)
# 本机文件和文件夹：更新时保留，不进 git
LOCAL_FILES=(shortvideo-toolkit/config.json shortvideo-toolkit/brand.md shortvideo-toolkit/library/libraries.json asset-intake/config.json)
LOCAL_DIRS=(shortvideo-toolkit/brand)

LIBRARY="" PROJECTS="" LINK=0 DEPS=1 CONFIG=1 YES=0
while [ $# -gt 0 ]; do
  case "$1" in
    --library) LIBRARY="$2"; shift 2 ;;
    --projects) PROJECTS="$2"; shift 2 ;;
    --link) LINK=1; shift ;;
    --no-deps) DEPS=0; shift ;;
    --no-config|--no-init) CONFIG=0; shift ;;
    -y|--yes) YES=1; shift ;;
    -h|--help) sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "不认识的参数：$1（--help 看用法）" >&2; exit 1 ;;
  esac
done

say()  { printf '\n\033[1m%s\033[0m\n' "$*"; }
info() { printf '  %s\n' "$*"; }
warn() { printf '\033[33m  ! %s\033[0m\n' "$*"; }
die()  { printf '\033[31m  ✗ %s\033[0m\n' "$*" >&2; exit 1; }

printf '\033[1m短视频工具安装\033[0m\n'
info "一共 5 步：检查基础软件 → 装 Python 组件 → 装进 Claude Code → 检查环境 → 配置向导。"

# ---------------------------------------------------------------- 1. 系统依赖
say "1/5 检查基础软件"
[ "$(uname -s)" = "Darwin" ] || warn "目前只在 macOS 上测试过（入库功能用到 macOS 自带的 sips / textutil / mdls 和系统字体），其他系统可能有功能不能用"
command -v python3 >/dev/null || die "没有 python3。在「终端」里运行 xcode-select --install，装完再运行本脚本"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' || die "Python 版本太低（要 3.9 以上）：$(python3 --version)"
info "Python（运行所有脚本）：$(python3 --version)  $(command -v python3)"
if ! command -v ffmpeg >/dev/null || ! command -v ffprobe >/dev/null; then
  warn "没有 ffmpeg（处理视频和音频的基础工具，必须装）。安装方法："
  info "  1) 先装 Homebrew（macOS 的软件安装工具）：打开 https://brew.sh ，把首页那一行命令复制到「终端」运行"
  info "  2) 再运行：brew install ffmpeg"
  info "  3) 装好后重新运行 ./install.sh"
  die "缺少 ffmpeg"
fi
info "ffmpeg（处理视频和音频）：$(ffmpeg -version | head -1 | cut -d' ' -f1-3)"

# ---------------------------------------------------------------- 2. Python 依赖
say "2/5 安装 Python 组件（numpy、OpenCV、Pillow、scipy、faster-whisper 语音识别）"
if [ "${DEPS}" = 1 ]; then
  info "第一次装要下载几百 MB，需要几分钟……"
  PIP=(python3 -m pip install -q -r "${REPO}/requirements.txt")
  [ -n "${VIRTUAL_ENV:-}" ] || PIP+=(--user)
  if ! "${PIP[@]}"; then
    warn "安装失败。常见原因：Homebrew 的 Python 不允许直接装（提示 externally-managed-environment）。"
    warn "解决办法：建一个虚拟环境后重跑（之后也要在这个环境里启动 Claude Code）："
    warn "  python3 -m venv ~/.venvs/shortvideo && source ~/.venvs/shortvideo/bin/activate && ./install.sh"
    warn "网络慢可以加国内镜像：PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple ./install.sh"
    die "Python 组件没装好"
  fi
  info "已装好"
else
  info "跳过（--no-deps）"
fi

# ---------------------------------------------------------------- 3. 复制 skill
say "3/5 装进 Claude Code（${DEST}）"
mkdir -p "${DEST}"
TS="$(date +%Y%m%d_%H%M%S)"
for s in "${SKILLS[@]}"; do
  src="${REPO}/skills/${s}" dst="${DEST}/${s}"
  if [ -L "${dst}" ]; then
    rm "${dst}"
  elif [ -e "${dst}" ]; then
    mkdir -p "${BACKUP}"
    mv "${dst}" "${BACKUP}/${s}-${TS}"
    info "旧版本已备份到 ${BACKUP}/${s}-${TS}"
  fi
  if [ "${LINK}" = 1 ]; then
    ln -s "${src}" "${dst}"; info "${s} → 软链接到 ${src}"
  else
    cp -R "${src}" "${dst}"; info "${s} → 已装好"
  fi
done
# 从备份里拿回本机文件（配置、登记表、品牌要求和 logo）
for f in "${LOCAL_FILES[@]}" "${LOCAL_DIRS[@]}"; do
  s="${f%%/*}" old="${BACKUP}/${s}-${TS}/${f#*/}"
  if [ -e "${old}" ] && [ ! -e "${DEST}/${f}" ]; then
    mkdir -p "$(dirname "${DEST}/${f}")"; cp -R "${old}" "${DEST}/${f}"; info "保留你原来的设置：${f}"
  fi
done

# ---------------------------------------------------------------- 4. 环境检查
say "4/5 检查环境"
python3 "${DEST}/shortvideo-toolkit/scripts/check_env.py" --brief || warn "环境检查没跑完，看上面的报错"

# ---------------------------------------------------------------- 5. 配置向导
say "5/5 配置"
CONF="${DEST}/shortvideo-toolkit/scripts/configure.py"
if [ "${CONFIG}" = 0 ]; then
  info "跳过（--no-config）。以后运行：python3 ${CONF}"
elif [ "${YES}" = 1 ] || [ ! -t 0 ]; then
  ARGS=(-y)
  [ -n "${PROJECTS}" ] && ARGS+=(--projects "${PROJECTS}")
  [ -n "${LIBRARY}" ] && ARGS+=(--library "${LIBRARY}")
  python3 "${CONF}" "${ARGS[@]}"
  info ""
  info "已用默认设置。想一步步设置（包括品牌要求、音效库），运行：python3 ${CONF}"
else
  python3 "${CONF}"
fi
