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

`note_ref`只在同一个client上下文有效。搜索取得的`xsecToken`保存在连接器内，用于后续详情调用；模型结果与原文链接不含该参数。需要跨会话重新使用时重新搜索，不把临时引用当成永久数据库ID。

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

backend/examples/comment_agent_loop.py 运行独立试跑循环。--targets 指定学校全称、导师姓名、原帖 ID 三元组的 JSON 数组，--output-dir 指定状态目录，--private-dir 指向试跑采集器 token 和缓存目录，--env-file 指向既有 DeepSeek 配置。环境变量支持 DEEPSEEK_API_KEY 和 DEEPSEEK_MODEL。

每帖按首次响应顺序选取最多 10 条评论，楼中楼计入同一上限，然后切换帖子。模型依据所选评论判断，父评论用于指向定位。初始响应可能含更多数据，模型输入受 10 条上限约束。循环关闭滚动，记录实际读取范围。

DeepSeek 判断目标归属和亲历依据，程序核对引用是否存在。模型提出检索词时保留学校全称和姓名前缀，执行一次搜索探针并记录候选。累计判断写入私有 JSONL，修正规则从 comment-lessons.json 读取。模型判断保留身份未核实状态。网页工作台接入尚待实现。

分析未通过完整性校验时，使用同一组 `--targets`、`--output-dir` 和 `--private-dir` 参数重新运行 `comment_agent_loop.py` 即可重试分析。续跑先校验缓存结果，失败结果及校验错误保存在状态文件的 `failed_evaluations`，历次模型用量保留在 `model_usage`。已校验成功的分析继续复用，补充搜索失败时继续未完成的搜索步骤。

## 评论批次采集与续跑

在 Linux/WSL 使用前述打过补丁的 v2.7.3 独立采集器，以原私有会话目录启动，复用已授权登录。准备一个私有 JSON 文件，格式为 `[{"query":"学校全称 导师姓名","note_id":"0123456789abcdef01234567"}]`。查询必须能找回指定笔记；找不到时记为待处理，不采集同名笔记。

```bash
python3 backend/src/baoyan/modules/xiaohongshu/connector/comment_batch.py \
  /path/to/private/targets.json --session-dir /path/to/private/session --limit 3 --gap 10
```

采集器默认监听 `127.0.0.1:18173`，运行器从会话目录的 `token` 文件读取本地接口鉴权。一个会话目录只运行一个批次；也应避免同一账号同时运行其他采集入口。每次接口调用完成后等待配置的间隔，默认 10 秒只是试跑设置，是否足够需实测。这个间隔不代表浏览器内部每个分页请求的间隔。

结果保存在私有会话目录的 `comment-batch/`，每帖单独原子保存，`batch-status.json` 只记录本轮状态、条数和请求次数。一级评论确认到底且各楼回复数量一致才算完成。再次运行同一清单时跳过已完成帖；部分回复会标为未完成，保留已读内容；未尝试的笔记优先。批次仍有待处理项或遇阻时退出码为 1。

遇到登录失效、安全验证、限频或访问限制时停止该批，不循环重试。登录失效或验证由操作者在同一授权浏览器会话处理，限频时暂停采集；恢复后重跑同一命令。数据和会话文件留在私有目录。这个入口独立于旧的每帖十条模型评估流程，不调用模型。

参考：[xiaohongshu-mcp 的会话复用与多端登录说明](https://github.com/xpzouying/xiaohongshu-mcp)；[MediaCrawler 的持久会话、串行调度和请求间隔配置](https://github.com/NanmiCoder/MediaCrawler/blob/main/config/base_config.py)、[请求错误分类](https://github.com/NanmiCoder/MediaCrawler/blob/main/media_platform/xhs/client.py)。
