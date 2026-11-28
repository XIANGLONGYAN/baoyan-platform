# 个人画像与文件夹

第三轮（2026-11-28，本地待整合）：`/profile` 只呈现名片、履历和目标；文件管理进入独立的 `/files`。我的资料的四个标签为入门问卷、个人画像、材料制作、文件夹；首次入口仍根据 `questionnaire_started` 选择问卷或画像。

- 名片展示姓名、本科背景、研究方向、关键数字，以及当前简历文件名与上传日期。上传/替换走 `keepCurrentResume`，按账号哈希去重并入统一文件库。
- 桌面履历与目标为 3:2 两列，900px 以下上下排列。十类履历、前四项精选、卡片详情、翻面与减少动态效果保留。详情直接展示关联图片，履历编辑只能勾选库中已有文件。
- `EvidenceLibrary` 分为文件管理和待确认建议两种显示模式。图片上传自动识别，文件夹提示“去个人画像确认”；画像顶部读取已存的识别记录，显示待确认总数，刷新不重调模型。仍默认不选中任何建议，确认前可修正，确认选中项后才写履历。
- `/files` 按做好的材料、获奖证书、成绩与排名、语言成绩、简历、其他分组。生成材料只读 `/materials/documents`，显示类型、更新时间，并链接 `/materials?document=<id>`；`submission_package` 类型与 M 的 R3 schema 对齐。旧 `/materials/packages` 单独保留 ZIP 下载。
- 上传文件有缩略图、分类、下载、重命名、删除、拖拽和当前简历操作；关联履历的文件须先解绑。识别范围沿用图片接口，不对 PDF 证书虚构识别成功。
- 请求统一使用 `shared/http.ts`，异步链写请求传原始 `expectedUser`，卸载后停止后续写入。画像编辑保留乐观锁、稳定请求编号、冲突草稿和未保存修改确认。没有新增后端 API、数据库结构或依赖。

浏览器验收脚本：`profile_browser.py`、`files_browser.py`、`profile_identity_browser.py`、`profile_wording_browser.py`、`session_switch_browser.py`、`library-summary-browser.py`；1440 / 390px，真实合成账号和 SQLite，模型仅为桩。证据分别在 `var/profile-proof/`、`var/files-proof/` 等目录，CI 的截图上传保留 `if: always()`。独立分支的 Q/M 界面仍是 R2；整合后须按其 R3 流程更新跨模块脚本并重新验收，不能用此处证据代替整合结果。

## 文件夹总览调整（R3b，2026-11-28）

`/files` 默认显示六个文件夹对象，桌面三列、手机两列。每块显示数量和最近三项预览；上传图片使用已有缩略图接口。旧材料包计入「做好的材料」数量，并在该文件夹内部单独分组下载。列表请求失败时数量显示「—」并保留重试，避免误报为空。

- 使用 `/files?folder=materials|award_certificate|transcript|language_score|resume|other` 切换内部视图，浏览器后退可回总览；未知参数回总览。
- 页头统一「上传类别 / 上传文件 / 制作新材料」。总览默认自动分类，内部默认当前文件类别；「做好的材料」不是上传类别，其内部上传使用页头所选类别（初始为自动分类）。整页（包括导航和留白）接受拖拽，在上传文件夹内部拖拽固定使用当前文件夹类别。
- `EvidenceLibrary.renderHeader` 将原有上传操作接入页头，文件卡片仍保留分类、重命名、下载、删除、识别记录和当前简历功能；`mode="suggestions"` 不监听拖拽，原有逐条确认流程不变。
- 样式仅新增 `files.css`，没有修改与 N 共享的 `profile.css`。总览将主内容底部留白收至 36px、文件夹高度设为 196px，上传成功提示出现后仍满足桌面一屏；详情保留全站底部留白。旧 CSS 待整合清理清单及测试实测见 `docs/reports/r3b-F.md`。

专项验收 `files_browser.py` 包含 1440×900、1366×768 总览高度测量及 390px 两列截图，覆盖 URL 后退、空文件夹、页头自动/指定分类、全页拖拽、文件 CRUD、关联保护、当前简历、材料深链接及旧 ZIP。CI 沿用已有 `var/files-proof/` 的 `if: always()` 上传步骤。
