---
name: shenlun-daily-push
description: Daily Shenlun exam preparation digest for 2027 国考 and 江苏省考. Use when the user wants latest official commentary, theory, Jiangsu governance materials, rule-of-law content, WeChat public-account updates, or an 18:00 daily push-style digest for 申论备考.
---

# 申论每日推送

Generate a daily Shenlun preparation digest for 2027 国考 and 江苏省考. Prioritize official, theoretical, policy, governance, Jiangsu-local, and rule-of-law materials that can be converted into exam-ready arguments, expressions, and examples.

## Quick Start

1. Read `references/sources.md` for the source list and access rules.
2. Run the web-source collector:
   ```bash
   python3 scripts/collect_sources.py --days 2
   ```
3. For candidate articles, open and verify original pages before summarizing. Do not infer article content from titles alone.
4. Before WeChat public-account search, run the WeChat environment preflight:
   ```bash
   scripts/check_wechat_env.sh
   ```
   If `agent-browser` is missing, install it once:
   ```bash
   npm install -g agent-browser
   agent-browser install
   ```
5. For WeChat public-account updates, use `$wechat-search-weread` to search these accounts:
   - 江苏时代楷模发布厅
   - 人民论坛网
   - 学习时报
6. Format the final digest according to `references/output-format.md`.
7. Save the final Markdown digest into Obsidian with `scripts/save_digest.py`.

## Daily Workflow

### 1. Collect Web Sources

Run `scripts/collect_sources.py` first. It returns JSON with:

- `items`: candidate articles with `source`, `title`, `url`, `date`, `category`, and `reason`
- `source_status`: per-source access status
- `errors`: non-fatal failures

Default behavior:

- Collect items from the latest 48 hours.
- If a source has no recent item, keep up to 3 latest visible items as fallback.
- Keep at most 12 candidate items per source by default.
- Treat 中共江苏省委新闻网首页、`党员心语`、`大讲堂` as three separate exact sources from `references/sources.md`. Restrict each named-column result to that column. When `党员心语` or `大讲堂` has no article in the requested window, keep its latest 5 articles.
- If either zgjssw column returns HTTP 403, retry through `agent-browser` and preserve the existing browser session.
- Mark rule-of-law content as `法治专题` when titles contain terms such as `法治`, `依法`, `法规`, `司法`, `检察`, `法院`, `普法`, `营商环境`, or `基层治理`.

If a source cannot be accessed, report it as `未能访问` and continue with other sources.

### 2. Verify and Summarize

Open original pages for the most relevant items. Each article summary should be 2-4 sentences and emphasize:

- 问题意识: what governance problem is being addressed
- 政策表述: official wording worth accumulating
- 治理经验: actionable public-administration practices
- 江苏案例: province-local material for 江苏省考
- 可迁移话题: where the article can be reused in Shenlun writing

Do not fabricate details. If the full text is blocked or unavailable, summarize only the visible metadata and label it `需手动打开确认`.

### 3. Search WeChat Public Accounts

Use the installed `$wechat-search-weread` skill when searching public-account updates.

First run:

```bash
scripts/check_wechat_env.sh
```

Expected success signals:

- `agent-browser` is found in PATH.
- `agent-browser get cdp-url` returns a `ws://.../devtools/browser/...` URL.

If the command reports `agent-browser missing`, install it with:

```bash
npm install -g agent-browser
agent-browser install
```

Then rerun the preflight. If `agent-browser install` cannot download Chrome because of network restrictions, keep the CLI installed and try `agent-browser get cdp-url`; if it returns a CDP URL, the existing browser runtime is sufficient for this workflow.

Recommended query pattern:

```text
Use $wechat-search-weread to search the latest articles from the WeChat public account "<account name>" and return title, account, date, summary, and direct mp.weixin.qq.com link.
```

After each search, read links from `/tmp/urls.json` if that skill produced it. Do not copy truncated URLs from console output.

Place these results in `公众号更新线索`. If WeChat search requires QR login, show `/tmp/weread_qr.png` to the user and wait for login before continuing. If it cannot run after preflight and install attempts, state the exact blocker clearly and keep the section with `未能访问微信读书搜索`.

### 4. Compose the Digest

Use the fixed sections from `references/output-format.md`:

1. 要闻与政策风向
2. 法治专题
3. 理论评论与高分表达
4. 江苏省考本地素材
5. 公众号更新线索
6. 今日可积累金句
7. 可迁移申论话题
8. 来源链接

Keep the digest concise, useful, and exam-oriented. Prefer 6-12 high-quality items over a long undigested list.

### 5. Save To Obsidian

After composing the final Markdown digest, save it to:

```text
the directory configured by `OBSIDIAN_SHENLUN_DIR` (default: `~/Desktop/codex/申论`)
```

Use this command, passing the final digest on stdin:

```bash
python3 scripts/save_digest.py <<'EOF'
# 申论每日素材推送｜YYYY-MM-DD
...
EOF
```

The default filename is `申论每日素材推送-YYYY-MM-DD.md`. If a file for the date already exists, overwrite it with the latest complete version rather than appending duplicate sections.

## Automation Note

This skill does not schedule itself. To push every day at 18:00, create a Codex automation that invokes:

```text
Use $shenlun-daily-push to generate today's 2027 国考 and 江苏省考申论每日素材推送. Include web sources and use $wechat-search-weread for 江苏时代楷模发布厅、人民论坛网、学习时报. Save the final Markdown digest to the directory configured by OBSIDIAN_SHENLUN_DIR.
```

Use timezone `Asia/Shanghai`.
