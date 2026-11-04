#!/bin/sh
# 办公指令台 · 统一入口
#
#   ./run.sh ls                     看全部命令
#   ./run.sh panel                  开窗口化面板
#   ./run.sh doctor --fix           体检并补齐依赖
#   ./run.sh doc   merge a.docx b.docx -o 合集.docx
#   ./run.sh sheet query 台账.xlsx --sql "SELECT * FROM 台账"
#   ./run.sh slide new 大纲.md -o 汇报.pptx
#
# 优先用 skill 自带的 venv（三个 office 库装在那儿），退回系统 python3。

set -e
DIR=$(cd "$(dirname "$0")" && pwd)
SKILL_DIR="$DIR"

if [ -x "$SKILL_DIR/.venv/bin/python" ]; then
  PY="$SKILL_DIR/.venv/bin/python"
elif [ -x "$SKILL_DIR/.venv/Scripts/python.exe" ]; then
  PY="$SKILL_DIR/.venv/Scripts/python.exe"
else
  PY=""
fi

# 首次使用：自动把环境搭起来，别让用户卡在「ModuleNotFoundError」
if [ -z "$PY" ]; then
  case "$1" in
    ""|-h|--help|doctor|ls)
      ;;
    *)
      echo "首次运行，正在准备依赖环境（只装到本 skill 自己的目录里，不碰系统）…" >&2
      SYS_PY=$(command -v python3 || command -v python)
      if [ -z "$SYS_PY" ]; then
        echo "找不到 python3。装一个 Python 3.9+ 再来。" >&2
        exit 1
      fi
      "$SYS_PY" "$SKILL_DIR/scripts/doctor.py" --fix >&2 || {
        echo "环境准备失败。手动跑一次：$0 doctor --fix" >&2
        exit 1
      }
      if [ -x "$SKILL_DIR/.venv/bin/python" ]; then
        PY="$SKILL_DIR/.venv/bin/python"
      else
        PY="$SYS_PY"
      fi
      ;;
  esac
fi

if [ -z "$PY" ]; then
  PY=$(command -v python3 || command -v python)
fi

if [ -z "$PY" ]; then
  echo "找不到 python3。装一个 Python 3.9+ 再来。" >&2
  exit 1
fi

exec "$PY" "$SKILL_DIR/scripts/ofc.py" "$@"
