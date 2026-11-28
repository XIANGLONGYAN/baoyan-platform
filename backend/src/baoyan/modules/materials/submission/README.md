# 提交文件（第二轮，2026-11-27，未发布）

`ChecklistItem` 是唯一待制作清单，直接读写申请进度；学校要求原文存于 `ProjectData.material_requirements`。模型仅提取原文明示的清单名称，已有关联/完成状态不覆盖。

提交过程：`requirements`（可选）→ `plans` → `exports` → `download`。计划只接受当前账号实际提供的文档版本、证明文件 ID 和固定履历生成的获奖汇总表。文件同时固定 sha256，制作时再次校验；按程序顺序、安全文件名，合并 PDF 或生成 ZIP。PDF 保留可选中文字；图片逐级缩图/重编码。超过约定大小时明确失败，不遗漏来源或截断正文。原 DOCX/PPTX 证明保留 ZIP，不以提取文字冒充原格式 PDF。F 的申请表接入按原格式输出文件/原格式导出适配，不用通用文字导出重排学校表格。

数据表：`submission_requests`（账号+请求号去重、持久结果/失败、限流）、`submission_plans`、`submission_exports`（不可变元数据和二进制）、`document_applications`。均启动幂等创建；旧 JSON/历史不回写，旧申请缺 material_requirements 默认为空。模型调用前删除联系方式；电话/邮箱/身份证不进入文本上下文。AI 同账号同时1个、全站20个有效 pending、每账号每日100次，本服务失败同样计数，不自动重试付费请求。

`smart.py` 提供智能材料创建、修改/审阅（只提建议、逐处采用/撤销）、旧文字简历结构化转换。服务端对新事实使用现有 Facts 检查，不能证明全部语义推断正确；需要后续真实账号验收。修改区间按 Unicode 码点计数。未保存编辑不进入导出；网页在导出前保存，并保持账号身份。

离线测试：`backend/tests/test_materials_submission.py`；真实 SQLite/原生格式/浏览器桩模型验收：`frontend/tests/materials_hub_browser.py`。未运行真实模型，未部署。完整接口见 `docs/materials-round2-contract.md`。

## 第三轮材料工作台（2026-11-28）

`POST /submission/plans` 接受 `requirements`、可选 `application_id` 和 `instruction`，从当前账号文件与材料生成计划；`GET /submission/plans/{id}` 仅返回所属账号计划。无申请计划在旧表的非空申请列使用空字符串，响应为 null，无需重写旧行；初始化仍幂等。

`POST /submission/documents`、`PUT /submission/documents/{id}` 将计划保存为 `submission_package` 文档（metadata 为 `submission_plan_id`），因此文件夹可直接沿用 documents 列表。每次保存复制不可变计划快照；手动调整只允许重排、删减和重命名原计划中的来源，所有引用继续固定版本和文件哈希。生成、保存和导出均保留 owner 检查和请求回执。原申请计划及清单关联接口保留。
