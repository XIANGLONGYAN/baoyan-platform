#!/usr/bin/env bash
# 采集飞书侧数据（bash 负责调 lark-cli，Python 负责解析）
# 用法: bash collect_lark.sh <start YYYY-MM-DD> <end YYYY-MM-DD> <outdir> [watch_app_ids 逗号分隔]
# 退出码: 0 成功 / 2 授权过期需重新授权
set -u
export PATH="/usr/bin:/bin:$PATH"

START="${1:-}"
END="${2:-}"
OUT="${3:-.}"
WATCH="${4:-}"
PY="${PY:-python3}"
# 脚本目录：优先用 SKILL_DIR 环境变量，否则按标准安装路径推断
# （本环境无 dirname 命令，故不采用 $(dirname $0) 写法）
HERE="${SKILL_DIR:-$HOME/.workbuddy/skills/ai-weekly-review}/scripts"
RAW="$OUT/raw"
mkdir -p "$RAW"

if [ -z "$START" ] || [ -z "$END" ]; then
  echo "用法: bash collect_lark.sh <start> <end> <outdir> [app_ids]"; exit 1
fi

echo "=== 1/5 检查授权 ==="
lark-cli auth status --json > "$RAW/auth.json" 2>/dev/null
"$PY" "$HERE/parse_lark.py" --check-auth --raw "$RAW/auth.json"
if [ $? -eq 2 ]; then
  echo ""
  echo "需重新授权，依次执行："
  echo "  lark-cli auth login --scope \"docx:document:readonly docs:document.content:read drive:drive.metadata:readonly wiki:node:retrieve wiki:node:read base:app:read base:table:read base:record:read sheets:spreadsheet:read minutes:minutes.search:read minutes:minutes.artifacts:read vc:note:read im:message:readonly im:chat:read task:task:read spark:app:read search:docs:read\" --no-wait --json"
  echo "  cd <工作目录> && lark-cli auth qrcode <verification_url> --output lark-qr.png"
  echo "  （用户扫码后）lark-cli auth login --device-code <device_code> --json"
  exit 2
fi

echo "=== 2/5 妙搭应用 ==="
lark-cli apps +list --ownership all --page-size 50 --as user --format json > "$RAW/apps.json" 2>/dev/null
APP_IDS="$("$PY" "$HERE/parse_lark.py" --app-ids --raw "$RAW/apps.json")"
if [ -n "$WATCH" ]; then
  APP_IDS="$(echo "$WATCH" | tr ',' ' ')"
fi
echo "待查日志应用: $APP_IDS"

echo "=== 3/5 应用 ERROR 日志 ==="
for id in $APP_IDS; do
  lark-cli apps +log-list --app-id "$id" --level ERROR --as user --format json > "$RAW/log_$id.json" 2>/dev/null
  printf "  %s done\n" "$id"
done

echo "=== 4/5 妙记 ==="
lark-cli minutes +search --start "$START" --end "$END" --owner-ids me --page-size 30 --as user --format json > "$RAW/minutes_owner.json" 2>/dev/null
lark-cli minutes +search --start "$START" --end "$END" --participant-ids me --page-size 30 --as user --format json > "$RAW/minutes_participant.json" 2>/dev/null

echo "=== 5/5 云文档 ==="
S_SEC="$("$PY" -c "import datetime,zoneinfo;print(int(datetime.datetime.strptime('$START','%Y-%m-%d').replace(tzinfo=datetime.timezone(datetime.timedelta(hours=8))).timestamp()))")"
E_SEC="$("$PY" -c "import datetime,zoneinfo;print(int(datetime.datetime.strptime('$END','%Y-%m-%d').replace(tzinfo=datetime.timezone(datetime.timedelta(hours=8))).timestamp()))")"
lark-cli drive +search --edited-since "$S_SEC" --edited-until "$E_SEC" --page-size 20 --as user --format json > "$RAW/docs.json" 2>/dev/null

echo "=== 汇总 ==="
"$PY" "$HERE/parse_lark.py" --raw-dir "$RAW" --start "$START" --end "$END" --out "$OUT/facts_lark.json"
