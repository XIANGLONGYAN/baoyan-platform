# 材料工作台

新增入口 `/materials`，浏览器API为`/web-api/materials/*`，统一使用现有Cookie认证和浏览器边界。实现文件、草稿和版本持久保存；当前开发状态以项目状态和验收记录为准，代码存在不代表已上线。

## 本版能力

- 材料列表可组合按名称、类型与本人核对状态筛选，筛选保留在当前网址，刷新可恢复，不改变材料或正在编辑的正文。起草默认仍采用最新确认档案，也可明确选择历史确认版；页面显示该版院校与专业，生成请求与结果固定所选版本。无效的指定版本会阻止生成，不静默改用最新版本。

- 当前简历：`POST /files` 可带表单字段 `current_resume=true`；`PUT /current-resume`（`{"file_id"}`，仅限本人文件）改标记，`GET /current-resume` 返回 `FileRead` 或 null。每人至多一份，存于 `current_resumes` 表，`FileRead.current_resume` 读取时计算、不写入文件记录；删除该文件即清除标记，旧文件保留。
- 原文件上传、下载、删除与文字提取：PDF、DOCX（含表格）、PPTX文本框、UTF-8 TXT/MD。每份最终5MB，暂不设账号文件数量上限；PDF最多80页，PPTX最多100页，Office展开总量40MB。扫描件不伪造识别结果，保留原文件并提示尚未OCR。提取文字最多45000字，有截断提示。
- 七类起草：学术简历、个人陈述、自我介绍、研究计划、套磁邮件、推荐人事实提纲、介绍/答辩提纲。读取指定的已确认画像版本，最多附加3份当前用户文件；附件明确为未确认信息，不自动更新画像。
- 模型返回正文、实际采用的资料编号和待补项。后端验证输出格式与编号存在性，不能据此保证每句话真实；生成内容保持待核对，用户可编辑与标记本人核对。
- 手动新建、乐观版本编辑、版本历史和载入旧版后保存新版本；每版保留画像版本、摘要、生成依据与可取得的模型用量。
- MD/TXT、DOCX、PDF与可编辑PPTX导出，导出指定的已保存版本。DOCX为基础单列排版，PDF嵌入随模块提供的OFL中文字体，不依赖客户端语言包；字形未覆盖时明确提示使用DOCX；PPTX为可编辑文字幻灯片，视觉模板优化后置。

## 数据与模型

私有目录为`XHS_APP_DATA_DIR/materials/`，SQLite保存当前稿、不可变历史、原文件元数据和生成回执；原始二进制以随机UUID保存在files/，不使用用户文件名构造路径。所有查询、下载、修改与删除按会话用户过滤，无公开静态文件地址。

原文件删除会清理文件和提取文字，已经生成的材料及其事实快照单独保留。删除材料会移除该稿全部版本，回执保留去重信息但不再恢复已删除内容。

模型复用已有`MODEL_API_BASE`、`MODEL_API_KEY`、`MODEL_NAME`，缺省可使用`DEEPSEEK_API_KEY`/`DEEPSEEK_MODEL`。配置状态仅检查形式，不证明余额或服务健康；服务端密钥不会进入浏览器。一次生成最多一次SDK请求，75秒超时，禁用SDK自动重试；owner+request_id持久去重，失败/中断的同一编号不会重新扣费调用。新请求是用户主动的再次生成。

前端未保存编辑按当前用户及材料ID暂存在本标签页sessionStorage，沿用账号模块退出/身份切换清理。服务器版本冲突时保留当前编辑，避免覆盖另一页面的更新。

## 复用与边界

复用项目已有账号、画像版本和API类型生成流程；原文和导出使用成熟pypdf、python-docx、python-pptx、ReportLab库。没有搬入异构整仓、没有自动执行外部Skill。套磁基于用户提供的导师与论文信息起草；跨校官网检索和已有导师报告自动衔接仍在后续批次，不声明当前已完成全自动导师发现。不存在自动发信、网申提交或虚构推荐人署名。

## 验证

`uv run --project backend --extra api --extra model --frozen pytest backend/tests/test_materials.py`验证真实Cookie权限、原文件字节、解析、版本冲突、历史、五类真实文件内容、固定画像与模型请求去重/失败处理；模型测试使用明确标记的合成适配，不花费真实额度。前端执行api:generate/api:check、typecheck和build；真实模型、浏览器和线上验收另记，不与离线结果混用。

字体来自固定版本google/fonts中的Noto Sans SC，静态400与700字重实例保留全部原字形并重命名为Yanlu Material Sans（Regular/Bold）。许可、来源提交与摘要见fonts/OFL.txt和fonts/source.json；`scripts/build_material_fonts.py`（fonttools 4.68.0）可由固定源文件逐字节重建两个字重，运行端不需要FontTools。

部署后scripts/check_materials.py默认使用可清理合成账号通过实际HTTPS验证5MiB原文件边界、版本、五种导出及用户隔离；--model额外对七类材料和英文介绍作8次真实模型请求并核对重放复用。脚本读配置后降权为应用用户，避免创建root所有的SQLite旁文件。

## 画像语义修正 v1.1

首次真实模型审校发现：`background.entry_year`（问卷中的申请入学年份）曾被模型误作本科入学年，推免资格曾被当成学历状态，可接受研究方法曾被当成已有能力。现在每条输入保留精确字段路径并附中文来源与语义角色，区分既有自述、偏好、目标年份、推免资格、任务要求和未确认附件。年份仅用于目标研究生入学意向；方法偏好不能扩写为已掌握。生成版本写入materials.v1.1，旧稿仅提示重点复核，不自动改写本人内容或历史。此修正降低已观察的误解，不把出处编号校验当作完整事实语义验证。

图片和扫描件可转到[reading模块](../reading/README.md)，识别稿作为新的TXT原文件保存，原件不改写；具体上线范围以project-state为准。

原“简历逐条修改”页面已并入结构化简历编辑器的AI 审阅（见下文）；`/resume-review`网页跳转到`/materials`，其后端接口与历史记录保留（[revision](revision/README.md)）。

## 材料扩展（2026-11-18，等待PR审核）

沿用 `/materials`，新增功能均在材料页内，未更换账号、问卷、档案、原件或已有材料历史。当前分支验证和截图见[本轮报告](../../../../../docs/reports/materials-expansion-2026-11-18/README.md)，不据本节声明已上线。

- **筛选与档案选版**：名称、材料类型、本人核对状态可组合筛选，网址保留条件，刷新恢复；不改变正在编辑的正文。起草默认最新确认档案，也可明确选历史版，显示其院校/专业，生成结果继续保存 revision/hash。无效显式版本不会静默回退。
- **客观文本检查**：本地统计非空白Unicode字符、英文词和按空行分段数，提示超过80字符的句段及可能的占位内容。检查当前编辑稿，不调用模型、不改正文，不代表事实/写作质量验证；学校的字数规则仍需本人核对。
- **同源可编辑副本**：指定已保存源版本、标题、目标和用途，另存独立材料v1。保留原文、档案/引用/原件来源，新增可选`copy_context`。用途含定向、长短和翻译，但这些只是整理标签，复制操作不会自动改写或翻译；需继续编辑，初始核对状态为false。副本不继承针对旧导师的批准或模型调用计数，不回写档案。
- **附件清单与ZIP包**：明确选择材料ID+revision+导出格式，或原文件ID+SHA-256；可排序、移除及核对，再保存。材料包包含所选导出/原件、`manifest.json`、`records/*.json`材料来源/正文快照和说明。原文件按字节核对，包内名称有序并去路径，清单写入每项SHA及快照SHA。包固定内容，后来编辑/删除源材料或原文件不改已存ZIP。可查看待核对提示、下载或删除包；组包不改变申请清单/发送状态，也不保证正文与证明语义全部相符。
- **真实PDF分页预览**：从指定保存版本复用当前PDF导出，使用既有PDFium与锁渲染JPEG页图，可选历史版并翻页。只在展开时读取；与“正文预览（当前编辑）”分开，未保存文字不进入PDF预览。字体缺字显示现有错误和导出建议，不静默替换。至多80页，不是新增精细模板或Word/PPT渲染。

### 新接口与数据兼容

仍由已有`create_router`装配，无`web.py`、共享jobs/http/模型层变更。

| 接口（前缀`/web-api/materials`） | 契约 |
| --- | --- |
| POST `/documents/{id}/copies` | `request_id,source_revision,title,target?,purpose?`；返回已有`DocumentRead`，新增可选`copy_context` |
| GET/POST `/packages` | 读取本人包；创建含`request_id,title,target?,items,confirmed=true`，items最多30项 |
| GET `/packages/{id}` | 读取包的固定清单、警告、ZIP大小和SHA |
| GET `/packages/{id}/download` | 返回本人保存的原ZIP字节，禁止缓存 |
| DELETE `/packages/{id}` | 移除ZIP及清单正文，源材料不删；保留去重回执，旧请求不会重建 |
| GET `/documents/{id}/preview?revision=N&page=1` | 指定保存版本的JPEG data URL、页码和总页数，owner校验，禁止缓存 |

`material_packages`是`materials.sqlite3`增量新表，原表及版本JSON不重写。ZIP作为BLOB与元数据/请求回执同事务保存；并发同请求返回同一结果，改内容复用请求号返回409。失败不留下半包。每包未压缩总内容及ZIP均限20MiB，每人最多20份/100MiB ZIP；删除释放逻辑配额，SQLite磁盘文件大小不保证立即缩小，沿用现有私有备份策略。材料副本复用`material_commits`及旧的删除结果不重建保护。附件清单暂存在本标签页按owner隔离的sessionStorage；每次改动重新确认，退出/切换身份沿用账号层清理。

申请模块仍按`material_id + material_revision`读取材料，此批没有把包塞进申请状态模型；目标是本人填写的描述，不代表已核实申请ID。面试/导师模块仅更新由`DocumentRead`新增可选元数据自动生成的类型，旧请求和业务行为不改。完整材料包导入恢复、自动长短/翻译改写、精细模板、事实回写、合并PDF申请册仍未实现。

## 结构化简历（2026-11-24，等待PR审核）

`resume/`子目录。学术简历可另存结构化内容`ResumeContent`（基本信息+分节条目，长度与数量有上限，条目id稳定），`body`同步保存由内容派生的Markdown，套件、生成依据、旧导出和AI功能继续按文字使用。结构化内容按“材料ID+版本号”存于新表`resume_contents`，不写入文档JSON；启动时幂等建表，旧库和不含本功能的代码照常读取（结构化版本对其只是文字稿）。文字编辑改动正文后，新版本回到文字稿；只改标题/核对状态时保留结构。

- 模板：经典学术、现代简约，ReportLab自排版复刻已批准设计稿（CSS行框、像素取整字宽、避头尾标点）；超过一页顺延到下一页，不缩小。DOCX用python-docx近似两种版式，md/txt/pptx用派生正文。
- 接口（前缀`/web-api/materials`）：`GET /templates`、`GET /templates/{id}/preview`（示例样张PNG）、`POST /resume/render`（未保存内容即时渲染，按用户限速）、`POST /resume`（内容或空白骨架）、`PUT /resume/{id}`（结构化保存，乐观版本）、`POST /resume/from-profile`（最新确认的个人资料，字段确定性映射，模型只把经历改写为要点，未被原回答支持的数字或方法能力改用原回答）、`POST /resume/extract`（模型把本人原文件文字整理为结构，仅返回供确认，不保存，出现原文没有的数字即拒绝）。`request_id`持久去重，同一请求不重复调用模型。
- 本科起止时间不由`entry_year`推出（它是拟申请研究生入学年份），缺失项进入`missing_information`。

## 简历编辑器与AI 修改 / AI 审阅（2026-11-24，等待PR审核）

网页`/materials`：模板库（两种版式的示例样张）→新建简历（从个人资料生成、基于当前简历读取后确认、空白；已有当前简历时不再要求上传，可替换）→编辑器（左侧分节内容与AI，右侧未保存内容的即时页图，超过一页显示翻页与“超出一页”；显式保存、Ctrl/Cmd+S、离开提示、409冲突读取最新）。从申请进度进入（`?view=new&application=&item=`）时按清单项预选材料类型，新建后关联到该清单项。

- 接口`resume/assist.py`：`POST /resume/revise`（用户要求，可限定一节）与`POST /resume/review`（可选申请项目作目标，仅作背景，不作事实来源）。模型返回整份修改稿；服务端按稳定id拆成修改项（基本信息、分节顺序、分节、条目、条目顺序），逐项检查新增文字：数字、书名号/引号名称、院校机构、奖项级别、拉丁字母词、成果与职责断言、方法意向升格，凡在当前简历、最新个人资料和用户要求中找不到的，该项退回原文并列入`dropped`。不保存任何内容；用户逐项或整体采用/撤销，采用的内容随保存写入新版本。前端`resume/changes.ts`与服务端`compose`规则一致，两侧均有测试。
- `request_id`持久去重（`resume_assists`表，启动时幂等建表）；每人同时1个、全站20个进行中，每人每日100次；模型错误沿用`MODEL_*`代码。检查只覆盖上述明确特征，同一份资料中已有的数字被挪到别处、同义改写的语义偏差仍需本人核对。
- 测试：`backend/tests/test_resume_assist.py`（离线桩模型）、`frontend/tests/resume-changes.test.ts`、`frontend/tests/materials_editor_browser.py`（构建产物+模拟接口，1440/390）。未做真实模型验收。

## 2026-11-27 统一证明文件库（分支待审）

files 新增 category、width/height（旧行启动幂等补分类），5类为获奖证书、成绩与排名、语言成绩、简历、其他。增加分类/重命名 PATCH 和360px JPEG缩略图；复用当前简历标记。图片先转正/缩到长边2000px、去EXIF、统一JPEG（含HEIC，pillow-heif），再按5MiB检查；输入保护边界40MiB。非图片仍5MiB。

证书识别复用 model_api 和资料库持久 assist 回执/每日额度，只产出待确认建议。GET文件recognitions可恢复，确认接口才创建指定稳定ID的履历并关联文件，姓名不匹配在本地比较，重命名通过单独PATCH。不会把个人画像的联系方式、出生日期、身份证作为文字上下文发给模型；规范化图片像素并未脱敏。上传不自动识别；`POST /files/{id}/recognize` 必须带 `image_consent: true`，否则返回422 `IMAGE_CONSENT_REQUIRED` 且不占用模型额度。用户先在页面内确认遮挡敏感信息，再发送图片；新识别回执写入UTC `consented_at`，旧回执该字段为null，成功重放不改变时间也不再调用模型。测试只用合成模型。已关联当前履历的文件返回FILE_IN_USE，需先解除关联，检查与删除用资料事务串行化。
2026-11-27 第二轮增加[结构化 PPT 基础服务](ppt/README.md)，包含两套 16:9 模板、按修订保存、从个人资料生成、逐页编辑和 AI 修改、PDF/PNG 预览与带讲稿备注的 PPTX 导出；[接入合约](../../../../../docs/ppt-round2.md)供材料页面后续整合。当前为本地实现与离线验证，未发布。

## 2026-11-27 第二轮申请材料（D，本地待审）

`/materials` 改为简历/PPT模板库和“准备制作／已制作”工作台；待办直接来自申请进度的 ChecklistItem，学校要求原文随申请版本保存。制作后关联固定材料版本并打勾，已制作支持按申请筛选、搜索和复制；旧材料包只保留下载，原文件统一从个人资料维护。

智能材料支持自由任务 custom 和五种快捷类型，中英文切换、正文/A4样式预览、逐处采用/撤销的 AI 修改及审阅、保存后导出 PDF/Word、历史菜单和查看依据。模型输入删除联系方式；新事实检查沿用简历规则，并为英文普通正文单独处理词汇、机构和成果表达，未提供英文原名的专有名称保留原名。规则检查仍无法证明全部语义正确，真实内容验收待负责人进行。

从履历的兼容投影生成简历，补充第二段教育、基本情况的本科时间及逐项获奖日期；旧文字简历可在原 ID 下追加结构化修订，联系方式从原文在本地恢复，不交给模型填写。

提交计划与程序合并/压缩/打包、获奖汇总表、历史下载和追加式数据库迁移见 [submission](submission/README.md)；接口见 [第二轮合约](../../../../../docs/materials-round2-contract.md)。所有开发验收使用合成账号和模型桩，未发布。

## 2026-11-27 申请表（F 分支待审）

新增 `application_form`，从 DOCX/AcroForm 原模板识别、核对、近似预览并按原格式输出；详见 [forms 组件说明](forms/README.md) 和 [F 交付记录](../../../../../docs/reports/r2-forms.md)。模板/照片/输出仍在统一文件库；申请表版本保留引用时删除文件返回 `FILE_IN_USE`。通用材料包使用原二进制，副本保留原格式但清除原申请/清单关联。没有新增页面路由，没有安装 LibreOffice，未做真实模型或线上验收。

## 材料制作第三轮（2026-11-28，本地实现）

网页入口改为模板条与三步制作，所有文档深链接共用对话/手动修改、预览和导出的外壳。新增无申请提交计划和普通文档化文件包，以及申请表长文本格子修改；旧申请关联、清单同步、原生表格导出和历史版本接口保留。流程、接口、保守决策及验收范围见 [第三轮报告](../../../../../docs/reports/materials-round3-2026-11-28.md)，本节不表示已上线。

## 2026-11-28 晚：首稿可不参考个人画像（N，本地待整合）

`POST /web-api/materials/smart` 增加 `use_profile: bool = true`。为 false 时不读取画像或文件事实，以空 evidence 调用 `private_completion`，只按类型与表达要求起草，未知事实用【待补充】；保留原有数字、院校机构、奖项、论文和职责检查，输入输出联系方式仍脱敏。缺失或空 evidence_ids 仅在 evidence 本身为空时允许。`blank: true` 直接创建空正文，不读取画像、不调用模型。对话修改和审阅继续采用已有画像事实。

默认 true 从文档提交指纹和 AI 回执指纹中省略，兼容变更前的持久请求；显式 false 纳入指纹，避免混用两种首稿。无新表或新迁移，旧数据库幂等初始化及旧回执重放由 `test_materials_without_profile.py` 覆盖。简历与 PPT 空白首稿继续复用原有 `/resume`、`/ppt`，不增加接口。

## 2026-12-01 防编造误判修正（G，本地待整合）

共用 `Facts` 按资格字段的实际值校验推免状态，拒绝未确认到已获得的升级；数字比对前识别行首结构编号和省略年份的月区间，保留 ISO 日期、正文数字、成绩与排名检查。智能材料/PPT 允许有据的研究兴趣和研究生申请年份表达，同时保留计划到完成、方法意向到已有能力的拦截；写作要求只授权相同数值与单位的字数、词数、段数或条目数量，不能充当成绩等学生事实。

智能材料和 PPT 首稿先清理本次 evidence 的正文编号，再检查；事实或联系信息检查被拒时，通过 `private_completion` 携带脱敏原因和问题句重写一次，两次均失败仍返回原来的 `SMART_UNSUPPORTED_FACT` / `PPT_UNSUPPORTED_FACT`（422）。两次用量合并记录，沿用原请求指纹和持久回执，成功或失败重放均不再调用模型。对话修改/审阅不增加重写。无新接口、路由、依赖或数据库迁移；回归与逐条样本结果见 [G 交付报告](../../../../../docs/reports/r3d-G.md)。


## 用户自建文件夹（R3c D，2026-11-29，本地待整合）

新增 `GET/POST /web-api/materials/files/folders` 和 `PATCH/DELETE /web-api/materials/files/folders/{id}`。名称去除首尾空白后 1～40 字，同账号不重名（ASCII 大小写不敏感）；创建必须带 request_id，持久回执保证重放不重复创建。任何文件夹都可删除（负责人 2026-11-30 确认，没有受保护的文件夹）：删除与文件转移在同一 SQLite 写事务完成，文件移到系统「其他」；删除「其他」本身时文件进入自动重建的「其他」，全部删光后上传同样重建「其他」，文件 ID、字节、当前简历指针和履历关联保持不变。

启动时幂等创建 `file_folders`、`file_folder_owners`、`file_folder_requests`，为已有文件账号建立五个示例文件夹并补入 JSON 元数据 folder_id。初始化标记独立保存，已删除示例不会被重新创建。新账号首次列表读取（或首次上传）惰性初始化。没有为「做好的材料」建表行。

文件上传与 PATCH 新增可选 folder_id，响应 FileRead 增加 folder_id；原 category 继续兼容。指定 folder_id 优先：系统文件夹沿用 system_key，自建文件夹使用 other；自动分类只找仍存在的示例，缺失时转入系统 other，重命名不会改变系统语义。申请表的 `category == 'other'` 证件照查找继续可用。所有列表和写入按 owner 校验，跨账号 folder_id 返回 `FOLDER_NOT_FOUND`。无新依赖；旧 packages 接口与数据不变。迁移与兼容测试见 `backend/tests/test_file_folders.py`，报告见 [D 交付报告](../../../../../docs/reports/r3c-D.md)。

## 文件模板

`templates/CONTRACT.md` 是文件模板唯一约定。应用组装时扫描包内 `templates/*/meta.json`；`BAOYAN_TEMPLATE_ROOT` 可指向测试 fixture 目录。不合法、缺文件、编号或标签错误的模板记录警告并跳过。Word、PPT 仅使用原创模板；LaTeX 提供带许可证的 zip 下载，不进入 AI 填充流程。

登录后可读取 `GET /web-api/materials/template-library`，取得类型、名称、语言、标签、照片、排序、页数与许可证；`/{id}/images/{name}` 只提供 `thumbnail.png`、`preview-1.png` 至 `preview-7.png`，`/{id}/download` 提供原生示例文件，中文下载名使用 RFC 5987。所有接口沿用账号鉴权。

`templates/engine.py` 提供 `word(content, entry, photo)`、`ppt(content, entry)` 和 `render_pdf(content, template, data_root, photo)`。Word 使用 `resume_context` 与 `autoescape=True`，照片沿用申请表的候选规则，在当前 owner 的文件库读取，宽 25mm。PPT 复制对应示例页及形状关系，以命名框填充七种版式，保留首段格式与讲稿；用已有测宽算法逐级缩字，正文至少 14pt、标题至少 20pt，超出则报 `PPT_LAYOUT_OVERFLOW`。

文件模板沿用现有创建、生成、编辑、撤销与导出接口。预览先填原生文件，再用 LibreOffice 转 PDF，再用既有 PDF 图片渲染。旧代码模板继续走原路径。导出入口必须提供 `store` 和 `owner`，材料包和提交计划也沿用此入口。

`office.py` 进程级同时转换 1 份，排队上限 90 秒（`OFFICE_BUSY`），转换上限 60 秒；`BAOYAN_SOFFICE` 默认 `soffice`，不可执行时报 `OFFICE_UNAVAILABLE`。每次独立 LibreOffice 用户配置及 fontconfig；`BAOYAN_FONT_DIRS` 用冒号分隔额外字体目录，微软雅黑等别名回退思源字体。缓存位于材料数据目录 `office-cache/`，SHA-256 覆盖模板编号、模板字节、内容与照片，超过 200 MiB 按最旧写入时间清理。缓存及转换临时文件不进入 Git。

模板库 `/materials/templates` 仅展示文件模板；编辑器保留当前旧模板。文件模板预览防抖 1.2 秒，加载时保留上一张图，显示「近似效果，以下载的文件为准」。测试模板由 `backend/tests/template_fixtures.py` 临时生成，不作为正式模板发布。

文件模板请求直接使用 Office 的 90 秒队列，不套用旧代码预览的 15 秒渲染槽位限制。fontconfig 的可写缓存优先使用显式配置的绝对路径 `XDG_CACHE_HOME/fontconfig/`，未配置时回落材料数据目录的 `office-cache/font-cache/`，在转换及应用实例之间复用；LibreOffice 用户配置仍逐次隔离。
