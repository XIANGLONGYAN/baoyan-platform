# R3c D：用户自建文件夹交付

> 2026-12-04：本文保留当时实现与验收记录。当前文件夹约定已改为新账号仅预置受保护的「做好的材料」，删除其他文件夹转移文件及材料到该目录；见[新合约](../materials-folders-api.md)。下方旧规则不再作为当前开发依据。


2026-11-29，本地分支 `feat/r3-folders`，基于 `feat/r3-int`。未推送、未开 PR、未合并、未部署；未修改 `docs/project-state.md`，未调用真实模型或使用 GPU，未安装依赖。

## 提交

- `3a2f6bb2ef` — Add owner-scoped file folders with safe legacy migration
- `372dc125b8` — Enable custom folder management and file moves in the profile workspace
- `cfaed79f91` — Keep folder previews clear of mobile management actions
- 最终验证与交接说明见本报告的后续提交。

## 实现范围

- 按账号持久化文件夹及数量，新建、改名、删除，名称 1～40 字、同账号不重名、request_id 幂等。负责人 2026-11-30 确认所有文件夹均可删除（含简历、其他）；删除「其他」时文件进入自动重建的「其他」。
- 删除与文件移到系统「其他」在一个 SQLite 写事务完成；不改文件 ID、文件字节、履历关联、当前简历指针或材料版本引用。原有文件删除保护保留。
- 上传与文件 PATCH 支持 folder_id，保留 category 参数与系统语义；指定自建文件夹时 category=other。自动分类只进入仍存在的示例，已删除示例对应文件进入系统 other。证件照候选、证书识别和当前简历继续可用。
- 总览第一块「做好的材料」，其后为账号文件夹，最后「新建文件夹」；桌面三列、手机两列。支持页面内删除确认、文件夹内上传默认选择、拖拽上传、文件卡片「移到」。
- 删除前端全部旧材料包读取、计数与下载入口；后端 packages 接口和数据不变。「做好的材料」内部原展示提取为独立 `FinishedMaterials`，供 S 替换，没有实现 S 的预览页。
- 更新 API 生成类型、模块 README、文件夹和画像浏览器脚本；沿用 CI 现有 `files_browser.py` 和 `if: always()` 截图上传步骤。`session_switch_browser.py` 与 `library-summary-browser.py` 无需改动，全部原断言保留。

## 接口与迁移

| 接口 | 行为 |
| --- | --- |
| GET `/web-api/materials/files/folders` | 账号文件夹列表，包含 file_count；新账号惰性初始化 |
| POST `/web-api/materials/files/folders` | name + request_id 创建并持久回执 |
| PATCH `/web-api/materials/files/folders/{id}` | 改名 |
| DELETE `/web-api/materials/files/folders/{id}` | 删除并把文件移到「其他」（无受保护目录；「其他」缺失时自动重建） |
| POST `/web-api/materials/files` | 新增可选 folder_id，兼容 category |
| PATCH `/web-api/materials/files/{id}` | 新增可选 folder_id；filename-only 不改变归属 |

FileRead 新增 folder_id。名称冲突返回 `FOLDER_NAME_EXISTS`，跨账号或不存在的文件夹返回 `FOLDER_NOT_FOUND`，创建幂等参数冲突返回 `FOLDER_REQUEST_CONFLICT`。所有操作校验 owner；前端统一 request() + expectedUser。

启动幂等创建 `file_folders`、`file_folder_owners`、`file_folder_requests`；旧文件保留 category，按原分类补入 folder_id，为有旧文件的账号建立五个示例。独立初始化标记确保删除的示例不会在读取或重启时恢复。旧库迁移测试直接创建旧 files 表和原始文件，连续 init 两次，核对文件 ID、字节、正文、文件名和系统分类不变。

没有新增 SPA 路由。示例文件夹沿用 `/files?folder=<system_key>`，兼容原链接和账号切换后的同类路径；自建文件夹使用 `/files?folder=<uuid>`。「做好的材料」继续使用 `?folder=materials`，材料深链接不变。

## 替负责人作出的决定

- 采用独立账号初始化标记和创建回执表，避免已删除示例被重新补建，或创建请求在改名/删除后重放时重复创建。
- 名称去除首尾空白；SQLite NOCASE 约束使 ASCII 大小写不敏感。重命名保持 system_key；排序采用示例原顺序、自建按创建顺序追加。
- 同时传 folder_id 与 category 时以 folder_id 为准；文件重命名只发 filename，避免把自建文件夹内的 other 语义文件移出原目录。
- 按 BRIEF-D 的明确要求，「做好的材料」固定、不可改名、不可删，且不创建表行。原方案中更宽泛的改名描述以 D 简报修订为准。
- 桌面总览卡片收至 128px，上传成功反馈仍保留，为不多于八块总览留足一屏空间；上传文件夹卡片预览最多显示两条，材料卡片最多三条；手机验收额外断言预览不与管理按钮重叠。

## 验证

- `npm run api:check`、`npm run typecheck`、`npm run test:home`（25/25）、`npm run build` 均通过。
- 文件夹后端专项 5/5 通过，包括旧库迁移、幂等请求在改名/删除后的重放、保护目录、文件转移、自动分类回退、上传/移动 category 兼容、证件照候选和账号隔离。
- 六个指定浏览器脚本均通过：`files_browser.py`、`profile_browser.py`、`session_switch_browser.py`、`library-summary-browser.py`、`forms_browser.py`、`profile_wording_browser.py`。除 library-summary 沿用其原 1440/375 宽度外，相关脚本均覆盖 1440/390；文件夹另测 1366×768。
- 文件夹总览实测 1440×900 的 scrollHeight=900，1366×768 的 scrollHeight=768；带上传成功提示、增加自建后八块总览均保持一屏。390px 两列，无横向溢出，已人工检查截图。
- 防串号脚本原断言全部保留，两种宽度均验证延迟简历上传无切换后写入，两账号数据不变；没有新增模型调用。
- 完整后端 `python -m pytest -q backend/tests`：1000 passed、6 failed，耗时 705.43 秒。六项均为 BRIEF-common 已注明可忽略的 `backend/tests/test_information_search_browser.py` 本机环境失败（动态正文 / 公告浏览器读取），未修改相关模块；没有新增文件夹失败。最终新增/加强的文件夹专项另行重跑 5/5 通过。

截图位于 `var/files-proof/`：

- `overview-1440x900.png`、`overview-1366x768.png`、`overview-390.png`
- `overview-upload-1366x768.png`、`eight-tiles-1366x768.png`
- `folder-1440.png`、`folder-390.png`
- `delete-folder-1440.png`、`delete-folder-390.png`
- `custom-folders-1440.png`、`custom-folders-390.png`
- `materials-1440.png`、`materials-390.png`、`report.json`

所有临时数据、构建、日志、测试账号和浏览器产物均在挂载卷。过程日志位于 `/volume/pt-dev/users/yxiang03/tmp/r3c-D/`。浏览器使用指定挂载卷 Python/Chromium 和本地 no_sandbox 包装器；包装器未提交，CI 保留沙箱。

## 未做事项与收尾

- S 负责的材料内部预览与新预览页未做，仅保留独立替换点，避免越界。
- 未启动常驻预览服务；浏览器验收使用各脚本临时端口，不触碰 18120。未推送、未开 PR、未合并、未部署，符合简报。
- 已相对 `feat/r3-int` 完整复查差异、检查文档链接及 `git diff --check`。本任务启动的测试和浏览器进程均已退出；没有需移交的后台服务。
