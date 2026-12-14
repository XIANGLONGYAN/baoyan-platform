# 个人画像采集

问卷核对使用与确认保存相同的问卷合并规则。模型只收到项目序号，服务端将建议对应到履历 ID，并在 `record_previews` 返回待核对的项目名和原贡献。确认已有经历只更新本人贡献，保留项目主题、任务和附件。地区调整从新版和旧版排除列表中移除重合项。补充说明确认后以当前画像的 `supplement.notes` 为准，原问卷快照保留。

2026-12-14 新增 `POST /web-api/profile-intake/review`。用户同意后，问卷模式用 0 至 3 组问答获取三个问题及最终建议，画像模式用一句话获取建议。服务端按账号和版本读取画像，筛选字段，沿用辅助服务的隐私过滤、配额及重试。建议只读，单独提交到 `/original/confirm` 或 `/confirm` 的 `review_changes` 才会随版本保存。支持项目经历、研究方向、地区、指导期望、发展计划和补充说明。模型未配置时可手动编辑。

2026-11-03：在 `feat/profile-intake`／PR #4 完整接入原版画像问卷交互，入口 `/application-profile`。复用工作台Cookie账号和Python后端，不部署旧Node网站或Bearer档案链接。

## 原版交互

前端 `modules/profile-intake/original/` 保留原HTML/CSS/JS、学科目录、JSZip、PDF.js及许可证。React通过独立文档隔离样式和全局状态，消息桥核对frame来源、同源和会话channel，仅允许问卷保存、恢复及五项辅助操作。它不是运行不可信代码的安全沙箱。

2026-11-27 第二轮（本地实现，未发布）：保留18题全部分支、学科树与跨专业、未来目标及排序、考试记录、经历与成果、导师联系记录、方法与职业意向、导师偏好、地区与硬条件。问卷固定为一屏，题目区域滚动，翻页自动保存账号草稿；回访先显示保存日期与继续入口。最终页只保留待补充项、原始回答和保存，填写一部分也能存入个人画像；历史分析仍在快照中保留，不再从最终页生成或导出。

当前简历复用材料库原文件，新上传为单份PDF／DOCX／TXT、不超过5MB；提取结果勾选后才预填。问卷右上角下载填写进度JSON。扫描PDF没有OCR时不冒充已识别。处理清单与小字逐项对照见[第二轮交接](../../../../../docs/questionnaire-round2.md)。

完整原答卷、材料确认、分析和修改状态随账号保存，支持刷新、草稿、历史快照和恢复后再次确认。旧JSON包含raw_answers时恢复原字段；只有student_profile时转换为待核对提示，不能凭空重建未保存的操作。导入不带入旧凭证或授权。旧简化表单已替换，不维护两套问卷逻辑。

数据是用户确认的自报，不是独立核验；AI建议与学生事实分别保存。未知不会自动解释为能力不足，既往经历不代替未来意愿。历史确认版本不随编辑改变。导师匹配仍为独立后续模块，保存不自动发起推荐或邮件。

## 接口与状态

全部接口由 `baoyan.web` 提供Cookie身份、来源／Host／请求标记检查与禁止缓存。调用方不能指定owner。以下路径均在 `/web-api/profile-intake` 下：

| 接口 | 行为 |
|---|---|
| POST `/original/visit` | 记录本人打开过入门问卷；幂等，204 |
| GET `/original/state` | 本人完整状态、草稿与确认版本、最新档案、AI配置状态；答卷取自最近一份带问卷答案的确认版本或更新的草稿；`last_saved_at`、`questionnaire_complete` 供回访状态页使用 |
| POST `/original/draft` | `state,expected_revision`；独立账号草稿 |
| POST `/original/confirm` | `profile,state,expected_revision,request_id,confirmed=true,data_processing_consent=true,allow_incomplete=false`；问卷网页置true，缺项记入gaps；错误字段置空、无效列表项跳过，原始回答保留，沿用三方合并 |
| GET `/original/revisions/{revision}` | 本人规范画像、原payload与原答卷 |
| POST `/assist/{operation}` | `payload,consent=true,request_id`；parse-resume／suggest-fields／clarify-direction／analyze-profile／polish-resume |

初版规范接口 `/profile-intake`、`/draft`、`/validate`、`/confirm`、`/revisions/{revision}` 保留兼容。前端类型由实际Pydantic路由生成。

2026-11-24（个人画像页）：`GET /profile-intake` 增加 `questionnaire_started`（有访问记录、问卷或结构化草稿、或任一确认版本即为true），顶栏“我的资料”据此进入问卷或个人画像。`/confirm` 增加 `allow_incomplete`（默认false，严格校验不变）：个人画像页逐块保存时置true，格式校验照常，缺失必填部分写入 `gaps`（“某某未填写”）。为false时请求指纹与旧版一致，部署前后重试仍可去重。个人画像页保存不带 `original_profile/questionnaire_state`，导师匹配因此读取已编辑的 `student_profile`。

`profile-intake.v1` 结果含 `submission_id/profile_revision/profile_hash/student_profile/evidence/gaps`，新增 `original_profile/questionnaire_state` 保存快照。hash标识规范字段内容，不证明身份或事实真实性；章节级依据由后续推荐进一步定位叶子原文。数据封装自身model_requests=0，上游AI用量在原payload另存，不把这个0解释为全流程免费。

草稿和确认各自乐观锁，旧版本写入返回409；相同确认请求编号复用结果，改内容返回409。AI调用前持久预占，同编号重试复用结果或显示失败，不自动再次付费；人工新请求仍可能收费。`DAILY_AI_CALL_LIMIT` 默认200，失败也计预算，供应商账单是实际费用依据。

## 模型与存储

后端使用 `DEEPSEEK_API_KEY/DEEPSEEK_MODEL`；仅在明确DeepSeek HTTPS主机时兼容MODEL配置。`PROFILE_AI_ENABLED=0`可禁用。配置ready不代表网络与余额，需真实联调。原提示、目录、严格JSON结构和形状示例在 `original-prompts.json`，用户确认步骤保留。

2026-11-27：模型调用前移除结构化联系方式，并遮盖原文电话、邮箱与身份证号；资料原件保持不变。提取结果中的电话与邮箱强制留空。问卷内同一操作和内容复用请求编号，响应丢失后的重试复用服务端结果。

密钥仅进入GitHub加密Secret `YANLUAI_DEEPSEEK_API_KEY/YANLUAI_DEEPSEEK_MODEL` 和服务器私有 `/etc/yanluai/workbench.env`，不进入Git、前端、PR和日志。发布上传至root专用目录，部署脚本白名单写入0600配置并删除临时文件，保留账号设置及小红书开关。

`Settings.data_dir/profile-intake.sqlite3`复用既有XHS_APP_DATA_DIR持久根（云端 `/var/lib/yanluai/xhs-app`）。SQLite WAL与短事务，连接显式关闭；schema显式1→2迁移新增原答卷草稿与AI请求记录，2→3新增 `questionnaire_visits`，未知版本拒绝覆盖，账号schema不变。原payload含私有资料，不进入Git；现有递归SQLite备份包含新库。

普通接口保留65,536字节上限，仅original／assist路由允许650,000字节，用于最多三份提取文本及完整快照。二进制材料不上传这些API。

## 验证与部署

Linux／WSL执行 `uv run --project backend --extra api --extra model --frozen pytest -q`；前端执行api:generate、api:check、typecheck、build。Windows联调与WSL完整权限／进程验收分开，依赖不混用。

2026-11-03完整后端294项通过。前端类型、构建、原版18题实际操作、细分字段、确认v1、刷新恢复、账号草稿、修订v2、旧版本、PDF真实文字读取及worker／字体、DOCX生成读回、390px无横向溢出已验证。合成界面验收不代表真实学生效果。

五项DeepSeek能力已分别真实成功。本地成功调用合计5865 Token，另一次分析结构失败的账单未独立取得，不算零费用；补回原版JSON形状示例后分析通过，未放宽校验。

`backend/tests/profile_intake_preview.py`提供隔离临时预览；`scripts/check_profile_intake.py`部署后创建本次专用合成账号，通过真实HTTPS验证隔离、草稿确认、幂等及一次DeepSeek，再删除本次测试记录。实际线上版本与结果以部署记录为准。

## 协作事项

公共个人画像与画像有重叠字段，目前仅显式预填，后续约定编辑入口和同步提示，不能静默覆盖快照。持久根名仍偏小红书，未来抽取共享配置需连同迁移、备份处理。导师推荐另分支接入，不以两位样本声称跨校覆盖。

## 2026-11-27 第二轮资料事实（分支待审）

`ProfileRead.basic/resume_records` 保存基本情况与10类履历；`PUT /basic`、`PUT/DELETE /records/{UUID}` 使用 request_id + expected_revision，成功后追加不可变资料版本。旧 StudentProfile 四事实块由履历投影，其他偏好块保留。问卷先三方合并再仅转换变化块，稳定来源槽位避免重复，保留原始细分字段和项目内成果。

schema 3→4 幂等迁移会为已有账号追加一次 canonical 资料版本，历史不重写。基本联系人与 `original_profile.contact` 双向同步；出生日期/身份证等选填值放 basic，不进入事实或模型上下文。profile_facts 另保留每条 canonical 履历，支持多段教育。模型边界与导师 Gateway 同步脱敏。证明文件复用材料库，仅允许本人文件链接；删除已关联文件需先解除链接。

完整接口与跨执行方规则见负责人共享目录 `var/design-refs/r2/CONTRACT-B.md`（不随仓库发布）；本仓库测试及限制见 `docs/reports/r2-profile-data.md`。此记录表示实现范围，不代表真实模型验收或上线。

2026-11-28（入门问卷第三轮）：`original/confirm` 在 `allow_incomplete=true` 时按字段容错，半填成绩/排名清空对应数值对，无法解析的年份留空，其他有效内容正常保存；严格请求仍拒绝格式错误。三方合并的问卷基线采用相同容错规则，避免原始半填答案让基线失效。无数据库结构修改；原始问卷快照保留以便续填。测试只用桩，不调用真实模型。
