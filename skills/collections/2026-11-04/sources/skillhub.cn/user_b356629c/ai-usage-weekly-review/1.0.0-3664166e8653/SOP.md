# AI 使用周报 · 一页纸 SOP

> 每周一自动跑（automation `ab8497d1-2acc-4137-8b67-35ad249d45d3`），也可手动触发。
> 全文细节在 SKILL.md；本文只给命令序列与验收点。

## 命令序列（复制即用）

```bash
export PATH="/usr/bin:/bin:$PATH"
PY="$PY"
SK="$SKILL_DIR"

# ① 初始化（拿区间/周数/目录，已存在 pptx 会自动跳过保护）
bash $SK/scripts/init_report.sh
#   → 记下 START / END / WEEK / DIR

cd "$DIR"

# ② 扫 WorkBuddy
$PY $SK/scripts/collect_wb.py --start <START> --end <END> --out facts_workbuddy.json

# ③ 扫飞书（退出码 2 = 授权过期，走 ③-b）
bash $SK/scripts/collect_lark.sh <START> <END> . \
     "<看板A_app_id>,<看板B_app_id>,<看板C_app_id>"

# ③-b 授权过期时
#   lark-cli auth login --scope "docx:document:readonly docs:document.content:read \
#     drive:drive.metadata:readonly wiki:node:retrieve wiki:node:read base:app:read \
#     base:table:read base:record:read sheets:spreadsheet:read minutes:minutes.search:read \
#     minutes:minutes.artifacts:read vc:note:read im:message:readonly im:chat:read \
#     task:task:read spark:app:read search:docs:read" --no-wait --json
#   lark-cli auth qrcode "<verification_url>" --output lark-qr.png   # 必须先 cd 到工作目录
#   → present_files 二维码 → 停下等用户说"已授权"
#   lark-cli auth login --device-code <device_code> --json
#   → 重跑 ③

# ④ 汇总 + 累积趋势
$PY $SK/scripts/analyze.py --wb facts_workbuddy.json --lark facts_lark.json
```

## 出稿（11 页，逐页 lint 后写入）

```bash
NAME="AI使用周报_第<WEEK>周_<MMDD>"
for f in 01 02 03 04 05 06 07 08 09 10 11; do
  slidep lint "$NAME.pptx" --dsl-file "slides/$f.slide.md" 2>/dev/null | grep -a -o '{"ok".*'
done   # 每页 diagnostics 必须为空

for f in 01 02 03 04 05 06 07 08 09 10 11; do
  slidep upsert-dsl "$NAME.pptx" --dsl-file "slides/$f.slide.md"
done   # 改已有页必须加 --page-index N（0 起）

# 页数校验
$PY -c "import zipfile,re;z=zipfile.ZipFile('$NAME.pptx');print(len([n for n in z.namelist() if re.match(r'ppt/slides/slide\d+\.xml$',n)]))"
```

## 交付前验收清单

- [ ] 页数 = 11（zipfile 校验，不是目测）
- [ ] 每页 lint 零 diagnostic
- [ ] 第 03 页数字 = `analyze.py` 输出，未手改
- [ ] 第 06 页：看板写「已现场落地 + 跟踪中」，ERROR 分「区间内 / 截至今天」两栏，注明 50 条上限
- [ ] 第 06 或 11 页：三条 PAUSED 自动化逐条列出（每日汇总表备份 / 简历筛选 / 考勤异常推送）
- [ ] 第 05 页救火占比能从调用量推导，不能推导就只报绝对数
- [ ] 第 08 页注明五维是「本周实测推导，非行业统计值」
- [ ] 数据缺口已在对应页内注明（云文档缺权限、log 50 条上限等）
- [ ] present_files 打开 PPT，回复给三条核心判断 + 一句话结论
- [ ] 结论追加写入工作空间 `.workbuddy/memory/YYYY-MM-DD.md`

## 三条红线

1. **不碰用户正在预览的文件** —— init_report.sh 已加保护，改页必须带 `--page-index`
2. **不编造数字** —— 所有数字来自 facts_*.json 或 analyze.py
3. **看板不写"未修复"** —— 写「已现场落地 + 跟踪中」；报错分时段，不加戏
