# 材料工作台扩展验收

2026-11-18，独立工作树 `yanlu-materials-expansion`，分支 `feat/materials-expansion`。从 main `291bf3e71afdba2c99ce9bfb97c104b5bffec88c` 开发；首批提交 `3fd3159ca` 为筛选/档案选版，其余增量在后续提交。只提交PR供用户审核和手动合并，本报告不是生产验收或已上线声明。

## 最终行为与范围

所有新增操作位于 `/materials`，保留原入口、深链接、原件、七类制作、问卷、账号、档案确认与历史版本。未改全局路由、侧栏、首页样式或共享任务/模型层。

| 功能编号 | 本批结果 | 边界 |
| --- | --- | --- |
| ZL-M02、M28 | 名称/材料类型/本人核对状态组合筛选、空态与清除，网址持久条件，材料深链接及编辑继续可用 | 未增加原件分类标签/目录批量上传 |
| ZL-A09 | 起草时明确选确认档案版，显示该版背景，默认仍为最新；结果沿用原profile_revision/hash | 不改其他模块档案选择流程，未强制新用户建档 |
| ZL-M12（部分） | 当前编辑稿非空白字符/英文词/段落统计，长句与可能占位提示 | 本地客观信号，无模型、语义评分或自动改字 |
| ZL-M14、M11（部分） | 指定已保存源版本，创建独立可编辑目标/通用/长短/翻译用途副本；保留copy_context，核对状态重置，幂等回执 | 不自动压缩、扩写或翻译；不继承旧导师批准/模型调用量，不回写档案 |
| ZL-M21（部分）、M22 | 本人选择版本/格式/原件及顺序，确认制作固定ZIP；内含导出、原件、manifest与材料来源快照；重试去重、SHA校验、历史包下载和删除 | 不判断全文与附件的语义证明关系；不把制作等同投递，不自动改申请清单；目标为本人填写的描述 |
| ZL-M18（部分）、M20 | 指定保存版真实PDF页图，可历史选版/翻页；导出显式固定当前显示的保存版本 | 使用已有基础PDF版式，未实现精细模板、DOCX/PPTX真实预览或合并PDF申请册 |

## 数据与接口

- 在既有 `materials.sqlite3` 增加 `material_packages`，不改旧表/旧JSON正文。副本复用已有 `material_commits`，`DocumentRead.copy_context` 可空，旧记录默认兼容读取。
- 包创建时冻结材料 ID + revision 或原件 ID + SHA；原件必须是当前账号可读普通文件。ZIP与元数据/请求回执同事务保存，失败不留下半包；并发同请求只产生一个保存结果。原件或源材料后来编辑/删除，已保存ZIP仍可读。
- 每包最多30项、未压缩内容及ZIP均限20MiB；每账号最多20包/100MiB ZIP。删除包移除保存内容及清单正文，保留去重回执，不重建旧结果；不删除任何源材料。SQLite磁盘文件可能保留已释放页面，沿用私有备份策略，不承诺物理即时擦除。
- 新路由仍在 `/web-api/materials`：`POST /documents/{id}/copies`；`GET/POST /packages`；`GET/DELETE /packages/{id}`；`GET /packages/{id}/download`；`GET /documents/{id}/preview?revision=N&page=1`。精确契约见实际后端模型与OpenAPI。
- `materials`、`resume-review`、`mentor-outreach` 的生成类型随 `DocumentRead` 可选字段更新；后两模块没有业务改动。申请方继续按原 `material_id + material_revision` 读取，无新前置接口。全站装配文件 `web.py`、共享 `jobs.py`/HTTP/模型层均未改。
- 复用既有PDF导出、OFL字体和 `reading.images.pdf_page/encode`（包含PDFium锁）。不新增服务或运行依赖。
- workflow文件保持原样；现有CI调用的 `test:home` 同时执行首页和材料测试，另保留 `test:materials` 供专项运行。

## 本地验证

环境：macOS，Python3.13.12，Node25.8.2，锁文件依赖；Playwright独立 headless Google Chrome、独立browser/context，临时合成账号/数据库。本轮没有读取生产账号/学生资料，没有运行外部采集或发信/申请。

- 完整后端：`uv run --project backend --extra api --extra model --extra message-sources --frozen pytest -q`：**451通过**。新增 `test_material_packages.py` **9项**涵盖副本与历史/重放、真实ZIP内容和哈希、旧数据增量建表、配额与错误、损坏/符号链接源文件拒绝、并发幂等、真实PDF分页渲染及Cookie账号隔离。原材料、简历修订、导师衔接、申请和面试测试包含在全量内。
- 前端：12模块API类型一致，TypeScript和生产构建通过；首页Node6项、材料Node3项通过。材料测试包含组合筛选、无效显式档案不能回退和文本检查边界。
- 真实浏览器页面操作 **15组检查通过**，1440×1000 与375×900：选档案v1并观察生成请求/结果；组合筛选与空结果不丢编辑；筛选/档案/正文草稿刷新；诊断提示与保存新版本；源v1另存副本并编辑/核对/刷新；材料/原件选择及排序；附件清单刷新后重新确认；ZIP下载SHA与清单逐项内容；删除源附件后旧包仍可下载；375px展开清单无横向溢出；真实PDF页图及历史选版；多窗口409保留本地草稿；退出换空账号清空清单和私有列表；无效档案禁用生成；原件上传及逐字节下载；受控409组包错误保留清单并重试保存；删除包后源原件仍可读。
- 浏览器console/pageerror未发现JavaScript异常。错误恢复验证中的409由本地浏览器路由注入，仅验证错误显示与保留输入；实际后端错误/配额/隔离另由上述Cookie+SQLite专项测试覆盖。
- 原先的TXT断言错误要求保留Markdown标题符号，已按现有TXT导出语义修正；最初浏览器精确标签定位超时已修正，正文补充稳定可访问名称。失败和修复过程保存在忽略目录，未将失败记录当通过。

## 模型、外部与线上范围

浏览器起草使用明示的 `synthetic-preview` 适配器，`model_requests=0`，用于验证指定旧档案确实到达原生成服务及被保存。本机已有 `.env` 的模型配置预检实际返回 `MODEL_NOT_CONFIGURED`；本轮**0次真实模型调用**，没有为了确定性功能修改服务器配置或重复付费任务。模型传输、提示与事实规则未改，本报告不新增内容效果验收结论。

本轮不部署、不修改生产数据。PR/CI结果以本PR当前HEAD及GitHub checks为准；代码合入仍由用户手动完成。浏览器context/browser及本轮临时服务已关闭，临时账号/数据库已随服务退出清理；私有验收输出在忽略的 `var/materials-expansion-qa/`。

## 截图

均为本地合成资料，非真实学生，PDF页图确由导出结果渲染。

[桌面完整工作台](desktop-material.jpg) · [手机完整工作台](mobile-material.jpg) · [桌面附件清单](desktop-package.jpg) · [手机附件清单](mobile-package.jpg)

![桌面固定版本材料包](package-desktop-viewport.jpg)

![手机固定版本材料包](package-mobile-viewport.jpg)

![真实PDF保存版预览](pdf-preview-desktop.jpg)

## 剩余项

自动生成长短/中英文同源稿、精细简历/PPT模板与排版、经历附件的细粒度事实关联和确认回写、合并PDF申请册、整包导入恢复仍未实现。这些需要另外明确事实/模板/版本规则及相应验证，不混入本批可审核增量。

推送过程：GitHub OAuth凭据拒绝修改workflow（缺少workflow scope）。已恢复workflow原文件，把材料测试接入既有前端测试命令；未扩大凭据权限。
