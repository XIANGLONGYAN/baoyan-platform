# 模板库底座 A 交付报告（2026-12-02）

分支 `feat/template-library`。底座已完成，全部本地提交；未推送、未开 PR、未合并、未上线。未修改 CONTRACT.md 或 B/C 负责的正式模板。

## 提交

- `3cf982c26f`：注册表、填充、转换缓存、鉴权接口与导出接入。
- `83eb640f8a`：模板库页面、编辑器、七种版式、生成类型和 CI。
- `1b3eee69c6`：转换进程清理、队列隔离与回归测试。
- `ce30aa3ce2`：旧列表接口兼容、模板条首屏布局。
- `c0a35dc983`：关闭查看器自动缩放，保留已校验字号。
- `d3077c554e`：复用显式配置的共享字体缓存，完善慢机测试等待。
- 文档收尾：本报告所在提交。

## 实现与接口

已实现：启动扫描校验并跳过坏模板；Word 自动转义、空值、照片与自然分页；PPT 七版式、形状关系复制、字号测量与溢出拒绝、讲稿备注；原生文件/PDF 导出及预览；模板库分类、筛选、翻页、下载、选模板新建；缩略图模板条；1.2 秒预览防抖与保留旧图；旧模板兼容；wheel 规则检查及 CI 配置。

新增接口均需登录：

- `GET /web-api/materials/template-library`
- `GET /web-api/materials/template-library/{id}/images/{name}`
- `GET /web-api/materials/template-library/{id}/download`

引擎调用：`registry.get()` 取得模板；`engine.word()` / `engine.ppt()` 填原生文件；`engine.render_pdf()` 转 PDF；统一导出使用 `export_document(..., store=..., owner=...)`。照片只从当前用户文件库读取，宽 25mm。详见材料模块 README「文件模板」。

Office 每进程并发 1，排队 90 秒、转换 60 秒；超时清理整个转换进程组。PDF 缓存位于材料数据目录，SHA-256 覆盖编号、模板字节、内容与照片，超过 200 MiB 删除最旧 PDF。每次独立 Office 配置，字体缓存优先使用显式绝对路径 `XDG_CACHE_HOME/fontconfig`，否则回落数据目录。

## 验证

- 后端共 1550 项：1549 项验证通过；1 项服务器专用转换自检因本机缺少 `fc-list` 未能完成。首轮两项小红书等待/HTTP 超时均已单独复验通过；7 项默认浏览器环境跳过项已补跑通过。分组清单、原始失败和复跑日志均保留。
- 最终模板专项：**12 项全通过，31.59 秒**；包含真实 LibreOffice Word/PPT 预览与导出、空/长/特殊字符、照片隔离、七版式、图片关系、溢出、缓存、队列、鉴权与 409。
- `api:generate`、`api:check`、`typecheck`、`test:home` **32 项**、`build` 通过。
- `template_library_browser.py`、`materials_hub_browser.py`、`materials_editor_browser.py`、`ppt_browser.py`、`material_preview_browser.py`、`session_switch_browser.py` 在 **1440 / 390** 完成交互验收；最终材料制作页、只读预览及账号切换独立复验退出码均为 0。
- 曾出现冷字体缓存转换超时。两页 PPT 对照的页数与文字一致：冷缓存约 51–62 秒，热缓存 2.7 秒；改用共享字体缓存后实测 6.2 秒，材料制作页完整复验通过。产品转换上限未放宽。
- CI 已加入 LibreOffice、中文字体和 fontconfig 安装，以及模板库浏览器测试和 `if: always()` 证据上传；远端 CI 尚未运行。

## 证据

- 真实 Office 模板库报告、截图、DOCX/PPTX/PDF：`var/template-library-proof/`；总报告 `report.json`，两种宽度均标记 `native_exports: true`。
- 示例截图：`1440-resume-grid.png`、`390-presentation-detail.png`、`390-presentation-workspace.png`。
- 其余浏览器报告：`var/materials-hub-proof/`、`var/materials-editor-proof/`、`var/ppt-proof/`、`var/material-preview-proof/`、`var/session-switch-proof/`。
- 原始日志、分组清单、对照实验与进程核验：`/volume/pt-dev/users/yxiang03/tmp/tpl-A/`。本任务后台进程已核验退出。

## 代负责人作出的决定与未做事项

缓存键额外包含模板文件字节；照片沿用申请表候选列表第一张；双栏奇数要点左侧多一项；旧列表接口仍只返回原来两项，编辑器文件模板来自新接口；模板条只显示缩略图，确保 1366×768 创建表单首屏可见；复用已配置的字体缓存，保留未配置时的数据目录回退。

正式 Word/PPT 模板由 B/C 合并，LaTeX 由 Claude 接入，本分支只提交测试 fixture 生成代码。未调用真实模型，未发布线上服务。服务器专用 `fc-list` 自检留待安装相应工具的 CI/服务器执行。
