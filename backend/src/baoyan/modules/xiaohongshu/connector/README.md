# 小红书 MCP 接入

实现目标：让API模型调用小红书的通用读取能力。没有加入保研关键词、推荐规则、定时采集、数据库或业务Agent编排。

接入链路：用户任务 → 模型function calling → Python连接器 → 官方MCP客户端协议 → 锁定的小红书MCP服务 → 小红书。

## 复用与边界

- 采集服务复用 [xpzouying/xiaohongshu-mcp v2.7.0](https://github.com/xpzouying/xiaohongshu-mcp/tree/v2.7.0)。发布文件的SHA256和源码提交记录在 `upstream.json`；下载的程序及登录状态放入Git忽略目录。
- MCP传输复用官方Python SDK 2.2.0，不自行实现JSON-RPC、SSE或网页爬取。
- 示例复用OpenAI Python SDK 3.24.0的Chat Completions/function calling。模型和API地址由调用方配置，不硬编码供应商或型号。
- 模型获得 `xhs_check_login`、`xhs_search`、`xhs_read_note`。二维码登录是本地操作入口，不在模型工具列表中。
- 上游本身还包含发布等工具；本项目的模型桥接只开放上述三项读取能力。若直接把上游所有工具交给其他代理，其权限范围不同。

## 首次准备

以下命令从仓库根目录运行。需要Python 3.12或以上、uv和curl。本地服务管理脚本支持macOS ARM64、Linux AMD64；连接器也可连接由其他方式运行的兼容服务。

```bash
uv sync --project backend --extra model --frozen
python3 scripts/xhs_service.py install
python3 scripts/xhs_service.py start
python3 scripts/xhs_service.py status
```

若本机Python证书环境影响uv下载，可使用其系统证书选项 `--native-tls`。不要关闭TLS校验。

安装脚本从上游GitHub发布页下载并核对SHA256。上游首次启动还会下载它自己的内置浏览器，保存到系统用户缓存；启动返回 `starting` 时需等待 `status` 中的 `health` 变成true。不要把 `starting` 当成已可用。

启动器只绑定 `127.0.0.1:18060`，生成随机访问令牌并写入私有 `var/xhs-mcp/auth_token`。Cookie显式写入 `var/xhs-mcp/cookies.json`。不会导入用户日常浏览器的Cookie，也不修改全局MCP配置。

## 本机扫码登录

```bash
uv run --project backend --frozen baoyan-xhs login
```

命令会将真实二维码保存为私有 `var/xhs-mcp/login.png`，输出文件路径。用小红书App扫码；上游登录会话约4分钟有效。随后检查：

```bash
uv run --project backend --frozen baoyan-xhs status
```

状态明确区分logged_in、not_logged_in和unknown。出现验证或登录异常时由操作者处理；连接器不尝试绕过验证，也不自动循环重试。

## 不接模型也可以验证工具

查看工具定义不会访问小红书：

```bash
uv run --project backend --frozen baoyan-xhs tools
```

完成登录后，可以自行选择关键词执行一次搜索与首篇详情读取：

```bash
uv run --project backend --frozen baoyan-xhs search '你的关键词' --limit 3 --read-first
```

搜索只取上游当前页，limit是本地返回数量限制，不是平台分页。没有取得详情不能视为已读笔记。图片只返回链接，本版本不做OCR或视觉分析；评论按需返回初始页的有限条目，不自动滚动全量加载。

## 让API模型调用

通过环境变量或项目根目录不提交的 `.env` 设置：

```dotenv
MODEL_API_BASE=https://你的兼容服务地址/v1
MODEL_API_KEY=你的密钥
MODEL_NAME=你的模型名称
```

密钥只保存在本机配置，不在聊天、提交记录或命令参数中填写。若使用 `.env`，可由uv显式加载：

```bash
uv run --project backend --extra model --frozen --env-file .env python backend/examples/xhs_api_model.py '先检查小红书是否已登录'
```

如果变量已在环境中，则省略 `--env-file .env`。服务应支持Chat Completions的function calling；其他模型协议需要另加适配，不承诺所有标称兼容接口均已验证。

示例的默认预算为6次模型请求、12次工具请求；工具串行执行。未知工具、写操作、格式错误、超预算或上游错误都会得到明确处理。它只打印最终回答或简短状态，不打印完整对话记录。

模型SDK需要运行环境能够访问其服务；如果本机需要系统证书，配置受信任的CA文件或系统证书支持，不使用不验证证书的客户端。

## Python调用

```python
import asyncio
from baoyan.modules.xiaohongshu.connector import XiaohongshuClient

async def main():
    async with XiaohongshuClient.from_env() as client:
        tools = client.tool_definitions()  # Chat Completions工具声明
        result = await client.call_tool('xhs_search', {'keyword': '你的关键词', 'limit': 3})
        if result['ok']:
            for note in result['data']['notes']:
                if note['can_read_detail']:
                    detail = await client.call_tool('xhs_read_note', {'note_ref': note['note_ref']})
                    print(detail)
                    break

asyncio.run(main())
```

`note_ref`只在同一个client上下文有效。搜索取得的`xsecToken`仍只在连接器内存中用于后续详情调用，不写入日志或错误文本。用户点击的原文链接会带上这个笔记级参数和`xsec_source=pc_search`，否则小红书网页打不开笔记。账号令牌、正文和图片地址里的 token 仍然去掉。`xsec_token`会过期，也不能从笔记 ID 重新生成；旧的无参数链接需要重新检索。`note_ref`不是永久数据库 ID。

远程MCP必须使用HTTPS。若自定义服务，可设置 `XHS_MCP_URL` 和 `XHS_CONNECTOR_TOKEN` 或 `XHS_CONNECTOR_TOKEN_FILE`；本机启动器生成的令牌只对回环地址自动加载，不自动发送给远程服务。`XHS_TIMEOUT_SECONDS`控制调用超时，默认180秒。

## 验证与当前限制

隔离试跑可用 Python 直调 `read_note_to_comment_end(note_ref)`。此入口需要在锁定的上游 v2.7.3 源码应用同目录的 `comment-end-of-list-upstream.patch` 后构建、启动独立采集器。它去除固定评论条数与回复展开阈值，保留请求超时及滚动次数保护；没有确认一级评论到末尾时报告失败，回复覆盖逐楼层标记。默认模型工具仍采用首批读取。

配置好隔离 MCP 连接并登录后，从仓库根目录执行：

```bash
uv run --project backend --frozen python backend/examples/verify_comment_pagination.py "学校全称" "导师姓名" "笔记ID"
```

脚本对同一笔记比较首批与读到末尾的条数、回复覆盖及耗时，不调用模型。普通应用部署不会替换独立安装的采集器，本试跑入口也未接入网页工作台。

```bash
uv run --project backend --extra model --frozen pytest backend/tests/test_xhs_client.py backend/tests/test_xhs_model.py
```

测试覆盖真实SDK协议往返、模型function calling序列化、上游响应适配、错误、参数范围与token隔离；测试使用合成数据和内存传输，不消耗真实模型额度。

2026-10-06已完成开发机真实扫码登录、3条关键词搜索结果和1篇笔记详情读取（159字正文、9张图片链接，未识别图片内容）。登录检查首次遇到上游页面加载超时，复测成功。付费模型端到端效果仍待配置后验证；离线测试数据不代表真实小红书结果。

在此连接器之上，现已增加[小红书查询模块 v0.1](../README.md)，提供业务API、持久任务、Skill加载及带来源的研究流程。本文件只描述底层工具接入。

停止本项目启动的服务：

```bash
python3 scripts/xhs_service.py stop
```

脚本核对PID与具体程序命令，避免停止无关进程。私有状态和缓存不进入Git。

## 参考

- [锁定版本的MCP工具声明](https://github.com/xpzouying/xiaohongshu-mcp/blob/v2.7.0/mcp_server.go)
- [锁定版本的输出处理](https://github.com/xpzouying/xiaohongshu-mcp/blob/v2.7.0/mcp_handlers.go)
- [官方Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk)
- [OpenAI function calling文档](https://developers.openai.com/api/docs/guides/function-calling)

## 可选的Codex内测引擎

设置MODEL_PROVIDER=codex并配置可执行的CODEX_BINARY后，可沿用相同Python工具循环，不必提供模型API Key。Codex本身只输出文本或结构化工具提议，真实调用仍由本连接器的读取允许列表处理；运行机器需由操作者先完成CLI登录。服务部署、权限限制和当前云端验收范围见[模块说明](../README.md)。API方式保持兼容。


2026-11-04锁定版本由v2.5.5升级为官方v2.7.0，保留同一账号、鉴权和私有监听地址。旧版在真实HTTPS验收中两次搜索60秒超时，即使登录检查成功；HTTP诊断可取得国内搜索页。v2.7.0改为等待本次搜索响应和结果状态，避免旧版DOM稳定等待及旧页面结果问题，见[发布说明](https://github.com/xpzouying/xiaohongshu-mcp/releases/tag/v2.7.0)和[搜索实现](https://github.com/xpzouying/xiaohongshu-mcp/blob/v2.7.0/xiaohongshu/search.go)。升级程序按官方release digest校验；升级后的真实HTTPS关键词总结与自主调研已分别验收通过，各取得1篇正文及带出处回答；不将版本升级本身当成采集成功。


## 学生评价评论循环

backend/examples/comment_agent_loop.py 运行独立试跑循环。--targets 指定学校全称、导师姓名、原帖 ID 三元组的 JSON 数组，--output-dir 指定状态目录，--private-dir 指向试跑采集器 token 和缓存目录。模型使用本机配置窗口及 DPAPI 保存配置。--env-file 仅作为旧命令参数兼容保留。

每帖按首次响应顺序选取最多 10 条评论，楼中楼计入同一上限，然后切换帖子。模型依据所选评论判断，父评论用于指向定位。初始响应可能含更多数据，模型输入受 10 条上限约束。循环关闭滚动，记录实际读取范围。

DeepSeek 判断目标归属和亲历依据，程序核对引用是否存在。模型提出检索词时保留学校全称和姓名前缀，执行一次搜索探针并记录候选。累计判断写入私有 JSONL，修正规则从 comment-lessons.json 读取。模型判断保留身份未核实状态。网页工作台接入尚待实现。

分析未通过完整性校验时，使用同一组 `--targets`、`--output-dir` 和 `--private-dir` 参数重新运行 `comment_agent_loop.py` 即可重试分析。续跑先校验缓存结果，失败结果及校验错误保存在状态文件的 `failed_evaluations`，历次模型用量保留在 `model_usage`。已校验成功的分析继续复用，补充搜索失败时继续未完成的搜索步骤。 同一目标重新分析后，原子替换判断文件中该学校、导师和帖子的全部判断。已有重复条目按评论 ID 保留该目标最后写入的判断。启动去重和判断更新共用私有目录中的跨进程锁。并行任务使用独立的输出目录保存各自的运行状态。

### GPT Judge 与人工金标

Windows 本地入口 `py -3 backend/examples/judge_cached_comments.py --configure` 打开 GPT Judge 专用配置窗口，填写 API 地址、`gpt-6.1-sol` 及 Key。配置由 DPAPI 保存到 `%LOCALAPPDATA%/BaoyanAgent/xhs-gpt-judge.dpapi`。Responses 请求通过 developer/user 消息传入规则和样本，思考强度 medium，store=false。该消息形式已用于当前网关的兼容性验证。

```powershell
py -3 backend/examples/judge_cached_comments.py --session-dir '\\wsl.localhost\Ubuntu-24.04\home\guo\.local\share\xhs-comment-pilot' --output-dir 'C:\path\to\private\judge-output'
```

从既有完整采集且评估完成的帖子读取每帖前十条，回复计入上限。Judge 独立评估原始评论，再与 DeepSeek 比较。DeepSeek 比较结果优先使用 `filter-regression.json` 中已完成的修正后判断，其余沿用原批次判断，每条记录保存实际来源。输入及提示词哈希用于恢复检查，已完成帖子可续跑跳过。逐次保存服务商回报模型、用量、失败类型及 HTTP 状态。失败最多尝试两次，认证或余额错误立即留下断点。

Judge 给出归属、0 至 5 的质量分、引用、亲历依据及同帖重复项。高质量候选要求目标归属 confirmed、质量至少 4、标签 student 或 lead、原文引用有效且有归属依据，并排除重复。跨帖仅对同目标的完全相同文本去重，跨帖语义去重待后续验收。

输出包括 `gpt-judge-status.json`、`judge-review-data.json`、`GPT高质量候选人工复核.md` 和 `评论金标与偏好复核.html`。HTML 仅包含通过 Judge 的候选，A/B 顺序按记录稳定打散，默认隐藏模型名。全部判断保存在私有 JSON 中供工程排查。人工标签和偏好在浏览器本地保存，点击导出得到 JSON。确认后的人工标签可通过下列命令进入 `human-gold.json`，偏好进入 `human-preferences.json`，暂无法判断与待确认条目保留在复核文件。

```powershell
py -3 backend/examples/judge_cached_comments.py --session-dir 'C:\path\to\session' --output-dir 'C:\path\to\private\judge-output' --import-review 'C:\path\to\评论人工复核结果.json'
```

真实评论、模型结论、复核结果及 Key 配置均放在私有本地目录。人工金标标签表示用户确认的筛选决定，评论中的身份和事实另需来源核实。

### GPT 引导的新帖探索

Windows 本地运行 `py -3 backend/examples/gpt_comment_explorer.py`，自动读取上述 GPT 配置，通过标准输入传给 WSL worker。使用既有独立采集器和账号会话锁，串行访问，接口完成后至少间隔十秒。登录检查有效但搜索安全验证时保存断点，操作者完成同会话验证后重跑。

探索从原始 `state.json` 的首批二十七位导师中，给 GPT 提供学校、院系、研究方向及已发现正文线索，选三位导师并各拟两条查询。每次搜索由 GPT 挑选最多两篇合理关联帖子，单批最多评估八个导师与帖子组合。每帖前十条含回复，保留原呈现顺序。结果保存在私有会话目录 `gpt-exploration/`。

筛选与后续 Judge 使用各自新的 GPT 请求，Judge 只读取原证据。探索候选要求两次均判定目标归属 confirmed、质量至少3分、student或lead、引用有效、有归属依据且非重复。明确归属且包含具体导师信息的转述可以作为待核实线索，亲历依据影响 student 标签和更高评分。原批次4分高质量口径保留在历史报告中，当前探索采用3分有用线索口径。通过项在 status.json 的 accepted 中保存，人工页面仅应接收这些候选。

## 评论批次采集与续跑

本地批量采集与评估入口为 `py -3 backend/examples/comment_workflow.py`，从仓库根运行。首次配置窗口预填 DeepSeek-V4 Pro，配置用 Windows 当前用户 DPAPI 加密保存在 `%LOCALAPPDATA%/BaoyanAgent/xhs-model-config.dpapi`，后续自动读取。Key 通过子进程标准输入传入 WSL。当前入口使用本机 Ubuntu-24.04、原私有采集目录和 Python 环境。工作清单最多三十篇，包含历史已评估或身份待核的笔记，去重后保存；重复启动沿用原清单。完整清单遍历后，重启会优先评估缓存完整样本并跳过采集缺口。

更换配置运行 `py -3 backend/examples/model_session_config.py`；清除保存配置运行 `py -3 backend/examples/local_model_credentials.py --clear`。DPAPI 配置依赖当前 Windows 用户环境。

每篇按原关键词搜索，找不到时用原帖标题补查一次，完整采集后评估前十条评论（含回复）。采集数据与模型结论分别保存，逐条 JSON 解析失败保留待评估并继续，平台验证与限频暂停采集。DeepSeek 输出预算为 8192，截断与 JSON 解析失败记录结束原因及用量。完整评论读取超时为六百秒，单帖达到上限留作未完成，再继续其他目标。状态与用量在私有目录 `overnight-workflow/status.json`，完整原始数据在 `comment-batch/`。当前清单采集成功不等同模型评估成功。

采集进程使用原会话锁，评估入口等待锁后读取最新状态。需要独立采集时，可在 WSL 执行以下命令；它沿用清单、保存数据并将成功项标为待评估。

```bash
python backend/examples/comment_workflow.py --worker --collect-only \
  --session-dir /home/guo/.local/share/xhs-comment-pilot \
  --roster /mnt/c/Users/13910/Documents/ChatGPT/保研agent/outputs/mentor-xhs/mentor-comment-collection.json
```

该命令需要已安装后端依赖的 Python 环境。客户请求排队接入可沿用模块已有 Huey 队列，单账号互斥、排队等待、租户隔离和模型吞吐分别验收。本地会话锁测试只覆盖互斥。

连续实测可在已启动隔离采集器的 Linux/WSL 中运行以下命令。使用安装了后端依赖的 Python 环境。每轮使用新的私有采集目录重新读取，默认两轮，每次接口调用完成后间隔至少 10 秒，遇阻立即保存报告并停止。

```bash
uv run --project backend --extra api --extra model --frozen python \
  backend/examples/verify_comment_stability.py /path/to/private/targets.json \
  --session-dir /path/to/private/session --rounds 2
```

报告和逐轮原始响应保存在会话目录下的 `stability-*/`。2026-11-12 本机实测两轮三帖约 311.77 秒、14 次采集接口调用，两轮各读到 25 条一级评论、55 条回复，回复数量均完整。运行期间未再次要求登录或安全验证。范围为同账号、同三帖、短时连续访问。

在 Linux/WSL 使用前述打过补丁的 v2.7.3 独立采集器，以原私有会话目录启动，复用已授权登录。准备一个私有 JSON 文件，格式为 `[{"query":"学校全称 导师姓名","note_id":"0123456789abcdef01234567"}]`。查询必须能找回指定笔记；找不到时记为待处理，不采集同名笔记。

```bash
python3 backend/src/baoyan/modules/xiaohongshu/connector/comment_batch.py \
  /path/to/private/targets.json --session-dir /path/to/private/session --limit 3 --gap 10
```

采集器默认监听 `127.0.0.1:18173`，运行器从会话目录的 `token` 文件读取本地接口鉴权。一个会话目录只运行一个批次；也应避免同一账号同时运行其他采集入口。每次接口调用完成后等待配置的间隔，默认 10 秒只是试跑设置，是否足够需实测。这个间隔不代表浏览器内部每个分页请求的间隔。

结果保存在私有会话目录的 `comment-batch/`，每帖单独原子保存，`batch-status.json` 只记录本轮状态、条数和请求次数。一级评论确认到底且各楼回复数量一致才算完成。再次运行同一清单时跳过已完成帖；部分回复会标为未完成，保留已读内容；未尝试的笔记优先。批次仍有待处理项或遇阻时退出码为 1。

遇到登录失效、安全验证、限频或访问限制时停止该批，不循环重试。登录失效或验证由操作者在同一授权浏览器会话处理，限频时暂停采集；恢复后重跑同一命令。数据和会话文件留在私有目录。这个入口独立于旧的每帖十条模型评估流程，不调用模型。

参考：[xiaohongshu-mcp 的会话复用与多端登录说明](https://github.com/xpzouying/xiaohongshu-mcp)；[MediaCrawler 的持久会话、串行调度和请求间隔配置](https://github.com/NanmiCoder/MediaCrawler/blob/main/config/base_config.py)、[请求错误分类](https://github.com/NanmiCoder/MediaCrawler/blob/main/media_platform/xhs/client.py)。

## 查询策略配对实验

Windows 本地运行 `py -3 backend/examples/xhs_query_experiment.py`，使用现有隔离采集器、会话锁和十秒外层间隔。固定 M001、M007、M012 三位导师，交替执行学校简称加姓名、增加院系与求评词两种查询，每条统计前二十个有效帖子卡片。协议和原始响应在私有会话 `query-experiment/`，结果摘要导出到本地 `outputs/mentor-xhs/检索实验/`。恢复时沿用协议并跳过已完成查询，遇验证记录断点。

运行 `py -3 backend/examples/xhs_query_experiment.py --quality` 可在同一搜索结果池追加探索性质量复核。每条查询使用相同规则挑选一帖，按原呈现顺序评估最多十条评论，回复计入上限。先登记选择规则，再读取原文，使用 GPT-6.1 Sol medium 和既有归属筛选规则复核，原帖和相同目标的判断可复用。模型通过项与人工金标状态分别记录，标题含姓名只作为过程代理指标。

报告包括完整配对、独有及共同帖子ID数、包含间隔的查询耗时、验证事件、评论评估条次和去重后的模型通过项。原有探索轨迹的读取复用统计只核算请求数量，耗时收益另行测量。模型Key从 GPT Judge 专用加密配置读取，经标准输入传入 WSL，原始访问引用保留在私有采集目录。

## 固定评测集与回放

`backend/examples/xhs_replay_dataset.py` 提供 build、verify、replay 和 run 四个入口。build 从真实Judge与查询实验报告整理标准输入、模型参考输出、事件依赖及已核验提示词快照，生成 cases.jsonl、events.jsonl、splits.json 和 manifest.json。默认数据保存在仓库外的本地 `outputs/mentor-xhs/评测资产/`。真实评论及模型结果保持私有。

分区按导师和原帖关联分组，当前命名 development 与 regression。历史样本已经参与规则研究，manifest 明确标记 retrospective_regression_partition，新的独立保留样本待采集。模型参考判断与人工标签分开，训练资格保留候选状态。冻结文件校验值或来源证据变化时停止覆盖已有集合。

replay 使用已保存结果检查结构、引用和参考标签一致性。run 指定 prompt-file 后，通过既有 GPT Judge 配置对同一组标准输入重新调用模型。每次保存数据集ID、案例ID、输入哈希、提示词快照、程序哈希、实际模型、输出、用量、耗时和异常。--resume 加原运行ID可沿用已完成预测。--labels 可导入case_id、item_id、label组成的人工标注JSONL，缺少人工标注或正例池时相关质量指标保持未评估。

历史事件的未知时间保留null，已审查输出标明post_audit。访问凭据字段及URL中的访问令牌在导出时清理。完整命令和已完成验证记录见私有评测目录使用说明。


## 2026-12-02 地域跳转取码兼容补丁

Linux 采集器仍基于固定上游3b352aa075d63cd5ebae546c9fe7d7d9b81fa7c9，叠加仓库`scripts/xhs-patches/`补丁。匿名/explore实际落地rednote.com时，取码流程才回退同一浏览器的国内/login入口（该页二维码位于 open shadow root，/ai_chat 的二维码在 closed shadow root 无法由页面脚本读取），继续等待实际登录DOM或非空二维码src；20秒总预算，不增加服务端25秒期限。导航/DOM错误返回固定阶段信息，不输出URL、Cookie或二维码。不改变owner进程、数据目录或Cookie读写。

构建：Go 1.27.4，运行`python scripts/build_xhs_collector.py --browser <Chromium路径>`；固定源归档SHA、完整原文校验、幂等补丁、Go模块校验与最终binary SHA均核对。独立workflow `Build reviewed XHS collector`产出`xhs-collector-<commit>`，含Linux程序及receipt.json；不上传源码缓存、会话或二维码。原始login及integration测试快照来自上述Apache-2.0上游，仅用于严格校验/可复现补丁，不替代上游许可证。

管理员合入并等待该workflow绿后，下载同commit artifact，上传到服务UID可读的临时路径。部署该commit后运行`sudo python3 /srv/yanluai/current/scripts/deploy.py prepare-xhs --binary /absolute/path/xiaohongshu-mcp-linux-amd64`。安装按upstream.json中固定SHA验证，坏包保留原程序；没有artifact时明确失败，避免回退旧版。现有会话服务不会因替换磁盘文件自动加载新程序：管理员随后重启yanluai-xhs-sessions及yanluai-xhs-mcp，并使用既有个人会话探针检验。不要删除Cookie或复用其他owner会话。Mac官方二进制保持原锁定版本，尚无本补丁产物。

本地：Chromium本地HTTP fixture五场景、安装失败/恢复、补丁幂等/漂移拒绝通过；Windows交叉Linux两次摘要相同。一次新匿名Chrome公开取码返回非空QR，7.856秒，未保存QR或会话。香港同UID内置浏览器/扫码后登录与后续搜索尚待部署后验收；本地匿名成功不能替代该结论。Linux CI还运行原上游导航失败→返回error及浏览器profile清理测试。


### 登录状态检查地域兼容补证（2026-12-02）

后续补丁让CheckLoginStatus与取码共用同一地域导航与真实DOM判断；不是只有二维码取到就视为登录。可见的已登录channel、可见的未登录非空QR分别明确判断，无法确认/回退异常返回检查错误，不把地域落地页当未登录。WaitForLogin、Cookie写入与owner目录不变。18个受控Chrome场景通过，未触真实QR或用户Cookie。当前Linux binary SHA与新增patch/source收据见[修复报告](../../../../../../docs/reports/xhs-qr-navigation.md)文末；旧install-reviewed-qr174固定旧产物，需新PR collector CI artifact及管理员后续固定ID安装操作。本地结果不等于用户现场Cookie已保存或香港已部署。
