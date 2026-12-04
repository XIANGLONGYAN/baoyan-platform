# 我的材料：后端文件夹合约

2026-12-04，本地分支实现；未发布。对应材料简化方案的文件夹、材料归属和正文清理，不包含前端界面改造。

## 文件夹和归属

复用 `file_folders`、`file_folder_owners`、`file_folder_requests`，不增加平行文件夹表或文档数据库列。新账号只创建 `system_key=documents`、名称「做好的材料」的系统文件夹。老账号已有行、初始化标记和已删除示例的状态保留，只补上该系统文件夹。启动迁移为缺少归属的现有材料及版本补 JSON `folder_id`，重复初始化不重复插入，也不覆盖后续移动。

「做好的材料」按 `system_key` 保护，不能改名或删除。旧五类系统文件夹仍可改名、删除，删除后不会复活。删除其他文件夹与其中当前文件、材料转移在同一 SQLite 写事务完成，目标固定为「做好的材料」，文件字节、ID、分类、当前简历和履历关联均保留。材料的历史版本保留当时的归属快照，列表只按当前 `documents` 行计算；目录删除更新两类条目的当前更新时间，不增加材料修订，也不更改正文。

旧自建文件夹可能已经叫「做好的材料」。为遵守老文件夹保持不动的要求，迁移保留该行，另外创建受保护系统行；仅此历史情况允许重名。迁移移除旧表的全表名称唯一约束，改用排除 `documents` 的唯一索引；API 在写事务中检查全部文件夹名称，新创建/改名仍不允许重名（ASCII 大小写不敏感）。

新文件默认上传到「做好的材料」，保留自动识别的 `category`。显式传 `folder_id` 优先；旧分类文件夹对应原 `category`，自建文件夹对应 `other`，`documents` 保留文件分类而不会写入非法 category `documents`。显式旧 `category` 参数仍可定位已有分类文件夹，分类目录已删除时回落「做好的材料」。

## 接口

所有路径以 `/web-api/materials` 开头，必须登录，所有查找按当前 owner 隔离。UUID 格式错误返回 422；不存在或其他账号的文件夹返回 404 `FOLDER_NOT_FOUND`。

| 方法与路径 | 请求与响应 |
| --- | --- |
| `GET /folders` | 数组，字段 `id,name,kind,system_key,sort_order,created_at,item_count,file_count`；`item_count` 为当前文件数加材料数，`file_count` 仅为文件数，保留兼容 |
| `POST /folders` | `{name, request_id?}`，201；名称 trim 后 1–40 字。省略 request_id 时服务端生成；需要重试幂等的调用方应传固定 UUID |
| `PATCH /folders/{id}` | `{name}`，返回文件夹；名称冲突 409 `FOLDER_NAME_EXISTS`，保护目录 422 `FOLDER_PROTECTED` |
| `DELETE /folders/{id}` | 204；原子转移当前文件和材料后删除，保护目录 422 `FOLDER_PROTECTED` |
| `GET /folders/{id}/items` | 文件、材料混排，`updated_at` 倒序，同时间按 ID 倒序稳定排序；只返回轻量元数据 |
| `POST /documents` | 原参数加可选 `folder_id`，默认「做好的材料」；原先要求专用流程的申请表和提交文件包仍走专用接口 |
| `POST /generate` | 原参数加可选 `folder_id`，默认「做好的材料」，不存在的目标在调用模型前拒绝 |
| `PATCH /documents/{id}` | `expected_revision` 必填；`title,body,reviewed,folder_id` 均可省略。仅移动可发 `{expected_revision,folder_id}`，增加一个材料修订，冲突 409 `DOCUMENT_REVISION_CONFLICT` |

`folder_id: null` 在创建/生成中表示默认目录，在 PATCH 中表示移回默认目录；PATCH 未传该字段时保持当前归属。仅移动保留正文、模板、结构与核对状态；修改标题或正文而未显式指定 reviewed 时恢复待核对。申请表允许只改归属，正文仍必须通过原申请表编辑流程。`DocumentRead` 和 `DocumentSummary` 均返回 `folder_id`。简历、PPT、智能材料、提交文件包等专用创建流程经公共存储插入时也会自动获得默认归属，本轮只给通用创建、生成、PATCH 增加自选归属参数。

混排条目字段：

```text
kind: 'document' | 'file'
id, title, updated_at
material_kind?, filename?, media_type?, bytes?, revision?, reviewed?
```

文件的 `title` 等于 `filename`，材料的 `material_kind` 沿用全部旧枚举。文件增加可选 `updated_at`，改名/移动时写入，旧文件列表按 `created_at` 回落。原 `/files/folders` 四个接口保留，并共用当前逻辑；创建请求回执仍是创建时快照，GET 列表里的数量为实时值。重复 request_id 改名参数冲突仍返回 409 `FOLDER_REQUEST_CONFLICT`。

## 正文与核对信息

生成提示词统一要求正式正文，PPT 通用提示不再要求「讲述提示」。后处理仅识别指定解释括注及单独的「讲述提示：」行，移入 `missing_information`、智能修改 issues 或逐条修订 questions；不删除“尚未确认”“尚未完成”“计划”等事实限定词。PPT 首稿、单页 AI 修改也带核对信息，讲稿自然口语内容保留。

事实检查在清理后的正式内容上继续运行，覆盖无据数字/学校/奖项/论文、推免资格升级、计划完成化、方法意向能力化。通用非邮件生成和逐条修订也使用已有共用事实检查。检查仍为规则检查，不能证明全部语义正确；没有自动改写用户手工保存的历史正文。

旧版本后端对 JSON 使用 `extra=forbid`，因此不认识新 `folder_id`；不能把本次迁移后的数据库直接交给迁移前的旧二进制。旧数据被新版读取和迁移已覆盖，回退旧后端需要配套数据库备份或兼容处理。

## 验证与范围

测试、真实模型小样本与具体运行结果见 [本轮交付记录](reports/materials-api-2026-12-04.md)。API 类型由实际后端 OpenAPI 生成；除生成文件外未修改 `frontend/`。未推送、开 PR、合并或发布。
