# 材料制作（第三轮，2026-11-28）

`/materials` 只展示模板条和三步制作。`/materials/templates` 展示简历/PPT大预览，选中后带回材料类型、模板和申请深链接上下文。页头、模板条和表单统一居中、最大宽度 960px；申请表的上传与库中选择在桌面并排。生成失败保留重试，简历、PPT 与文字材料另有「空白开始」，不创建额外申请。

`MaterialsPage` 按 document 参数加载所有材料。`MaterialWorkspace` 提供对话（默认）、手动修改、成品预览和导出；`MaterialFields` 复用简历分块编辑、PPT 内容模型、申请表字段和原有近似预览。旧文字简历仍可结构化。文字材料使用本地 Markdown A4 预览，简历和 PPT 使用原渲染接口，申请表继续导出原格式。

对话默认 revise；简历和文字材料另有「审阅」快捷按钮，审阅建议点击「应用」才修改。通过后端检查的 revise 直接应用、保存；每条回复保留修改前快照供撤销。PPT 对话修改当前页，申请表对话选择无基本资料映射的长文本格子，文件包对话重新生成计划。对话记录只在当前页面保存。

`useMaterialSave` 等待约 1.5 秒保存手动修改，串行排队并使用最新返回版本号；对话与撤销立即保存。站内离开等待队列完成；409 保留编辑、暂停保存并显示读取最新版本。页面关闭使用 keepalive 请求，账号隔离的 sessionStorage 草稿可在刷新时恢复；身份切换沿用 AuthProvider 清理。所有 await 后续请求固定 expectedUser。材料生成完成继续使用后端关联接口同步申请清单。

文件包是 kind `submission_package` 的普通文档，详情通过 submission_plan_id 读取不可变计划；文件夹沿用文档列表和 document 深链接。手动可更名、重排、移除文件和选择格式；下载调用原生打包，不把清单文字冒充文件包。

验收脚本：`materials_hub_browser.py`、`materials_editor_browser.py`、`ppt_browser.py`、`forms_browser.py`，以及受影响的 `session_switch_browser.py`、`profile_wording_browser.py`。模型全部用桩；1440/390 截图分别写入 var 下既有 proof 目录，CI 保留 always 上传。

2026-11-28 晚（N，本地待整合）：简历、PPT、六种文字类型显示「参考我的个人画像」；已有画像默认选中，无画像默认不选并显示「去完善」。画像缺失不禁用开始按钮。申请表和提交文件包沿用各自流程，不显示该勾选。勾选只影响首稿：不选的简历/PPT用原 `/resume`、`/ppt` 创建空骨架，忽略要求文本、不调用模型；文字首稿传 `use_profile: false`，模型只写结构与【待补充】，不取画像和文件事实。当前简历提取只在参考画像时提供；制作界面的 AI 修改、审阅继续读取已有画像。空白恢复使用独立请求编号，不复用失败生成回执。
