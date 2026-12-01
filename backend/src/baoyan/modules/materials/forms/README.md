# 申请表

代码与网页入口为 `forms/` 和 `frontend/src/modules/materials/forms/`。复用 `/materials` 页面，`kind=application_form`；新建参数 `view=new&application=<id>&item=<id>`，已有材料 `document=<id>`。接口通过实际 FastAPI/OpenAPI 生成，不新增页面路径。

- `native.py`：python-docx 识别左右、上下、合并单元格和段落占位；pypdf 识别 AcroForm（含勾选/选择域）；在原文件上填入，保留表格、字体、合并与页面/域位置。照片按格子比例嵌入。签名、盖章、只读域与动作按钮保留手工处理。
- `service.py`：模型只把脱敏格子标签对应到字段名；本地读取基本情况和教育履历值。长文本仅用 `profile_facts`，复用简历 `Facts` 防编造检查，未通过的格子保持待填。解析中读取明确字数上下限；不把空白替换成编造的内容。
- `api.py`：`POST forms/upload`、`GET forms/templates`、`POST forms/analyze`、`PUT forms/{id}`。全部校验 owner；每日模型操作额度复用 `assist_calls`，接口每账号每分钟30次。未知网络结果重放同 request_id；失败不自动重试付费调用。
- `FormContent` 存入原 documents/versions JSON；原库行默认 form=null，无新表/列。模板、照片、输出文件均在原文件库，不建第二套存储。仍被任一申请表版本引用的文件不能单独删除。
- 「保存并生成」追加文档版本、写入原格式文件并固定关联 ID；关联清单项时同步 done=true 和确切 material_revision。通用材料包支持该二进制，其他提交导出流程可调用 `service.export(store, owner, document, format)`，不可用文字排版器重排申请表。

补填/主动修改的基本字段走 B 的 `BasicWrite/edit_portfolio`，使用预期资料版本和稳定派生请求号；未改的旧表值不会回滚较新资料。学校特有字段和用户亲自补写的待填长文保存在 `Basic.form_fields`（默认 `{}`，最多100项），原 Basic 字段不改名；该字典不进模型事实。缺失的学校/专业等可按表格标签暂存供下次填写，完整教育履历始终优先，不反向覆盖履历。AI 长文、照片和签名不作为基本字段保存。

R3d V 保存顺序：先校验请求、字段与原格式输出并保存本次独占的随机UUID输出文件，再固定按画像库→材料库的顺序取得 `BEGIN IMMEDIATE` 写锁。在材料锁内重新检查 request_id 指纹、文档版本与文件归属，才通过原有版本写入机制暂存画像修改；材料事务提交成功后才提交画像事务。材料提交失败会回滚尚未公开的画像版本与请求回执，无需追加补偿版本，也不覆盖其他标签页的更新。失败和并发重放会清理本次未采用的输出文件；成功请求重放直接返回原材料，不再次写画像。

两个SQLite库仍分别使用WAL，未引入跨库原子提交：材料提交成功到画像提交成功之间存在很短的窗口。此时若进程崩溃或画像库提交失败，材料及输出可能已保存、画像仍为旧版本；不会留下「申请表未提交但画像已改变」。该边界不伪装成完整分布式事务。申请清单同步仍在两库提交后执行，沿用相同request_id重放补同步的既有行为。没有新表、迁移或依赖。

证件照自动从本人 `other` 分类的图片中选择文件名含「照片」或「证件」的最新一张；用户可以换选其他本人图片或取消。PDF 原字体缺少中文字形时，为该域的正常外观补嵌入 YanluMaterialSans，保留原 DA、可编辑值及版面；文字装不下则报错。输出保留原格式，不做 DOCX→PDF 转换，不安装 LibreOffice。

验证用纯虚构模板和模型桩：`backend/tests/test_application_forms.py`；端到端浏览器 `frontend/tests/forms_browser.py` 覆盖1440/390，截图与虚构样例输出 `var/forms-proof/`（忽略目录）。CI 执行并始终上传证据。负责人共享合约位于主仓库忽略目录 `var/design-refs/r2/CONTRACT-F.md`。

本轮为本地交付，真实学校模板、真实模型内容与上线后 Word/PDF 查看仍按第二轮方案由负责人验收。非常规嵌套表格、内容控件、复杂混排和 XFA 表单未列为已验收范围；网页版预览是近似结构。

第三轮新增 `POST /forms/revise`：仅修改本账号申请表中无资料字段映射的长文本格子，输入为当前格内容与修改要求。调用统一 `private_completion`，上下文过滤隐私，输出检查事实依据、字数和隐私；拒绝时原文不变并返回 dropped。修改本身不落库，统一编辑器通过原 PUT 保存，并用 `ai_field_ids` 标记 AI 格子，避免模型文字成为个人画像事实。用户补写的缺失长文本仍沿用原记忆行为。
