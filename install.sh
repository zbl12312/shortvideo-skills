#!/usr/bin/env bash
# 把 shortvideo-toolkit 和 asset-intake 两个 skill 装进 Claude Code（~/.claude/skills/），
# 生成本机配置，装 Python 依赖，新建一个空素材库，最后跑一遍环境检查。可以重复运行（用来更新）。
#
# 用法：./install.sh [选项]
#   --library DIR    素材库位置（默认 ~/短视频素材库）
#   --projects DIR   视频项目根目录（默认 ~/短视频项目）
#   --link           用软链接安装：改仓库里的文件立即生效（适合自己改 skill）
#   --no-deps        不装 Python 依赖
#   --no-init        不新建素材库
#   -y, --yes        不提问，全部用默认值或上面给的参数
#   -h, --help       显示本说明
# 环境变量 CLAUDE_SKILLS_DIR 可以换安装位置（只用于测试；SKILL.md 里写的是 ~/.claude/skills）。
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="${CLAUDE_SKILLS_DIR:-${HOME}/.claude/skills}"
# 旧版本备份放在 skills 目录外面，否则 Claude Code 会把备份也当成同名 skill 加载
BACKUP="$(dirname "${DEST}")/skills-backup"
SKILLS=(shortvideo-toolkit asset-intake)
# 本机文件：更新时保留，不进 git
LOCAL_FILES=(shortvideo-toolkit/config.json shortvideo-toolkit/brand.md shortvideo-toolkit/library/libraries.json asset-intake/config.json)

LIBRARY="" PROJECTS="" LINK=0 DEPS=1 INIT=1 YES=0
while [ $# -gt 0 ]; do
  case "$1" in
    --library) LIBRARY="$2"; shift 2 ;;
    --projects) PROJECTS="$2"; shift 2 ;;
    --link) LINK=1; shift ;;
    --no-deps) DEPS=0; shift ;;
    --no-init) INIT=0; shift ;;
    -y|--yes) YES=1; shift ;;
    -h|--help) sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "不认识的参数：$1（--help 看用法）" >&2; exit 1 ;;
  esac
done

say()  { printf '\033[1m%s\033[0m\n' "$*"; }
warn() { printf '\033[33m! %s\033[0m\n' "$*"; }
die()  { printf '\033[31m✗ %s\033[0m\n' "$*" >&2; exit 1; }
ask()  {  # ask 变量名 提示 默认值
  local __v="$1" __p="$2" __d="$3" __a=""
  if [ "${YES}" = 0 ] && [ -t 0 ]; then read -r -p "${__p} [${__d}]: " __a || true; fi
  printf -v "${__v}" '%s' "${__a:-${__d}}"
}

# ---------------------------------------------------------------- 1. 系统依赖
say "1/6 检查系统依赖"
[ "$(uname -s)" = "Darwin" ] || warn "目前只在 macOS 上测试过（asset-intake 用到 sips / textutil / mdls 和 macOS 系统字体），其他系统可能有功能不能用"
command -v python3 >/dev/null || die "没有 python3。macOS 运行 xcode-select --install，或 brew install python"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' || die "Python 版本太低（要 3.9+）：$(python3 --version)"
echo "  $(python3 --version)  $(command -v python3)"
if ! command -v ffmpeg >/dev/null || ! command -v ffprobe >/dev/null; then
  die "没有 ffmpeg / ffprobe。先装：brew install ffmpeg（没有 Homebrew 先看 https://brew.sh）"
fi
echo "  $(ffmpeg -version | head -1)"

# ---------------------------------------------------------------- 2. Python 依赖
say "2/6 Python 依赖"
if [ "${DEPS}" = 1 ]; then
  PIP=(python3 -m pip install -r "${REPO}/requirements.txt")
  [ -n "${VIRTUAL_ENV:-}" ] || PIP+=(--user)
  if ! "${PIP[@]}"; then
    warn "pip 安装失败。常见原因：Homebrew 的 Python 不允许装到系统环境（externally-managed-environment）。"
    warn "可以建一个虚拟环境后重跑：python3 -m venv ~/.venvs/shortvideo && source ~/.venvs/shortvideo/bin/activate && ./install.sh"
    warn "（用虚拟环境时，让 Claude Code 也在这个环境里启动，或把 python3 指到它。）"
    die "Python 依赖没装好"
  fi
else
  echo "  跳过（--no-deps）"
fi

# ---------------------------------------------------------------- 3. 复制 skill
say "3/6 安装 skill 到 ${DEST}"
mkdir -p "${DEST}"
TS="$(date +%Y%m%d_%H%M%S)"
for s in "${SKILLS[@]}"; do
  src="${REPO}/skills/${s}" dst="${DEST}/${s}"
  if [ -L "${dst}" ]; then
    rm "${dst}"
  elif [ -e "${dst}" ]; then
    mkdir -p "${BACKUP}"
    mv "${dst}" "${BACKUP}/${s}-${TS}"
    echo "  旧版本已备份：${BACKUP}/${s}-${TS}"
  fi
  if [ "${LINK}" = 1 ]; then
    ln -s "${src}" "${dst}"; echo "  ${s} → 软链接到 ${src}"
  else
    cp -R "${src}" "${dst}"; echo "  ${s} → 已复制"
  fi
done
# 从备份里拿回本机文件（配置、登记表、brand.md）
for f in "${LOCAL_FILES[@]}"; do
  s="${f%%/*}" old="${BACKUP}/${s}-${TS}/${f#*/}"
  if [ -f "${old}" ] && [ ! -e "${DEST}/${f}" ]; then
    mkdir -p "$(dirname "${DEST}/${f}")"; cp "${old}" "${DEST}/${f}"; echo "  保留本机文件：${f}"
  fi
done

# ---------------------------------------------------------------- 4. 本机配置
say "4/6 本机配置"
SVT_CFG="${DEST}/shortvideo-toolkit/config.json"
AI_CFG="${DEST}/asset-intake/config.json"
REG="${DEST}/shortvideo-toolkit/library/libraries.json"
if [ -f "${SVT_CFG}" ]; then
  echo "  已有 ${SVT_CFG}，不改"
else
  ask PROJECTS "视频项目放在哪（每条视频一个文件夹）" "${PROJECTS:-${HOME}/短视频项目}"
  python3 - "${SVT_CFG}" "${PROJECTS}" <<'EOF'
import json, sys
p, projects = sys.argv[1:]
json.dump({"_说明": "本机配置，不进 git。projects：项目根目录（环境变量 SVT_PROJECTS 优先）。", "projects": projects},
          open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
EOF
  echo "  写入 ${SVT_CFG}（projects = ${PROJECTS}）"
fi
if [ -f "${AI_CFG}" ]; then
  echo "  已有 ${AI_CFG}，不改"
else
  ask LIBRARY "素材库放在哪（可以是外置盘上的文件夹）" "${LIBRARY:-${HOME}/短视频素材库}"
  python3 - "${AI_CFG}" "${LIBRARY}" "${REG}" "${REPO}/skills/asset-intake/config.example.json" <<'EOF'
import json, sys
p, library, reg, example = sys.argv[1:]
d = json.load(open(example, encoding="utf-8"))
d.update(library=library, registry=reg)
d["_说明"] = "本机配置，不进 git。字段说明见 config.example.json。"
json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
EOF
  echo "  写入 ${AI_CFG}（library = ${LIBRARY}）"
fi
if [ ! -f "${REG}" ]; then
  cp "${REPO}/skills/shortvideo-toolkit/library/libraries.example.json" "${REG}"
  echo "  新建空的素材库登记表 ${REG}"
fi

# ---------------------------------------------------------------- 5. 素材库
say "5/6 素材库"
if [ "${INIT}" = 1 ]; then
  python3 "${DEST}/asset-intake/scripts/intake.py" init
else
  echo "  跳过（--no-init）。以后要建：python3 ${DEST}/asset-intake/scripts/intake.py init"
fi

# ---------------------------------------------------------------- 6. 环境检查
say "6/6 环境检查"
python3 "${DEST}/shortvideo-toolkit/scripts/check_env.py" || warn "环境检查没跑完，看上面的报错"

cat <<EOF

$(say "装好了。")
- 在 Claude Code 里直接说需求就行，比如“用这几个素材剪一条竖屏短视频”“把这个文件夹的素材整理进素材库”。
- 语音转写第一次用时会自动下载 Whisper 模型（small 约 500MB）。脚本默认走国内镜像 hf-mirror.com；
  在国外想直连，先 export HF_ENDPOINT=https://huggingface.co
- 可选：品牌要求  → cp ${DEST}/shortvideo-toolkit/brand.example.md ${DEST}/shortvideo-toolkit/brand.md 再改
- 可选：音效库    → 改 ${AI_CFG} 的 sfx，再运行 python3 ${DEST}/asset-intake/scripts/intake.py sfx-scan
- 可选：在线找歌  → 自装 go-music-dl，见 ${DEST}/shortvideo-toolkit/docs/在线找歌.md（注意版权）
EOF
