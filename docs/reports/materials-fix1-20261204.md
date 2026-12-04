# 我的材料返修（2026-12-04，本地，未发布）

工作树 `mat-integ`，分支 `feat/materials-simplify`，基线 `30f36b98e7c852882df95bc57b377f45bc50fc6f`，本轮修改留在工作区。修复 `/files` 重定向到 `/materials` 后证书识别入口丢失，以及画像浏览器用例仍依赖五个旧文件夹的问题。

## 修改

- 从 `EvidenceLibrary` 提取共用 `CertificateRecognition`，图片预览与旧文件模式使用同一同意文案、请求、错误提示及结果入口。勾选确认无身份信息或已遮挡后才可提交，POST `/materials/files/{id}/recognize` 固定携带 `image_consent: true`、原账号和稳定请求编号。上传、预览、取消及 GET 历史均不调用识别模型。
- 结果显示未确认记录条数及「去个人画像确认」。个人画像原有逐条核对、默认不选中、修正及确认写入逻辑保持不变。
- 修复内层画像对话框的 close/cancel 事件冒泡，避免取消识别或按 Escape 时外层文件预览同时关闭；两条行为加入浏览器断言。
- `profile_browser.py` 改用真实系统「做好的材料」及新页面条目、上传入口，覆盖 `/files` 重定向、证书识别、历史恢复、仅写入勾选项、关联文件删除 409 `FILE_IN_USE`、当前简历替换与去重。当前简历操作通过个人画像名片；新预览没有删除按钮，删除保护直接验证真实 API。移除旧页面分类、移动、拖拽及文件改名控件断言，文件夹管理继续由独立用例覆盖。空态断言改为唯一系统文件夹。
- 测试证据目录支持 `BAOYAN_UI_PROOF_ROOT`；服务冷启动等待由 10 秒改为 60 秒，与模板库脚本一致，不改变页面行为等待。

## 验证

| 检查 | 结果 |
| --- | --- |
| `npm run api:check` | 17 组实际 API 类型一致 |
| `npm run typecheck` | 通过 |
| `npm run test:home` | 32 通过，0 失败 |
| `npm run build` | 通过，保留既有大 chunk 提示 |
| `frontend/tests/profile_browser.py` | 1440 / 390 全流程通过 |
| `frontend/tests/materials_folders_browser.py` | 1440 / 390 通过 |
| `frontend/tests/files_browser.py` | 1440 / 390 通过 |
| `frontend/tests/template_library_browser.py` | 1440 / 390 通过，未启用 catalog-only，真实 LibreOffice Word/PPTX/PDF 导出通过 |
| `git diff --check` | 通过 |

画像流程使用真实本地账号、HTTP API 和 SQLite，证书模型为服务端固定合成响应；文件夹独立用例使用合约桩；模板库使用临时原创模板及真实转换。已查看桌面/窄屏同意与结果截图。未进行真实模型质量评测或线上验收。

所有本轮临时目录、浏览器 profile、截图、合成账号和模板、日志均在 `/volume/pt-dev/users/yxiang03/tmp/mat-integ`；证据为 `proof/profile-proof/report.json`、`proof/template-library-proof/report.json`、各 `proof/*-proof/` 截图和 `fix1-*-browser.log`。Python 环境为挂载卷上本工作树 `.venv`，使用系统 `/usr/bin/python3.12` 与锁文件依赖；本地容器浏览器通过任务目录启动器使用已安装 headless shell 与 `--no-sandbox`，CI 脚本沙箱设置未修改。没有修改后端、推送、开 PR、合并或发布，也没有使用 GPU。
