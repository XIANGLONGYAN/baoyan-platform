# 申请表第二轮 F 交付（2026-11-27，本地待审）

工作树 `r2-forms`，分支 `feat/r2-forms`，已按任务合入 B `feat/r2-profile-data`（fast-forward 至 `2c358faf7d`）。不推送、不建 PR、不合并 main、不部署。没有使用 GPU，没有调用真实模型，也没有新增 Python 依赖或改动共享虚拟环境。

## 实现

申请表服务位于后端 `materials/forms/` 与前端 `materials/forms/`，新建沿用 `/materials?view=new&kind=application_form&application=<id>&item=<id>`，已有沿用 `?document=<id>`。MaterialsPage 仅新增一处分发；清单名称「申请表/报名表」补齐路由推断，没有新增页面路径。

- DOCX/AcroForm PDF 上传或从本人文件库/某个申请的既有模板中选择。明确拒绝 .doc、扫描/无域 PDF、损坏/加密文件。
- 原生解析左右、上下、合并单元格、段落占位及 PDF 文本/选择/勾选域，记录标签、位置、短/长/照片类型、明确字数上下限。
- 字段对应调用只有脱敏标签和固定资料字段名清单；程序从 Basic/教育履历读取值。长文只用脱敏 profile_facts，并复用 Facts 检查，拒绝无依据数字、奖项、机构、论文及贡献等内容。
- 核对表三列、待填优先、逐项编辑；签名/盖章保留手工处理。本人证件照自动选取，可改选或取消。按原结构绘制近似预览。
- 保存追加材料版本与原格式输出文件，关联同一文件库、本人申请及清单项，并固定材料版本/打勾。材料列表类型为「申请表」，旧材料包装入真实二进制。引用校验与文件删除共用材料库写锁。
- 幂等上传/模型预占及失败回放/文档提交，乐观锁及30次/分钟接口限流，模型操作复用全站每日200次额度。所有接口校验 owner，前端 await 后写入固定 expectedUser。

## 接口与数据

`POST /web-api/materials/forms/upload`（multipart）；`GET .../forms/templates`；`POST .../forms/analyze`；`PUT .../forms/{id}`。`DocumentRead.form` 为版本化 FormContent，包含模板、解析字段/表格、照片、输出文件及申请/清单关联。原文件接口下载输出，原文档 export 接口仅下载 form.format，禁止重新文字排版或伪装跨格式转换。

B 的 Basic 新增默认空字典 `form_fields`，用于学校特有字段和本人亲自补写的待填长文；仍经 B 的 BasicWrite/edit_portfolio 做版本化整份写入，不进 profile_facts、不发模型。缺失的学校/专业等可按标签暂存供下次填写；完整教育履历优先，不反向覆盖履历。未修改的旧表值不会回滚较新的资料，AI 草稿不会因保存变成资料事实。

没有新增 SQLite 表/列；读取旧 JSON 时采用默认 null/空字典，不重写历史。普通材料保存时省略空 form 字段，保留既有严格旧代码可读的 JSON 结构，原简历旧库迁移断言完整保留并通过。测试实际打开旧材料库和旧资料库，重复 init 后再进行申请表/资料保存。

代码提交：`d284ddfcb6`（原生服务与类型）、`4b381083d9`（回写与PDF外观）、`2422e4a848`（核对页与CI浏览器）、`fbb6e22cd3`（副本清单隔离）、`9c08659f0b`（普通材料旧 JSON 兼容）。

详细合约位于主仓库忽略目录 `/volume/pt-dev/users/yxiang03/code/baoyan-platform/var/design-refs/r2/CONTRACT-F.md`；组件说明见 `backend/src/baoyan/modules/materials/forms/README.md`。

## 替负责人作的决定

1. 识别仅建核对草稿，首次「保存并生成」才打勾关联申请，避免把未核对草稿当成成品。
2. 学校特有字段通过 Basic.form_fields 记忆；C 应按 B 合约整份拷贝保存 Basic。用户亲自补写的待填长文可记忆；AI 长文不自动变成事实。完整教育履历优先于表格补充。
3. 证件照从本人 other 分类、image/* 且文件名含「照片」或「证件」的最新一张自动取，其他图片仅用户主动选择。
4. 原 PDF 西文字体没有中文字形时，只为填写域补嵌中文显示外观，保留原 DA、可编辑值、页框和域位置；照片不能被原白色表单外观遮住。过长不能容纳则报错，不静默截断。
5. 主仓库指定环境缺少 B 的 pillow-heif，按现有锁文件在本工作树 backend/.venv 安装 api/model/message-sources 依赖，不改共享环境，不新增依赖或修改锁文件。
6. 文档、原模板、照片和输出按版本固定；删除仍被保留版本引用的文件返回409。下载保持原格式，不装 LibreOffice、不做 DOCX→PDF 转换。

## 验证

- 完整后端：`backend/.venv/bin/python -m pytest -q backend/tests` **924通过、6跳过**（540.87秒）。这6项为任务说明允许跳过的本机动态官网浏览器/沙箱环境项；测试未删弱，CI仍保留沙箱运行。最终代码为 `9c08659f0b`，记录于 `backend-verified-head.txt`。
- 申请表专项21项全部通过；额外单独复验原HEIC测试及简历旧库/旧代码可读性测试，均通过。既有旧库迁移断言保留，修复的是持久化代码。
- 前端 `api:check`（含独立环境重验）、`typecheck`、`test:home`（17项）、`build` 全部通过，生成类型已提交。
- `frontend/tests` 全部12个浏览器脚本在独立环境通过，包括原防串号测试。新增 forms_browser 使用真实本地FastAPI、合成账号/原生样例、模型桩，在1440/390下断言上传、三种来源、待填优先、修改、资料回写、照片、预览、下载、刷新及已有模板复用，均无页面横向溢出；CI增加运行及 always 上传证据。
- 浏览器本机使用任务指定的忽略目录 no_sandbox 包装器；CI保留沙箱。截图、四类虚构模板和生成文件在 `var/forms-proof/`；日志在 `/volume/pt-dev/users/yxiang03/tmp/r2-F/`（`backend-verified-final.log`、`forms-compatibility-final.log`、`forms-photo-isolated.log`、`browsers-isolated/summary.txt`等），均不提交。

## 验证边界

尚未执行远端 CI、真实模型与学校真实模板验收，也未部署；按公共任务安排留给负责人审核/上线后验证。非常规嵌套表格、内容控件、复杂混排和 XFA 不列为已验收范围；网页是结构近似预览。事实检查复用已有规则，不声明能替代本人核对或完整语义真实性审计。
