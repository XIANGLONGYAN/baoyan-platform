# 第二轮 PPT 接入交接

2026-11-27，执行 agent E，在 `feat/r2-ppt` 独立实现；未推送、未开 PR、未发布。仅负责 PPT 基础服务，材料首页与模板库入口由 D 接入。来源方案为私有 `var/design-refs/PLAN-my-profile-round2.md` 的三 / PPT；共享合约为主工作树私有 `var/design-refs/r2/CONTRACT-E.md`。

## D 的接入点

- 新建：`/materials?view=new&kind=presentation&application=<可选>&item=<可选>&template=<可选>`。
- 打开：`/materials?document=<id>`。presentation 且 template 非空即结构化 PPT；正文在 `DocumentRead.ppt_content`。`DocumentRead.content` 继续只用于简历。旧文字版 presentation 的 template / ppt_content 为空，由智能材料处理。
- 组件：`frontend/src/modules/materials/ppt/PptWorkspace.tsx`。`MaterialsPage.tsx` 最小分发，不新增 SPA 路径。
- `DocumentRead.application_id` / `DocumentSummary.application_id` 是可空申请 UUID，旧材料默认空。创建时设置，后续修订保留；从清单创建后，前端将文档关联对应清单并标记完成。
- 模板 ID 为 `ppt-classic` / `ppt-modern`，名称为经典学术 / 现代简约。原 `/materials/templates` 不变；PPT 模板由 `GET /web-api/materials/ppt/templates` 返回 `{id,name,kind:'presentation',preview_url}`。预览地址通过 shared/http request() 取 blob，必须带账号头。

## 接口与结构

以下接口基于 `/web-api/materials`，请求均校验当前 owner：

| 接口 | 输入 | 返回 |
| --- | --- | --- |
| POST /ppt | request_id, title?, template?, content?, application_id?, item_id? | DocumentRead |
| POST /ppt/from-profile | 上述字段 + purpose（面试自我介绍 / 科研汇报 / 其他）, duration（3 / 5 / 8） | DocumentRead |
| PUT /ppt/{id} | expected_revision, title, template, content | 新修订 DocumentRead |
| POST /ppt/render | content, template, page?, width? | page, page_count, width, height, image（PNG data URL）, missing_glyphs |
| POST /ppt/revise | request_id, document_id, content, slide_id, instruction | slide（保留当前页 id，不自动保存） |
| GET /documents/{id}/export/pdf?revision=N | 保存的修订 | PDF |
| GET /documents/{id}/export/pptx?revision=N | 保存的修订 | PPTX，讲稿在备注 |

`PptContent = {slides:[{id,layout,title,bullets,notes}]}`。1～24页，id唯一；layout 为 cover / bullets / section；title≤100字，每页≤8要点，每点≤240字，notes≤3000字，总内容≤36000字。容量不等于版面容量，排不下时返回错误，须精简或拆页。

新增表 `ppt_contents(document_id, owner, revision, template, content, application_id)`、`ppt_requests(owner, request_id, fingerprint, operation, state, created_at, result, error)`；均在启动时幂等创建，旧库测试验证数据保留。既有文档列表、历史、读取、删除和导出接口继续通用。

常见错误：PPT_UNSUPPORTED_FACT（422）、PPT_LAYOUT_OVERFLOW（422）、PPT_AI_IN_PROGRESS（409）、PPT_AI_BUSY（409）、PPT_AI_LIMIT_REACHED（429）、PPT_KIND_REQUIRED（422）、DOCUMENT_REVISION_CONFLICT（409），其他沿用模型 / 材料 / 认证错误。

## 本轮决定

选择独立模板接口和带 `ppt-` 前缀的模板 ID，避免改变简历模板协议；新增独立 `ppt_content`，避免把简历 content 改成容易误判的联合类型。仅关联申请时用共享 application_id 字段持久化，后续 D 可直接筛选。编辑器等宽两栏，手机分视图；添加草稿恢复、导航保护与并发修订冲突提示。版面过密时报错，不丢内容。AI 修改返回整页建议，用户可采用并撤销；不新增 AI 审阅，因为 PPT 方案只要求修改。

两套模板 PNG：`var/ppt-proof/ppt-classic.png`、`var/ppt-proof/ppt-modern.png`。未进行真实模型生成、线上账号或真实 Office / PowerPoint 客户端视觉验收；文件结构和讲稿由离线测试验证。
