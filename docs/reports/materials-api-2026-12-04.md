# 材料简化 API 交付记录

2026-12-04；工作树 `mat-api`，分支 `feat/materials-folders-api`，基线 `087c13c9b0`。本地实现，未推送、开 PR、合并或部署。

## 实现与提交

1. `d91771c328`：文件夹模型与迁移，新账号仅「做好的材料」，系统保护及旧账号文件夹保留。
2. `0964dd8564`：材料 JSON 归属、创建/生成/移动、统一管理接口与混排列表。
3. `d4318a0673`：正式正文提示与后处理、核对信息分流、保留并补强防编造检查。
4. 本报告所在的文档与回归提交：最终兼容细节、测试、实际 OpenAPI 生成类型、合约与状态同步。

当前接口及字段完整列在[材料文件夹合约](../materials-folders-api.md)。新增 `/folders` 四个管理方法、`/folders/{id}/items`；原 `/files/folders` 保留。材料 `POST /documents`、`POST /generate` 支持可选 folder_id；`PATCH /documents/{id}` 保留 expected_revision，可只移动目录。未新增材料表数据库列。

## 代负责人确定的细节

- `POST /folders` 只传 name 可用，request_id 可选；需要重试幂等时仍由前端传固定 UUID。创建回执保留创建时快照，GET 数量实时计算。
- `item_count` 统计当前文件加当前材料，额外保留旧 file_count。文件条目同时给 title 和 filename，未适用字段返回 null，同一时间戳按 ID 倒序稳定排序。
- `folder_id:null` 表示默认目录；PATCH 不传则保持原归属。仅移动保留正文、结构、模板和 reviewed，并生成一条新材料修订；改正文/标题未显式指定 reviewed 时重置为待核对。
- 目录删除是归属操作，不增加材料修订，但更新当前条目时间。历史版本保存当时目录快照，内容及导出引用不变。
- 旧自建文件夹与新系统目录同名时保留原行；仅历史碰撞允许两者同名，API 后续新建/改名仍拒绝重名。
- 默认上传进入「做好的材料」，保留文件分类。旧 category 参数仍能定位已有分类目录；自建目录继续采用 other，系统 documents 不写进 FileCategory。
- 简历、PPT、智能材料和提交文件包等专用创建通过公共存储取得默认归属；没有扩大其请求参数，本轮自选目录参数限通用创建、生成和文档 PATCH。
- 新增 JSON folder_id 是明确的数据格式变化。旧后端 extra=forbid 无法直接读取迁移后的 JSON，回退旧后端应使用配套数据库备份或兼容代码。迁移测试改为精确允许该新字段，继续核验旧正文、结构化修订与幂等性。

## 自动测试

全量采集 **1717 项**，三个批次的原始结果合计 **1693 通过、2 失败、22 跳过**，耗时 370.62 秒。两项失败均因未配置 `soffice`：`test_authenticated_catalog_download_and_native_journeys`、`test_word_long_content_flows_to_more_pages`。

读取并核验已有挂载卷上的便携 LibreOffice 后，显式配置 `BAOYAN_SOFFICE`，Word/PPT 专项 **72 通过**（覆盖原先跳过的 14 项）；模板完整认证/生成/预览/导出用例补验通过。长文本用例首次补验因未设置字体目录导致 PDF 中文文字提取异常，补齐 `BAOYAN_FONT_DIRS` 后 **1 项通过**，多页与中文提取断言均保留。未为通过测试修改 Office 或模板代码。

按 JUnit testcase 身份去重，原全量清单中已确认 **1709 项通过，剩余 8 项环境验证未通过**：七项 Chromium 和一项部署端 Office smoke。两项原始功能失败已补验通过；不能称为“全量无跳过通过”。去重结果保存在任务目录 `verified-summary.json`。

前一次未定稿全量运行已停止，未作为最终全量成功证据。定稿后的全量从 pytest collect-only 清单（1717 项）按文件分成三个互不重叠的批次，分别使用独立 basetemp、缓存、日志和 JUnit XML；不跳选业务模块。清单 `full-manifest.json`、采集清单 `collection.log`、原始日志与 XML 全部位于 `/volume/pt-dev/users/yxiang03/tmp/mat-api/`。

正文与防编造定向回归曾 100 项通过。最终附加的行内/加粗「讲述提示」清理、状态词保留、正式正文存储与虚构事实拦截专项 14 项通过（其余 71 项未选入该次定向运行）。最终完整材料测试由上述全量覆盖。

原 `test_resume_engine` 的“文档 JSON 不得增加任何字段”旧断言与新增 folder_id 契约冲突；已改为只额外允许 folder_id，并核验所有旧版本归属一致，未移除旧数据可读、结构化修订、幂等测试。

独立浏览器补跑 `backend/tests/test_information_search_browser.py`：2 通过、7 失败。已用相同 sandbox 配置单独复现，实际 Chromium 加载失败为缺少 `libnspr4.so`，被业务适配器归一成 `OFFICIAL_BROWSER_UNAVAILABLE`。主全量在托管浏览器自动检测下跳过这七项。继续只读复用已有挂载卷动态库后仍缺 `libpango-1.0.so.0`；未改无关模块、未降低 sandbox、未安装系统依赖，不能把这些用例报告为浏览器验收通过。

原跳过的部署端 `test_office_smoke_converts_chinese_word_and_ppt` 也单独补跑，结果 **1 失败**，原因是容器缺少 `fc-list`，尚未进入转换断言。此结果与上述 72 项 Word/PPT 转换通过分别记录，不宣称部署端 smoke 已通过。

`npm run api:check` 已通过，17 组实际 API 类型一致。API 生成使用仓库现有脚本和实际后端模型，未手写生成类型。变更四个生成文件：materials、mentor-outreach（共享 DocumentRead）、information-library 与 reading（共享 FileRead）。本工作树无 node_modules，复用主工作树已存在依赖，仅在任务临时目录放 Node 解析适配；未安装包，未修改前端源码或 package/lock。

## 真实 DeepSeek 小样本

使用现有获授权 DeepSeek 配置、合成画像及独立临时账号，通过本地真实 cookie 认证 API、SQLite 和官方模型网络请求执行，没有读取真实学生资料、改动已有预览或生产数据。

| 类型/流程 | 状态 | 本次验证 |
| --- | --- | --- |
| 简历 `resume/from-profile` | 201 | 显式 `resume-cn-classic`；生成 1 次，921 tokens；正式正文保存且默认归属 |
| 其他材料 `smart` | 200 | 首稿按现有机制重写一次，共 2 次、5093 tokens；正文无指定防御说明，待核对含来源语义 |
| PPT `ppt/from-profile` | 201 | 显式 `ppt-academic-blue`；生成 1 次、3166 tokens；正文、讲稿和 missing_information 分离 |
| 提交计划 `submission/plans` | 200 | 真实模型从现有简历/PPT 选文件与格式，计划返回有效引用 |
| 提交文件包 `submission/documents` | 201 | 无额外模型调用，保存包含简历和 PPT 的材料条目 |

最终 `/folders` 返回唯一默认目录，`item_count=4`，`/items` 返回 resume、custom、presentation、submission_package 四种。三份生成材料记录的合计 token 为 9180；提交计划接口未保留 token 用量，不把这个小计当作完整账单。对应原始结果和日志在任务临时目录 `live/` 与 `live.log`，不提交私有缓存。

## 未做与未验证

- 不负责前端界面、导航、四类显隐和模板选择器；仅生成 API 类型。保留全部后端材料枚举与专用申请表流程，未改小红书、知乎、导师、消息或申请表模块源码。
- 真实验收止于本地认证 API 和模型生成保存；未对新页面做桌面/390px 浏览器验收，未对真实生成的文件另做 Office/PDF 预览和下载验收。
- 未迁移生产数据库，未使用真实老账号资料跑迁移；仅用真实 SQLite 合成旧库/旧版本覆盖迁移和隔离。
- 未使用 GPU、操作 keeper，未启动常驻服务。最终核验所有本任务测试及转换子进程退出，未停止他人的预览服务。
- 过程偏差：早期少量纯文本编辑命令误用了默认解析到 `/opt/venv/bin/python` 的解释器；未安装、重建或主动改动该环境，发现后全部切到指定挂载卷共享解释器。测试、API 生成、真实模型验证均使用共享解释器，所有本轮临时输出、缓存和日志显式放在 `tmp/mat-api`。
