# 配置说明（CONFIG）

本技能默认路径基于 Windows + WorkBuddy，脚本内的路径已改为通用写法（`~`、环境变量）。装到别的机器或系统前，按下面几项核对。

## 1. 安装位置

```
~/.workbuddy/skills/ai-weekly-review/
```

必须是这个目录名，脚本内部按它定位模板与脚本。

## 2. 需要替换的占位符

搜索全部文件，把下面的占位符换成你自己的值：

| 占位符 | 含义 | 示例 |
|:--|:--|:--|
| `<公司名>` | 你所在公司名，出现在业务事实与 slide 模板 | 某某汽车零部件 |
| `<负责人>` | 周报责任人姓名 | 张三 |
| `<看板A_app_id>` / `<看板B_app_id>` / `<看板C_app_id>` | 飞书妙搭应用 ID，用于拉 ERROR 日志 | `app_xxxxxxxxxxx` |
| `$SKILL_DIR` | 技能安装目录，默认 `~/.workbuddy/skills/ai-weekly-review` | 一般不用改 |
| `$OUTPUT_BASE` | 周报输出根目录 | `~/AI周报` |
| `$PY` | Python 解释器路径 | `python3` |
| `$WB_HOME` | WorkBuddy 数据目录 | `~/.workbuddy` |

改完执行一次自检：

```bash
grep -rn "<公司名>\|<负责人>\|<看板" ~/.workbuddy/skills/ai-weekly-review/
```

无输出即替换完毕。

## 3. 依赖

| 依赖 | 用途 | 是否必需 |
|:--|:--|:--|
| Python 3.13+ | 数据采集与汇总（**仅用标准库，无需 pip install**） | 必需 |
| `lark-cli` | 飞书侧数据（妙搭应用 / ERROR 日志 / 妙记 / 云文档） | 可选，缺失则该端数据留空并在报告内注明 |
| `slidep` | 生成 11 页 PPT | 必需 |
| `bash` | `.sh` 脚本 | 必需（Windows 走 git bash） |

## 4. 数据源路径

`scripts/collect_wb.py` 默认读：

```
~/.workbuddy/workbuddy.db          # 会话、用量、自动化状态
~/.workbuddy/projects/             # 会话明细 .jsonl
```

如果你的 WorkBuddy 数据目录不在默认位置，改脚本头部两个常量即可：

```python
DB = os.path.join(os.path.expanduser("~"), ".workbuddy", "workbuddy.db")
PROJECTS = os.path.join(os.path.expanduser("~"), ".workbuddy", "projects")
```

## 5. 飞书授权

`scripts/collect_lark.sh` 检测到 user token 过期会**退出码 2**。此时按 `SOP.md` 生成授权二维码，让用户扫码后再重跑。

首次需要申请的 scope（见 `SOP.md` 注释）：`docx:document:readonly`、`base:record:read`、`minutes:minutes.search:read`、`search:docs:read`、`spark:app:read` 等。

## 6. 模板文件后缀

`templates/slides/` 下是 `01.slide.md` ~ `11.slide.md`。**后缀带 `.md` 是为了通过技能市场（SkillHub）的文件类型白名单**，内容仍是 slidep 的 DSL，`slidep lint / upsert-dsl` 已实测可直接读取，不需要改名。

## 7. 每周定时

挂一条每周一早上触发的自动化，prompt 指向本技能即可，例如：

```
加载并严格执行 skill `ai-weekly-review`，生成上一周的 AI 使用周报（11 页 PPT）。
```

间隔 = 上周一 00:00 ~ 本周一 00:00（Asia/Shanghai）。
