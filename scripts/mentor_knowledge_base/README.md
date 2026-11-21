# 导师知识库离线工具

供项目成员维护、审阅和移交以 JSONL 为主的导师知识库。运行环境为 Python 3.10 或更新版本，使用标准库。

## 交付数据

在有项目数据访问权限的团队交付目录中，正式档案和评价按以下文件关联。

| 文件 | 关联键与用途 |
| --- | --- |
| `导师知识库.jsonl` | 每行一位导师，v2。以 `id` 唯一定位，保存身份、公开学术信息、证据链接和评价摘要 |
| `导师详情.jsonl` | 阅读用文件。每行是一位导师的完整档案，附 `reviews` 数组，可直接按 `id` 查询 |
| `导师分类索引.jsonl` | 每行 11 字段，`mentor_id` 与主库一一对应。支持学校、院系和多学科浏览 |
| `导师评价索引.jsonl` | `source` 加 `source_review_id` 唯一定位。用 `mentor_id` 关联主库，记录评价来源和原件定位 |
| `导师评价来源.jsonl` | 用导师 ID、来源和来源导师 ID 关联评价索引 |
| 官网师资与年度招生证据 | 官网目录用于建档核验，年度证据用年份和招生单位等标识。SQLite 和 JSONL 由团队数据包提供 |
| 课题组样本与图谱 | 图谱用导师主库与经核验的关系样本重建，支持离线浏览，补录成员单独标识 |
| 评价原件 | 交付目录的 `attachments/` 存放原工作簿。用包根的相对路径、工作表和物理行号回查 |

记录以 UTF-8 JSONL 保存，每行一个对象。主库的 `review_evidence` 均带状态、提示、索引条数和来源列表。缺少本地评价时提示「未找到对应导师评价信息，可联网搜索」。导师档案用于事实和出处的检索，展示按学科、院系和姓名组织。评价质量分级由评价侧后续定义。

## 一次读取导师档案和评价

图谱用导师 ID 或已核验的官网个人主页匹配课题组成员。即使主页相同，导师 ID 和已知院系均有冲突时，也须核对身份。存在未解决的同名或身份冲突时，该课题组标为「待核对」，不生成成员关系。构建命令列出待核对的课题组 ID，图谱内嵌数据的 `pending_groups` 保存待核成员及出处。

直接读取数据包里的 `导师详情.jsonl`。每条记录保留主库字段，并附上按 `mentor_id` 关联的完整评价索引条目，含原件定位。有评价时可以直接读到条目，暂无评价时 `reviews` 为 `[]`，沿用档案中的提示。原文可按条目给出的链接或附件位置回查。

待增量脚本成功后，重新生成详情：

```shell
python scripts/mentor_knowledge_base/build_mentor_details.py --data-dir DATA_DIR
```

生成器核对唯一导师 ID、评价索引唯一键及每位导师的评价计数。日常修改使用正式主库和评价索引。

## 增量更新

把数据解压到本地受控目录。搜索结果经身份及出处确认后，整理成 JSONL 并运行：

```shell
python scripts/mentor_knowledge_base/update_mentor_kb.py discoveries.jsonl --data-dir DATA_DIR --check
python scripts/mentor_knowledge_base/update_mentor_kb.py discoveries.jsonl --data-dir DATA_DIR
```

| `type` | 必填信息与能力 |
| --- | --- |
| `source` | 已有导师 ID、姓名、机构、来源标签和 URL。追加出处 |
| `review` | 已有导师 ID、姓名、机构、来源标识、来源导师 ID、评价 ID 和 URL。去重后同步评价索引、主库摘要及分类索引计数 |
| `mentor` | 姓名、机构、院系和官网个人页。还需指定 `--official-db`，指向带 `official_directory_teachers` 的官网目录 SQLite，并提供分类索引。按现有 `N` 哈希规则创建导师档案和分类行 |

同批建档和加评价时，先投递 `mentor` 行，再投递 `review` 行。CAR 只接受已登记的固定工作簿版本，保留 `source_locator.sheet` 和 `source_locator.row`。示例格式和回归数据在 [验收脚本](test_offline_tools.py) 中生成，使用合成身份。投递方需先查证源文件和身份归属。

小红书转换处理已完成逐条归属复核的评论。清单列出 `expansion_mentor_id`、主库 `mentor_id`、`name`、`institution`、`note_id`、`version` 和 `source_comment_id`。

```shell
python scripts/mentor_knowledge_base/import_xhs_reviews.py snapshot.json approvals.jsonl discoveries.jsonl --data-dir DATA_DIR
```

默认生成增量 JSONL 并预检。加 `--apply` 后写入指定数据目录。批次未核对的原始抓取结果留在待审。用新路径保存 `discoveries.jsonl`。

写入端使用单写入锁及每文件原子替换。数据读取方在脚本成功后读取整组文件。中断时确认原进程已经退出，移除残留锁并重放原批次。相同批次重跑无净新增。

## 图谱与回归

在隔离数据目录中，把 `build_mentor_atlas.py` 与主库及 `课题组核验样本.json` 放在一起后运行，得到内嵌数据和主库哈希的 `导师知识图谱.html`。用浏览器直接打开即可。

```shell
python -m unittest discover -s scripts/mentor_knowledge_base -p 'test_*.py' -v
```

上述工具在项目成员本地运行。工作台在线导入、自动调度和数据访问授权待接入。
