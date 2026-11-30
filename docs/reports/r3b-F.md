# R3b F：文件夹重做交付

2026-11-28；工作树 `r3-files`，分支 `feat/r3-files`，基于 `feat/r3-int`。遵循 common 与 BRIEF-F，后者优先。

## 提交

- `2875c44d6b` — `Redesign files as compact folders with page-wide uploads`：界面、样式、浏览器验收及 CI 名称更新。
- `b13b199047` — `Keep folder overview within the viewport after uploads`：补测并修复上传反馈导致的小屏桌面纵向滚动。
- 本报告与模块 README 另以英文说明提交，最终提交号见交接消息和本分支 `git log`。

## 完成范围

- `/files` 默认六块文件夹：做好的材料、获奖证书、成绩与排名、语言成绩、简历、其他；桌面三列、手机两列。每块有文件夹图标、总数、最多三项最近内容，图片从现有缩略图接口读取；空文件夹仍可进入和上传。
- 页头保留 h1 / 灰色副标题，右侧统一类别选择、黑色「上传文件」和次按钮「制作新材料」。删除独立「上传简历」、原大块上传工具栏及局部拖拽框。
- 以 `?folder=<key>` 打开内部视图，浏览器后退回总览，顶部「← 文件夹」也可返回。内部只显示该类别文件，保留缩略图下载、分类、重命名、删除、证书识别/识别记录、设为当前简历、替换及当前标记。
- 整个 document 接收文件拖拽，进入时显示覆盖提示，放下后调用原上传流程。总览使用自动分类或所选类别；五个上传文件夹内部拖拽固定当前文件夹类别。
- 做好的材料位于独立文件夹，卡片显示标题、现有类型映射和更新时间，链接 `/materials?document=<id>`；原文字型 PPT 仍显示「介绍与答辩提纲」。旧材料包在其下独立分组，保留真实 ZIP 下载。
- 图片上传自动识别后仅提示去个人画像确认，不自动写履历；已关联履历的文件仍由后端拒绝直接删除。`mode="suggestions"` 的逐条确认逻辑保持原样，不监听上传拖拽。
- 所有文件与材料请求继续通过 `request()`，带 `expectedUser`；识别/替换的异步链沿用账号与卸载检查。`session_switch_browser.py` 仅增加进入「简历」文件夹的两行，所有防串号断言保留。

没有新后端接口、数据库迁移、依赖或 SPA 路由。新增 URL 参数键为 `materials / award_certificate / transcript / language_score / resume / other`，沿用 `/files`。没有改 `ProfilePage.tsx`、`profile.css`、`docs/project-state.md` 或 N 的其他文件。

## 验证

- `npm run api:check`：通过，所有生成类型与后端一致。
- `npm run typecheck`、`npm run build`：通过。
- `npm run test:home`：25/25 通过。
- `files_browser.py`：1440 / 390 通过；另实测 1366×768；真实合成账号、SQLite 与文件接口，模型为桩。覆盖六块名称/数量/预览、URL 后退、空文件夹上传、自动与指定分类、内部默认分类、全页拖拽、重命名/分类/删除、先解绑再删除、下载、手动识别及查看记录、当前简历设置/替换、材料类型/链接、旧 ZIP 和制作入口。
- `profile_browser.py`、`session_switch_browser.py`、`library-summary-browser.py`、`profile_wording_browser.py`、`profile_identity_browser.py`：全部通过。`profile_browser.py` 只调整 `/files` 段落和空文件夹断言，个人画像页原断言未改；资料库脚本无需变更。
- 完整后端 `python -m pytest -q backend/tests`：988 通过、6 失败，耗时 681.84 秒。失败全部位于简报已列明的 `test_information_search_browser.py`；为本机 Chromium 沙箱启动不可用（`OFFICIAL_BROWSER_UNAVAILABLE`）及后续兜底失败，未修改无关测试或降低 CI 沙箱要求。日志：`/volume/pt-dev/users/yxiang03/tmp/r3b-F/backend.log`。
- 追加边界回归曾复现上传提示令 1366×768 的总览高度达到 782px；收紧卡片后复测为 768px，新增截图和机器断言覆盖此状态。
- 相对 `feat/r3-int` 完整差异已自审，`git diff --check` 通过。未推送、未开 PR、未合并、未部署，未调用真实模型。

| 总览尺寸 | scrollHeight | innerHeight | 结果 |
| --- | ---: | ---: | --- |
| 1440×900 | 900 | 900 | 无纵向滚动，六块完整可见，无横向溢出 |
| 1366×768 | 768 | 768 | 无纵向滚动，六块完整可见，无横向溢出 |
| 1366×768（已上传提示） | 768 | 768 | 无纵向滚动，无横向溢出 |
| 390×844 | 允许滚动 | 844 | 两列，控件和卡片无横向溢出 |

截图与机器报告：

- `var/files-proof/overview-1440x900.png`
- `var/files-proof/overview-1366x768.png`
- `var/files-proof/overview-390.png`
- `var/files-proof/overview-upload-1366x768.png`（带「已上传」提示的总览）
- `var/files-proof/folder-1440.png`、`folder-390.png`
- `var/files-proof/materials-1440.png`、`materials-390.png`
- `var/files-proof/report.json`

CI 已有此脚本及 `if: always()` 的 `var/files-proof/` 上传，本轮保留并更新步骤名称。其他回归截图在其原 proof 目录。完整本地日志位于 `/volume/pt-dev/users/yxiang03/tmp/r3b-F/`，浏览器服务均为脚本内部临时服务，运行完成自动退出。

## 代负责人作出的决定

1. 预览最多展示最近三项。上传文件按创建时间倒序，生成材料按更新时间倒序；旧材料包计入「做好的材料」总数，在预览尚有空位时补入。
2. 「做好的材料」不是合法上传类别，在其中点上传/拖拽使用页头所选类别（初始为自动分类；从总览进入时保留主动选择）；其余五个内部视图点上传默认当前类别，拖拽固定放进当前类别。页头仍允许主动选择其他上传类别。
3. 未知 `?folder=` 回总览。列表读取失败时数量为「—」且显示重试，不把未知状态显示为零或「空」。
4. 仅总览将主内容底部留白缩至 36px，六块桌面和手机均为 196px 高，另为上传成功提示留出空间；详情保留全站底部留白。文件夹是可聚焦的整块链接，去掉整块下划线；内部不重复画当前文件夹标题。
5. 新样式全放 `files.css`，使用现有令牌；文件夹作为独立对象使用细边框，不引入额外区域面板或阴影。

## 留给整合者的旧 CSS 清单

按要求没有修改 `profile.css`。以下旧规则在当前 TSX 中已无使用，合并时可删除：

- `.pb-library-toolbar`
- `.pb-upload-controls`、`.pb-upload-controls label`
- `.pb-dropzone`、`.pb-dropzone.is-dragging`
- `.files-page .files-documents li > a`（包括 640px 媒体规则）
- `.files-documents strong`（与 `.files-packages > li > span` 共用声明，须保留后者）
- `.files-documents time`（与 `.files-packages time` 共用声明，须保留后者）

另 `.files-page .pb-library { margin-top:36px; }` 已被 `files.css` 的同选择器覆盖为 0，可删除旧声明。`.files-packages` 仍用于旧材料包，`.pb-library-notice`、`.pb-file*` 仍有实际使用，不应整体删除。

## 未做事项

没有发布公网预览、接入真实模型或上线：本次仅交付独立分支，由负责人统一整合。没有清理共享 `profile.css` 或更新项目全局状态，按 BRIEF-F 留给整合者。没有修改材料制作界面或画像界面；它们由其他执行方负责。
