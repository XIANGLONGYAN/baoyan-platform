# 材料制作第三轮执行报告（2026-11-28）

工作树 `r3-materials`，分支 `feat/r3-materials`，基线 `0cf656d2c1927ea50b0a6bcc975f10ff1d6205a6`。本轮只在本地实现、提交和验收，不推送、不开 PR、不合并、不部署，不调用真实模型，不使用 GPU。

## 交付范围

- 方案三第 1～7 条：模板窄条、大预览模板库、十类材料三步入口、统一对话/手动修改外壳、各类预览与导出、首稿失败和重试、自动保存/冲突处理、文件夹读取契约、旧稿和申请深链接兼容。
- 去掉材料页的准备制作/已制作、申请分组、新建申请、独立贴要求入口和已制作列表，后端申请关联及清单同步保留。
- 材料模块面向用户的「个人资料」改为「个人画像」，无画像提示链接到 `/profile`。
- 新页面 `/materials/templates` 同步接入 App.tsx、web.py、safeReturnPath；模板选择保留 application/item 上下文。

## 代负责人确定的细节

1. 对话默认 revise，简历/文字材料另设「审阅」按钮；审阅结果提供应用操作，不猜测自然语言意图。通过检查的修改直接应用和保存，每条回复保留撤销快照，拒绝项列在回复下。PPT 修改当前页，申请表选择某个长文本格子。
2. 提交文件包使用普通文档 kind `submission_package`，metadata 为 `submission_plan_id`。文件夹仍读 `GET /materials/documents`，统一用 `/materials?document=<id>` 打开，不要求 P 新增后端接口。合约已写入共同参考目录 `var/design-refs/r3/CONTRACT-M.md`。
3. 无申请计划及导出在响应中使用 null；旧 SQLite 非空申请列用空字符串承载无申请记录，不改写旧行。保存文件包时复制不可变计划，手动只允许删减、排序、更名原来源，避免引入未验证来源。
4. 申请表复用原生格式导出；AI 长文本用 `ai_field_ids` 保留来源，不把模型改写升级为个人画像事实，用户补写缺失格子的旧记忆行为保留。第 2 步要求传入申请表长文本生成。
5. 自动保存串行排队，使用最新返回版本号。站内导航先等保存完成；页面关闭尽量使用 keepalive，刷新草稿按账号隔离，切换账号统一清理。刷新/丢响应时若服务端已有同样内容就确认已保存，真实差异仍保留 409 与读取最新版本。
6. 为保留防串号与画像措辞验收，对 P 负责的两个测试仅做材料部分接入适配。PPT 防串号场景暂时中断预览网络，使自动保存成为第一个向旧会话提交的写请求；409、expectedUser、两账号数据不变、草稿清理断言均保留。

## 接口

均位于 `/web-api/materials` 下，沿用现有身份验证及 owner 检查：

- `POST /submission/plans`：requirements、可选 application_id、调整 instruction；`GET /submission/plans/{id}`：读取所属账号的计划。
- `POST /submission/documents`、`PUT /submission/documents/{id}`：保存/更新文件包文档及不可变计划快照。
- `POST /forms/revise`：仅改写无个人画像字段映射的长文本格子，返回 value/summary/dropped，走 private_completion 与事实、隐私、字数校验。
- 扩展 AnalyzeWrite.requirements、FormSave.ai_field_ids、PptGenerate.requirements。OpenAPI 生成类型已同步，包括引用 kind 枚举的导师联系准备生成类型。

## 验证

- 前端 `api:check`、`typecheck`、`build` 通过；`test:home` 24 项通过。
- 材料总流程、简历编辑器、PPT、申请表四个浏览器脚本均在 1440/390 通过；覆盖十类入口、模板回选、真实 kind=smart 清单深链接、对话应用/撤销、审阅应用、手动编辑、自动保存请求体、409、原生导出及无横向溢出。
- `session_switch_browser.py` 双宽度 12 场景通过，保留原有 profile/问卷上传隔离及材料防串号断言；`profile_wording_browser.py` 双宽度有/无画像四组通过，最新画像 revision、无手工版本选择和申请原关联 revision 均保留。
- 完整后端初跑 983 passed、7 failed（1344.82 秒）。其中本轮造成的旧 JSON 字段兼容失败已修复：普通文档不写入空 submission_plan_id；原 `test_old_database_migrates_idempotently_and_stays_readable_by_old_code` 单独复验 1 passed。余 6 项均为简报已明确可忽略的 `test_information_search_browser.py` 本机浏览器环境失败，未修改其业务代码。不能把初跑报告写成完整后端全绿。
- 最终材料/表格专项 39 passed（包含新增通用创建 guard）；旧库和无申请文件包专项 2 passed；原严格旧简历 JSON 兼容测试 1 passed。专项覆盖 owner 隔离、请求重放、真实 ZIP/PDF、修改撤销、隐私、防编造、个人画像事实不被 AI 提升以及幂等初始化。
- 复验遇到同机并行导致的 HTTP 超时，保留失败日志后，材料总流程与防串号改为串行复跑并通过；验收客户端禁用连接复用并给出 30 秒读取/断言等待，未放宽数据和页面断言。

全部模型调用使用桩；真实 FastAPI、Cookie、SQLite、DOCX/PDF/PPTX/ZIP 和 Chromium 验收不等同于真实模型或公网验收。日志保存在挂载卷 `/volume/pt-dev/users/yxiang03/tmp/r3-M/`：`api-check-final.log`、`typecheck-last.log`、`home-tests-last.log`、`build-deeplink.log`、`backend-full.log`、`backend-targeted-final.log`、`backend-old-db-final.log`、`backend-legacy-resume-final.log`、`materials_editor_browser-release.log`、`ppt_browser-release.log`、`forms_browser-release.log`、`materials-hub-serial.log`、`session-switch-serial.log`、`profile_wording_browser-final.log`。

截图：`var/materials-hub-proof/`、`var/materials-editor-proof/`、`var/ppt-proof/`、`var/forms-proof/`；受影响验收证据为 `var/session-switch-proof/`、`var/profile-wording-proof/`。前四个脚本在 1440/390 下断言可见状态及无横向溢出，CI 现有 always 上传步骤保留。

## 尚未执行

公网预览、真实模型、推送、PR、合并与部署按简报不执行；P/Q 页面、导航和文件夹实现归其负责。本轮新增能力只报告为本地实现及验收，不标记已上线。关闭浏览器或操作系统强制终止时不能保证网络完成，大于浏览器 keepalive 限额的未完成编辑保留为当前标签页草稿，正常站内导航会等待保存。
