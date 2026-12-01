# R3d V：证书图片确认与申请表保存顺序

工作树 `privacy-forms`，分支 `fix/privacy-forms`，基线 `60360f96e7`。本轮只处理 BRIEF-V 的两项上线前修复；未修改 `docs/project-state.md` 或 G 负责的三个文件。

## 实现与接口

- 图片上传不再自动识别，只提示「已上传。可以识别证书里的获奖信息」。文件卡片的「识别证书」统一打开页面内对话框，文案与两个按钮按 brief 实现；取消不发识别请求，确认才发送。识别建议仍到个人画像逐条核对，未削弱待确认计数、获奖人不匹配提示、履历关联或防串号规则。
- 现有 `POST /web-api/materials/files/{id}/recognize` 新增 `image_consent`，只有 JSON 布尔值 true 允许执行；省略或 false 返回 422 `IMAGE_CONSENT_REQUIRED`，在模型额度预留前拒绝。新成功回执增加 UTC `consented_at`，同 request_id 重放不再调用模型、不改变同意时间。旧回执缺少该字段时返回 null，读取与已同意的重放仍可用，不补写虚构的历史同意时间。
- API 类型已通过 `npm run api:generate` 重新生成。没有新增接口路径或页面路由，也没有新增数据库表、迁移或依赖。

## 申请表事务与剩余窗口

1. 先检查 request_id 指纹、材料版本、字段/照片、输出内容与大小，并生成本次独占的随机 UUID 输出文件。
2. 固定按画像库→材料库取得 `BEGIN IMMEDIATE` 写锁；在材料锁内再次检查幂等回执、当前版本及所有文件引用的 owner，堵住早期检查后另一标签页提交的窗口。
3. 用原有 `BasicWrite/edit_portfolio` 的版本校验暂存画像修改，画像事务保持未提交。材料事务成功提交后，才提交画像事务。
4. 材料提交失败时直接回滚画像事务，画像内容、版本号及请求回执均不变，不需要追加补偿版本，也不存在补偿 CAS 失败后覆盖其他修改的窗口。失败输出文件在 finally 中清理；并发重放返回先完成的材料并删除本次多生成的输出，成功重放不会再次写画像。

两个库仍是独立 WAL 数据库，不能声称跨库原子性。材料提交成功到画像提交成功之间，若进程崩溃或画像库 COMMIT 失败，可能出现材料及其输出已保存、画像仍是旧版；不会出现申请表提交失败而画像已公开改变。已完成材料的输出不会因画像库提交失败被误删。硬崩溃发生在输出落盘后、清理前仍可能留孤儿，本轮保证可捕获失败的清理，没有另增后台垃圾回收。申请清单同步保持既有的两库提交后行为，同 request_id 重放可补同步，不重复写画像。

## 验证

- `api:generate`、`api:check`、`typecheck`、`test:home`（32项）、`build` 均通过。
- 后端专项49项通过；另补「画像库最终提交失败」边界测试1项通过。覆盖无同意拒绝/模型0调用、记录同意/成功重放、旧回执兼容，申请表早期冲突、锁前并发冲突、request_id冲突、画像冲突、写画像后提交失败、材料最终事务失败、成功保存与并发重放，以及文件元数据和二进制无孤儿。
- `files_browser.py`、`profile_browser.py`、`forms_browser.py`、`session_switch_browser.py` 全部通过；前3项含1440/390px可见状态断言和无横向溢出。`session_switch_browser.py` 原断言未修改，保留pending/fail/invalid身份复查、跨页及跨账号写入隔离。
- 完整 `python -m pytest -q backend/tests`：**1441 passed, 7 skipped**，938.64秒，无失败。全量启动后补入的旧回执兼容与画像库最终提交边界两项均已另行通过；本轮两个专项文件最终共50项通过。未出现 common 所列的6项环境失败。
- 相对基线 `60360f96e7` 完整差异已自行复查，`git diff --check` 通过。没有推送执行 GitHub CI，本地浏览器沿用指定 no_sandbox 包装器，CI 原有沙箱及截图上传不变。

截图与浏览器报告：`var/files-proof/`、`var/profile-proof/`、`var/forms-proof/`、`var/session-switch-proof/`。新增确认状态截图为 `var/files-proof/image-consent-{1440,390}.png` 和 `var/profile-proof/image-consent-{1440,390}.png`。复用现有四个浏览器脚本及 CI `if: always()` 上传步骤，无需新增工作流入口。

浏览器报告中的 checkout 为执行时尚未提交修改的基线SHA；实际验证内容是本轮已提交实现，不代表基线本身具有这些修复。截图均为虚构数据，未使用真实证书。

## 提交

- `b719bad976` — Require explicit image consent before certificate recognition
- `755ce86b65` — Roll back staged profile changes when form saves fail

## 代负责人作出的决定与边界

- 采用未提交画像事务回滚，避免补偿写产生额外画像版本或与并发编辑竞争；两个存储类仅增加调用方事务参数，默认调用行为不变。
- 每次保存尝试使用独立输出文件，避免并发重放的清理误删成功请求共用的确定性文件。
- 不把旧识别回执伪标为已经同意图片上传；后续 POST 即使重放旧请求也必须显式携带同意。
- common 指定的 `r2-materials/frontend/node_modules` 缺少当前锁文件已有的 fflate 和 vosk-browser 类型。恢复工作树原有的、同挂载卷上的 `r3c-release/frontend/node_modules`，没有安装包或改锁文件；Python 仍只读复用指定 `r2-fix/backend/.venv`。
- 所有缓存、日志、数据库和浏览器临时目录位于挂载卷；本轮日志在 `/volume/pt-dev/users/yxiang03/tmp/r3d-V/`。没有使用 GPU、真实模型或生产数据，没有触碰 18120 或 r2 预览脚本。
- 按 brief 不推送、不开 PR、不合并、不发布。真实图片脱敏、真实模型质量及线上/Office 验收不在本轮离线验证范围。
