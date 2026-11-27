# 结构化 PPT

第二轮「我的资料」PPT 基础版，未发布。新建、生成、编辑、预览、保存和导出复用 `/materials` 页面；旧的文字版 presentation 不自动转换。

- 数据：`PptContent.slides` 每页包含稳定 id、layout（cover / bullets / section）、title、bullets 和 notes。每个材料修订独立存 `ppt_contents`，包括模板；材料正文仍保存派生全文。`application_id` 是可选关联申请，保存在独立 PPT 修订表并由摘要返回。
- 兼容：`MaterialStore.init()` 幂等建表；读取旧库不会改写旧材料。文档删除会清理所有结构化修订；文字编辑正文发生变化时，该新修订转为文字材料，历史结构化修订保留。
- 模板：`ppt-classic` 经典学术、`ppt-modern` 现代简约，均为 960×540 pt。`scene()` 是两个导出的布局来源，PDF 使用 ReportLab，PNG 从同一 PDF 用 pypdfium2 渲染；PPTX 使用相同换行和坐标创建可编辑文本框，讲稿写入备注。客户端未安装字体时，Office 的字体替换可能改变显示；已验证文件结构、文字与备注，未进行真实 Office 视觉验收。
- 生成：调用现有 `baoyan.model_api`，只用 `profile_facts` 作为学生事实来源；申请是写作场景，不是事实。复用简历 Facts 的数字、名称、获奖等级、方法意向和成果主张检查，正文与讲稿同时检查；不通过则不保存。AI 修改只能修改当前页，指令不作为补造事实的依据，结果须在前端采用后保存。
- 隐私：上下文排除敏感字段，并清除手机号、电话、邮箱、身份证号及档案中明确记录的敏感具体值；手动输入的讲稿和修改指令也经过相同清理。
- 幂等及限流：`ppt_requests` 按 owner + request_id 保存 AI 结果；相同请求重放，失败请求不再次调用模型。每天每账号100个新 AI 请求、每账号1个 / 全局20个有效 pending（3分钟窗口）。渲染每账号每分钟120次，进程最多4个并行。生成成功与修订写入在同一数据库事务内。
- 排版：不插图；超出当前页容量会返回 `PPT_LAYOUT_OVERFLOW`，保留编辑器草稿；不截断或静默隐藏文本。

接口与接入约定见 `docs/ppt-round2.md`；完整请求模型为 `model.py`，前端类型由真实 OpenAPI 生成。

验证：`backend/tests/test_ppt.py` 使用真实 SQLite / Cookie 会话和模型桩；`frontend/tests/ppt_browser.py` 在 1440 / 390px 使用真实 PDF/PNG/PPTX 渲染与本地 API/模型桩；`session_switch_browser.py` 增加 PPT 保存的真实会话切换检查，保留原有检查。截图和导出样例位于忽略的 `var/ppt-proof/`，CI 上传该目录。不调用真实模型，线上与内容质量验收仍由负责人完成。
