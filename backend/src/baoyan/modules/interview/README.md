# 文字面试练习

网页入口`/interview`。复用现有Cookie账号、确认画像、材料版本和DeepSeek配置，提供综合、科研、专业基础与英文面试；一次2～10题，逐题回答后给原话反馈和动态下一问，达到题数或提前结束后生成复盘。每轮可以暂停、恢复、停止，历史保留；针对某题重练会将题目放入新练习条件，确认后另开会话，不改旧答案。未提交回答只保存在当前浏览器标签页，退出/换账号由现有认证层清理。

## 代码与复用

- `schemas.py`为实际接口与模型输出；OpenAPI生成`frontend/src/modules/interview/api.generated.ts`。
- `store.py`持久保存私有SQLite中的会话和命令。确认画像与所选材料在开始时固定快照；此后编辑原材料不会改变旧问答。个人资料、回答与后台命令只按当前认证账号读取。
- `service.py`每步一次有界JSON模型调用；共享`baoyan/model_api.py`来自已有材料模块的模型传输实现，并保留原配置、超时、无自动重试和错误语义。不能发信、搜索或操作网申。
- `baoyan/jobs.py`从现有小红书队列提取实际共享装配，注册小红书、导师、面试三个消费者；保留旧Huey序列化ID与原导入路径。沿用现有worker/systemd，不增加服务。串行执行，其他长任务可能让陪练等待。
- 研究经历追问参考已收集[ResumeSkills interview-prep-generator](https://github.com/Paramchoudhary/ResumeSkills/blob/74ae19e7c62b0516d1c298328e5544976c12da5d/skills/interview-prep-generator/SKILL.md)的任务/行动/结果组织方法（MIT，完整原文和许可已在`skills/upstream/resume-skills`保留）。本模块适配为研究问题、本人贡献、方法依据和局限；没有搬入求职示例、强制量化或估算学生成果，也不安装其运行环境。

## 实际接口

前缀`/web-api/interview`：`GET /capabilities`、`GET/POST /sessions`、`GET /sessions/{id}`、`POST /sessions/{id}/answers`、`/finish`、`/pause`、`/resume`、`/retry`、`/cancel`。开始接受request_id、profile_revision、track、max_questions、target和可选material_id；后续写操作接受request_id及expected_revision。回答另带question_number与text。不接受客户端owner、替代画像或模型凭据。

同一请求编号/内容返回原会话，不重复排队；编号换内容、过期修订号、错题号返回409。回答先入库，再入队，失败不丢原答。Web中断、入队边界异常和worker重启都保留记录；后台claim防止重复执行，重启标为需手动重试，不自动重发付费调用。每步最多3次明确尝试，重试可能再次计费；已收到且被保存的成功Token累加，未收到响应或未通过校验的调用可能也已计费，账单以供应商为准。停止等待当前请求结束，已保存问答保留；停止不会生成复盘。

每用户最多2个排队/执行命令，全站20个；每回答最多8000字、目标2000字、材料24000字，起始画像/材料上下文不超过65000字符；一次模型调用75秒、步骤90秒。中文/英文及专业知识反馈都只是练习建议。模型配置语法就绪不代表供应商实时可用。

## 输出边界与验证

所有问题标为AI练习题，不宣称院校真题。问题所引本人资料编号必须存在；每项评分必须逐字引用本轮原答，引用不符时不发布反馈；复盘只能引用已回答题号。该检查不能证明知识评分、语义推断或事实判断全部正确，不用于录取判断。研究方法意愿不等于掌握，目标入学年不等于本科入学年，沿用公共画像语义。本人仍需对照教材、原论文与自身事实核对反馈。

当前先实现文本流程；没有语音、录像、OCR、院校真题库或导师真人评分。语音与多模态保留在功能台账后续范围，不以文字版本替代其完成。

离线：`uv run --project backend --extra api --extra model --frozen pytest backend/tests/test_interview.py`覆盖完整多轮、原答保存、反馈引文拒绝/显式重试上限、暂停/结束/重启恢复、错版本/错题、材料快照与真实Cookie隔离，以及实际Huey命令执行。实际模型、浏览器及发布状态以`docs/project-state.md`为准。

部署回归`python scripts/check_interview.py`只创建合成会话并取消，不入队、不调用模型，验证实际HTTPS登录、私有历史与操作隔离。`--model --track research|english`另执行一轮2题的真实模型练习（通常3次调用），检查回答先保存、重复请求复用、材料固定版本、暂停恢复、逐字反馈和报告；脚本只清理本轮生成的两个合成账号及其记录。真实模型不默认放入每次发布回归，避免例行发布反复计费。

最后一题需要同时给该题反馈与整轮复盘，提前结束则只需整轮复盘。模型提示与输出契约已按四种操作分别定义，避免把“答完最后一题”误作“只写报告”。该约束不放宽反馈引文或题号校验；仍无自动付费重试。边界案例包含反馈为null而报告有效的输出：提前结束可接受，最后一题必须拒绝。

## 个人题库（本轮扩展，发布以PR为准）

`/interview?view=preparation` 是模块内入口。支持手动录题、方向/分类/标签、来源类型/链接/原句、学校/申请季年份、答案要点和归档恢复。来源链接仅记录，不访问或自动采集；标记官方来源是本人填报，不表示系统核验。每次保存保留完整版本，历史答案要点可载入后另存新版本。

`/web-api/interview/questions` 提供按账号分页检索、创建、编辑、版本读取；`POST /questions/from-session` 从本人历史导入一题。导入固定原题、原答、反馈、画像版本和材料引用，后续编辑不改原练习；普通生成题保留AI来源；选定题库首题保留其冻结的原始来源类别。所有写操作有独立request_id回执；编辑要求expected_revision，重复请求返回原保存版本。每账号最多2000题。

迁移只在原私有interview.sqlite3增加interview_questions、interview_question_versions、interview_bank_receipts三表，启动可重复执行。原会话、命令、ID、接口、幂等指纹、worker任务名和模型契约不变；本批题库管理与历史导入不调用模型。

## 选题、材料选版与关联重练

新增 `POST /web-api/interview/prepared-sessions`，继承原开始字段，另接收材料revision、题库题id/revision、原会话/原题号或复盘项索引及quick/structured模式。原 `POST /sessions` 的Start模型和幂等指纹保持原样；旧请求、旧回执和旧会话不迁移正文。两类开始共用现有回答/暂停/恢复/重试/结束接口。

- 选定题库版本或历史题时直接把该题作为首题，开始本身0模型；提交回答后正常调用现有陪练。答案要点不提供给模型。首题来源与版本固定，后续问题标为AI练习题；历史题导回题库时保留首题来源，普通生成题仍为AI题。归档题不能新开练习，但旧练习和旧请求重放保留。
- 材料版本调用已有MaterialStore按账号的历史读取，开始后冻结正文；不修改材料接口、正文或档案。经历答辩准备卡由本人填写研究问题、本人任务、方法、依据/成果状态、局限并明确核对，保存为个人题库的经历答辩题和版本化要点。参考材料仅记录本人选用的标题/版本说明，正式正文仍在材料模块，不自动提取或写回。
- 原题或复盘项重练保存原会话、题号/原题快照或具体改进项；新增interview_practice_links表保持稳定前后轮关联。`GET /sessions/{id}/practice-links`返回本人后续练习，可双向回看。新轮完成状态来自实际会话，没有把开始练习当成改进已完成；尚无跨轮能力分数或学习任务完成管理。
- `GET /sessions`增加可选offset/limit，缺省仍为最近50条，原列表响应结构不变。网页可读取更早历史。
- 完整环节模式为6—10题，按题号确定自我介绍/动机、贡献、专业方法、设计反例、反思边界、反问交流六个环节；每题记录stage，模型接收指定环节并校验topic。该机制约束环节和主题枚举，不能证明问题语义或学科判断完全正确。原quick模式仍为2—10题，最后一题反馈+整轮报告、提前结束只报告的契约不变。

本轮界面和模型证据见 `docs/reports/interview-expansion-2026-11-18.md`。语音、视频、ASR/TTS及回放未接入；视频准备中页面保持原状。本轮不改共享jobs/model/web装配、全局导航或其他模块数据结构。

## 三轮视频面试

入口为 `/interview/video`。选择方向后浏览器播放项目提供的宽景女教授视频，用系统语音朗读题目；摄像头画面在本机预览。中文使用浏览器内 Vosk 模型实时转写，英文沿用浏览器语音服务。中文模型在首次使用时加载约 42 MB。前两轮点击「回答完毕」向已登录用户的 `POST /web-api/interview/video/follow-up` 提交已完成的问答，由原有服务端模型配置生成下一问。第三轮结束后可在当前页面回看三轮问答。页面退出或结束时释放设备。未配置模型时，开始页可选择固定题练习。模型追问等待较久时可手动切换到固定题；失败后可用已提交的回答重试。视频来源记录见前端 media/LICENSE.txt。

本机预览：先构建 frontend。在仓库根目录执行 `backend/.venv/bin/python scripts/preview_video_interview.py --demo` 可以用临时账号演练流程；页面标注规则追问。接入真实服务可另开终端运行 `backend/.venv/bin/python scripts/preview_video_interview.py --prompt-key --port 18086`，在终端隐藏输入 DeepSeek Key；已有服务端环境变量时省略 --prompt-key。按终端显示的临时账号登录。预览仅监听回环地址。

在本机使用 --local-setup 启动可从预览页连接 DeepSeek；仅临时预览账号可操作，凭据随服务退出释放。
