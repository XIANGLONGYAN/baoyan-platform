# R3c S：材料制作一屏与材料预览页

2026-11-29，本地工作树 `r3-onescreen`，分支 `feat/r3-onescreen`。未推送、未开 PR、未合并、未发布；不修改 `docs/project-state.md`。

- `5f330d2633 Keep material editing within the viewport and add shared read-only previews`：制作一屏、共用预览/导出、只读预览路由及验收。
- `ade4ecf4ea Key package previews by immutable plan and strengthen viewport evidence`：不可变计划缓存修正、修改后返回预览回归、导出按钮可视断言及当轮证据重置。
- 实现补充二第 1 条及第 2 条中的材料列表/预览：制作页桌面固定在应用剩余高度，两栏等高；聊天记录、手动编辑、预览分别在栏内滚动，输入/发送/审阅和导出各固定在相应栏内。手机上下排列，允许纵向滚动。
- 新增 SPA 路由 `/files/materials/:materialId`（后端 UUID 路由、登录返回白名单同步）。显示返回、标题、类型、更新时间、导出及“去修改”。从文件夹材料卡片进入；回改仍走 `/materials?document=<id>`。没有新增业务 API 或数据库迁移。
- 共用 `MaterialPreview` 和 `materialExport`，保留简历/PPT 的既有渲染和翻页、申请表近似预览、提交文件包清单/缺失项及原格式下载；文字材料增加本地 A4 分栏翻页。制作页导出前仍先完成自动保存。
- 文件夹仅改“做好的材料”内部卡片的链接及对应测试；卡片原本已有标题、类型、更新时间和图标，保留布局。总览、上传、自建文件夹和旧材料包删除由 D 负责。

## 实测与测试

常规制作页在 1440×900 时页面 scrollHeight=900，两栏均约 716.81px；1366×768 时 scrollHeight=768，两栏均约 584.81px。失败、409、长手动编辑等状态分别记录于各 proof 目录的 `workspace-layout.json`，两栏高度差均不超过 2px；390px 无页面横向溢出。

验收包括 `materials_hub_browser.py`、`materials_editor_browser.py`、`ppt_browser.py`、`forms_browser.py`、`files_browser.py`、新增 `material_preview_browser.py`、`session_switch_browser.py`、`profile_wording_browser.py`。新预览测试覆盖真实账号/API/SQLite、各类渲染分支、真实多页简历/PPT/长文字翻页、原生导出、修改/返回、刷新深链接和另一账号的文档/计划/导出拒绝访问；文件包手动修改后立即返回预览时，延迟新计划响应并断言不会显示旧计划。所有模型使用桩。新增 CI 验收及 `if: always()` 截图上传。

前端 `api:check`、`typecheck`、`test:home`（26 项）和 `build` 已通过。上述 8 份浏览器脚本全部通过，保存/409/撤销/审阅/导出、首稿等待/失败及防串号断言保留。四组制作验收共 111 条状态/尺寸记录，桌面高度差实测最大 0px。完整后端 `python -m pytest -q backend/tests`：996 passed、6 failed，耗时 650.99 秒；6 项均来自 brief 已允许忽略的 `backend/tests/test_information_search_browser.py` 本机浏览器环境问题，具体为 2 个动态渲染延时用例、1 个通知标题用例、2 个 Unicode/截断用例及 1 个动态尾部版本用例。错误包含 OFFICIAL_BROWSER_UNAVAILABLE、MODEL_QUOTA_OR_AUTH 及对应下游空结果断言。本轮未修改这些测试或降低断言。日志在 `/volume/pt-dev/users/yxiang03/tmp/r3c-S/backend.log`。

截图/报告位置：

- `var/material-preview-proof/`（五类材料桌面/手机、翻页、拒绝访问、原生导出、report.json）。
- `var/materials-hub-proof/`（全部材料、首稿等待/失败、409、深链接；含 1440×900、1366×768、390）。
- `var/materials-editor-proof/`、`var/ppt-proof/`、`var/forms-proof/`（自动保存、撤销、审阅、手改、冲突及高度数据）。
- `var/files-proof/`、`var/session-switch-proof/`、`var/profile-wording-proof/`（原回归证据）。

## 代负责人决定及边界

1. 采用建议的 UUID 预览路由；不新增接口，复用既有 owner 校验和 expectedUser。
2. 桌面以应用 flex 剩余高度分配空间，901px 起双栏；手机继续自然文档流。页头把返回、标题和保存状态合为一行。
3. 文字预览按当前可用 A4 尺寸本地分页；不另写导出渲染器，PDF/Word 仍由原生后端生成。文字预览页码可能随窗口变化，导出排版仍以导出文件为准。
4. 为避免与 D 冲突，不改文件夹总览和旧材料包；材料卡片使用既有图标，未新增缩略图接口或请求。
5. 浏览器测试服务器沿用既有临时空闲端口方式，自行退出；未启动常驻预览，未占用负责人端口 18120。未使用 GPU、未调用真实模型、未新增依赖。
