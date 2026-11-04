#!/usr/bin/env bash
# 初始化一期周报目录：算周数、复制模板、创建空白 PPTX
# 用法: bash init_report.sh [出报日期 YYYY-MM-DD，默认今天]
# 输出: 打印目录名与 pptx 路径
set -u
export PATH="/usr/bin:/bin:$PATH"

SKILL="${SKILL_DIR:-$HOME/.workbuddy/skills/ai-weekly-review}"
PY="${PY:-python3}"
BASE="${OUTPUT_BASE:-$HOME/AI周报}"
TODAY="${1:-$("$PY" -c "import datetime,zoneinfo;print(datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime('%Y-%m-%d'))")}"

# 上周一 / 本周一 / ISO 周数
RANGE="$("$PY" -c "
import datetime as d
t=d.datetime.strptime('$TODAY','%Y-%m-%d').replace(tzinfo=d.timezone(d.timedelta(hours=8)))
mon=(t-d.timedelta(days=t.weekday())).replace(hour=0,minute=0,second=0,microsecond=0)
last=mon-d.timedelta(days=7)
print(last.strftime('%Y-%m-%d'), mon.strftime('%Y-%m-%d'), last.isocalendar()[1], t.strftime('%m%d'))
")"
START="$(echo "$RANGE" | /usr/bin/awk '{print $1}')"
END="$(echo "$RANGE" | /usr/bin/awk '{print $2}')"
WEEK="$(echo "$RANGE" | /usr/bin/awk '{print $3}')"
MMDD="$(echo "$RANGE" | /usr/bin/awk '{print $4}')"

DIR="$BASE/AI使用周报_第${WEEK}周_${MMDD}"
NAME="AI使用周报_第${WEEK}周_${MMDD}"
mkdir -p "$DIR/slides"

# 安全保护：pptx 已存在时绝不重建（可能正被用户预览/编辑，覆盖会丢失未保存内容）
if [ -f "$DIR/$NAME.pptx" ]; then
  echo "⚠ 已存在 $DIR/$NAME.pptx，跳过创建与模板覆盖（保护用户可能正在预览的文件）"
  echo "   如需重做，请手动改名或删除后再运行"
else
  cp "$SKILL/templates/DESIGN.md" "$DIR/DESIGN.md"
  cp "$SKILL/templates/STORY.md" "$DIR/STORY.md"
  cp "$SKILL/templates/slides/"*.slide.md "$DIR/slides/"
  cd "$DIR" && slidep create "$NAME.pptx" >/dev/null 2>&1
fi

echo "START=$START"
echo "END=$END"
echo "WEEK=$WEEK"
echo "DIR=$DIR"
echo "PPTX=$DIR/$NAME.pptx"
