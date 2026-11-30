# D 申请材料合约（2026-11-27）

分支 feat/r2-materials。复用 /materials，无新增 SPA 路径。所有接口 /web-api/materials 前缀，所有 owner 由会话推导；前端 request() 写请求固定 expectedUser。

## 页面分发
- 新建 /materials?view=new&kind=resume|presentation|application_form|smart&application=<UUID>&item=<UUID>。
- 打开 /materials?document=<UUID>。resume+content→ResumeEditor；presentation+ppt_content→PptWorkspace；其他旧文字→SmartEditor；application_form 分支留给 F 最小接入。
- 旧文字 resume 的“转成结构化简历”保持文档 ID，追加修订，不删除旧正文历史。
- SmartEditor 导出只提供 PDF/Word。旧材料包只提供下载。

## 共用材料类型 / 关联
- Kind 新增 custom、application_form（F 可直接复用）。DocumentRead / DocumentSummary 的 application_id 通过 document_applications 关联表补充；不向旧 documents/versions JSON 加新字段。
- ProjectData 新增 material_requirements:string（默认空，≤12000字），保存学校要求原文。旧 JSON 无字段仍可读。
- POST /submission/links：{request_id,application_id,document_id,item_id?:UUID|null,revision:int}→ProjectRead。校验所有 owner；若有 item，则固定文档 revision 并 done=true，写回 ApplicationStore，两个页面共享同一 ChecklistItem。
- POST /submission/documents/{id}/copies：{request_id,application_id,source_revision,title}→DocumentRead。复制正文/简历/PPT结构，关联目标申请。已按 F 合约预留 form 元数据复制和 forms.service.export 原格式适配；F 尚未合入此树，前端 FormWorkspace 两处分发需由负责人合并时保留，原格式填表联调不在 D 的独立验收中。

## 提交文件
- POST /submission/applications/{id}/requirements：{request_id,expected_revision,text}→ProjectRead。模型只提取原文明示的名称，保留原清单与关联；同名不重复，新增项目用稳定 UUID；原文保存 material_requirements。
- POST /submission/applications/{id}/plans：{request_id,instruction?:string}→SubmissionPlanRead。
- Plan={id,application_id,application_revision,profile_revision,created_at,requirements,entries,missing,format:'pdf'|'zip',max_bytes,file_hashes}。
- entries=[{source:'document'|'file'|'awards_summary',id?:UUID,revision?:int,name,format:'pdf'|'docx'|'pptx'|'original'}]。document 固定本人版本；file 固定本人 sha256；awards_summary 从本人固定履历版本生成 PDF 表格，无 id/revision。模型选择只能来自本次提供的本人清单。
- POST /submission/exports：{request_id,plan_id,format?:'pdf'|'zip',max_bytes?:int}→SubmissionExportRead={id,application_id,plan_id,created_at,filename,format,bytes,sha256,included,missing}。
- GET /submission/applications/{id}/exports→历史[]；GET /submission/exports/{id}/download→PDF/ZIP。
- 程序排序/安全命名/合并/压缩，绝不执行模型代码。合并接受材料 PDF、证明 PDF/图片，其他原件保留 ZIP；不得把 Word 原件转成失真的纯文字 PDF。逐级压缩，仍超限返回 SUBMISSION_SIZE_LIMIT，绝不遗漏源文件。计划 id / 导出 id 都按 owner 隔离。

## 智能材料
- POST /smart：{request_id,kind:'statement'|'research_plan'|'outreach'|'introduction'|'recommender_brief'|'custom',prompt,language:'zh'|'en',application_id?,item_id?,profile_revision?,blank:false}→DocumentRead。blank:true不调用模型。关联申请自动带要求。自动选本人最多三份可读证明文字（脱敏）；检查新增事实。资料 revision 未指定时用最新。
- POST /smart/revise、/smart/review：{request_id,document_id,body,instruction?,application_id?}→SmartAssistRead={changes:[{id,start,end,before,after}],issues:string[],dropped:string[],summary}。start/end 为 Unicode 码点位置。只提出变化，不保存。前端逐处采用/撤销；含无依据数字、机构、级别、成果或能力的段落被拒绝。联系方式替换为不透明占位符，模型返回后仅在本地恢复。
- POST /smart/{resume_document_id}/structure：{request_id,expected_revision}→DocumentRead。复用 extract 后保存结构化简历；旧历史保留。

## 请求与错误
submission_requests 持久 owner+request_id 回执，操作/内容不符409；完成重放，失败不重复付费调用。AI 每账号同时1个/全局20个有效pending/每日100次；失败也计数，手动创建、关联、复制和程序导出不占模型额度；旧回执启动补 is_ai 列并保留历史。所有测试用桩，不调用真实模型。
错误沿用 MODEL_*、MATERIAL_REQUEST_CONFLICT；新增 SMART_UNSUPPORTED_FACT、SUBMISSION_INVALID_PLAN、SUBMISSION_SIZE_LIMIT、SUBMISSION_EMPTY、SUBMISSION_FILE_REQUIRES_ZIP、SUBMISSION_IN_PROGRESS、SUBMISSION_PLAN_NOT_FOUND、SUBMISSION_EXPORT_NOT_FOUND、CHECKLIST_ITEM_NOT_FOUND 等。服务端不会把电话/邮箱/身份证值发送给模型。

英文校验：英文常用正文不按逐词名称检查；数字、机构、奖项等级及成果/职责断言仍检查。未提供英文原名的专有名称保留原名，不猜译。三份自动参考附件各最多取9000字供写作，原文件本体不截断。

F 合并时：选中文档 kind=application_form → `<FormWorkspace record={record} onOpened={open} />`；新建 kind=application_form → `<FormWorkspace onOpened={open} />`。回调使用 open，不使用简历的 created；识别草稿由 F 在保存并生成之后关联清单，不能提前打勾。
