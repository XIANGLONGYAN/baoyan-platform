# 当前项目状态与下一步

更新：2026-11-05（Asia/Shanghai）。当前事实以本页、Git和实际服务检查为准；产品决策见[product-context](product-context.md)，规则见[AGENTS](../AGENTS.md)。旧阶段细节保留于Git历史。

## 当前活跃Goal：11月4日晚→11月5日持续收集现成Skill

Goal保持active、未设token预算；目标见[skill-collection-goal](skill-collection-goal.md)。只收现成SKILL.md（含可映射国内保研的通用能力），原始同名/fork/来源/版本保留，后续再去重。本轮没有应用开发、第三方脚本执行或线上服务变更。分支research/skills-collection-20261104。

已执行初轮50组、扩展1的24组、扩展2的28组skills.sh查询，25个SkillsMP匿名API页、8组Gitee查询、20组GitHub公开代码查询及分页、7个保研相关父仓库的15个公开fork枚举。仍有大量新增来源需要处理，不能按数量标完成。草稿PR #13已attach且保持draft，资料未合并main。

当前采用单一执行队列remaining-all-sources-v3.json：7226次来源/版本任务发生记录归入7068个执行任务，保留所有发现来源和不同仓库/路径/版本资料，只避免重复HTTP请求，不做语义去重。已取得原文从未删除。旧多进程采集器已验证身份后终结（工具句柄返回143）并升级，原因及PID记录在operator-actions；不是因观察超时而重启。

关键修正：包装目录English或application等词不代表Skill用途，改按实际单元名和说明归类；语料库源码只作资料，不触发里面的工具/审批/系统指令。已取得但用途未定的原文仍保留。低星/低安装量不作为淘汰条件。规范允许SKILL.md用标准许可名直接声明许可，已保留该证据恢复一批无独立LICENSE的明确许可项；未知许可仍仅元数据。

6个实际截断的大目录已用bare、blob:none、无检出的公共Git元数据恢复完整清单，最大的目录超过180万项；已固定源版本并记录tree-recovery。不能只用API返回前一段或目录词命中就说查全。只读取Git对象，未运行第三方代码。源码原文和必要资源保存在collections源目录，Git元数据/下载缓存在忽略的var内。

恢复时先轮询实际活句柄：66139为单队列采集（var/research/2026-11-04/all-sources-v3-live.log）。62086第一轮分区已结束；56417补查最后满页边界和此前失败区间。70732（大目录Git恢复）、6127（离线用途标记刷新）、84649（fork补收）已终结。此前4020/14162/95011/63337/98084/47901/89815/80234/68507/40099等旧采集任务均已终结，不能再当活任务或另起重复全量任务。以progress.json和实际工具/进程重新核对为准。

可读索引INDEX.csv、JSONL、报告检查点和覆盖表在[夜间集合](../skills/collections/2026-11-04/README.md)。最新数量看REPORT-CHECKPOINT与逐条记录；远端PR会滞后本地工作区，已推送范围以STAGED-AUDIT核对，不能混用数量。最初字节审计为1975份Skill/4331资源，没有宣称它们全部适用或可执行。第二批本地提交已修正为4f488c216：32997条来源记录、18758份Skill原文及72782份引用资源，STAGED字节审计0问题；之前push因自动生成的STAGED-INDEX.jsonl达108.48MB被GitHub拒绝；改为41.04MB精简索引，逐条完整记录及原文保留，仅改未推送的本地提交，54939重推已返回0，PR远端头实核为4f488c216（仍draft），第二批已上传。该审计不等于适用性或全网覆盖验收。

尚未完成：7068源任务队列及所有新增线索；6项代码检索1000结果上限的按size分区补查；SkillsMP剩余匿名额度内的后续页；市场独有与失效链接（腾讯页面是SPA，360示例403，部分volces/SkillAuth入口404/429）；补读恢复目录后遗漏单元、裸路径/子模块指向的真实Skill和资源；失败重试、索引/原文/许可/引用全量一致性、最终覆盖和缺口报告。第三轮扩展若发现新线索继续处理，不可用已完成两轮关键词查询代替原文收集完成。


11月5日新增：SkillsMP后续页处理至HTTP429，形成498个补充源任务（32491）；GitHub大小分区已有3191个新源任务以2workers采集（18741），1065个已有源的路径补充待续。腾讯公开API检索58824和包/许可核对10271在运行，市场源按独立source_type记录。已保存Pathway Score & Guide Pro 2.0.1包及28份资源，发布者成员SHA256全部相符；保研套磁、SYSU导师发现等许可不明项只作元数据。定向入口见BAOYAN-DIRECT。4个Git LFS图片/动画指针保留且标明payload缺口，公开媒体下载curl56，不能当实际附件已取得。格式审计未发现Skill正文指针；缺frontmatter仅标格式，不删除来源。

## 最新方向：Skill库与竞品功能覆盖（2026-11-04）

用户计划早、中、晚主动对齐，其余时间设置Goal持续开发。第一阶段先补齐已调研竞品和可迁移开源项目的功能，再迭代组织与体验；优先复用成熟代码，缺项自行实现。DeepSeek按必要功能测试使用，用户明确未设每日费用上限，余额不足再对齐充值。

本轮分支feat/skills-and-feature-baseline，从main 4f5e973建立；运行网站保持b743d00，不涉及新应用发布。新增skills/README.md、catalog.json和5个有许可证的外部Skill原文快照；项目现有6个Skill仅索引不复制。登记17个仓库入口，含1个当前404；许可证、来源版本、星数只是检查日快照，不代表效果背书。

新增docs/feature-coverage.md：覆盖用户13个入口和新增参考的首批39项功能，区分已上线、部分实现、仅收集及待补证。重写docs/roadmap.md为两条工作线与可验收批次；没有固定新的模块数量。建议下一批为基于确认画像的文字模拟面试，随后材料工作台、公告与申请进度；导师发现沿用同事分工。此顺序是执行建议，可在对齐时调整。

11个Skill的格式校验、catalog路径/摘要/许可证文件与文档链接检查通过。本轮只做库与调研计划，没有安装执行外部项目，没有新增付费模型调用，收集Skill不等于网站新增功能。原版本和LICENSE保留；未确认许可证的项目只登记，不复制。此前基础资料阶段没有创建定时提醒或Goal；其后用户在当晚明确要求广泛收集，现已创建active Goal，以上方最新停点为准。

本轮基础资料通过[PR #12](https://github.com/XIANGLONGYAN/baoyan-platform/pull/12)入库；只有资料、库和计划变更，不触发应用发布。下一轮Goal可直接采用roadmap中的文字面试目标。长期背景与预算选择已同步product-context，新增规则同步AGENTS。

## 上下文恢复检查点

团队内测入口为 https://yanluai.cn，注册关闭、邮件停用；真实用户用本人已设置的密码登录，不重置其密码或复制其会话。main是唯一发布入口，功能分支经PR检查后合并。PR #3仍是未确认的路线讨论稿，不混入功能发布。

2026-11-04从远端同步发现同事已合并PR #4至#9，个人档案与导师工作台已上线。已在feat/xhs-online整合最新main（caa1fc3），保留其代码、工作流、私有Node运行时和配置。小红书功能PR #10已合并为57538da，Actions run41831501263全部成功；搜索修复PR #11已合并为b743d00，最终发布[run41834001183](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/41834001183)的verify、publish与个人档案真实回归全部成功。公网HTTPS和服务器current均核对b743d00；6个服务/timer均active，固定采集器摘要与新清单一致，MODEL_*配置与0600权限正确，真实本人账号保留。本机已同步main；此后纯文档提交不代表重新发布应用。

小红书关键词采集在2026-11-03已通过真实公网HTTPS闭环：合成账号登录→API→队列→worker→香港MCP→搜索/一篇正文→历史保存，状态succeeded。用户已明确授权本机扫码后的本项目小红书登录状态同步至其香港采集器；香港实际logged_in、搜索和正文读取通过。无需重复扫码，先实查登录状态。Cookie存在不等于登录有效。

2026-11-04用户提供DeepSeek API并授权配置。服务器已通过官方https://api.deepseek.com的models和chat/completions验证，均HTTP200，实际可用模型含deepseek-flash/deepseek-v4-pro。本轮选择deepseek-flash，MODEL_THINKING=disabled以先验证有界工具流程。密钥仅存私密配置，不记录于文档或Git。私密配置已原子安装，MODEL_PROVIDER=api，采集开关1，web/worker/MCP/mentor均active；原DEEPSEEK_*和其他配置逐项校验保留，临时密钥上传文件已删除。升级官方v2.7.0后，两条真实HTTPS闭环均succeeded、无警告：关键词采集+总结为1轮模型；自然语言调研为4轮模型，自主调用实际搜索和正文读取。各取得1篇正文，生成有效来源回答并保存到本人历史。已用合成账号在浏览器核对总结、引用、来源与启用入口，截图在var/frontend-qa/xhs-deepseek-success-20261104.png。这是小样本连通验收，不是跨学科质量评测。

已实现prepare-xhs和私有systemd服务、可选Codex适配与安装、MCP关闭阶段错误归一、DeepSeek思考模式设置及工具轮次推理上下文兼容。整合后本机完整后端313项、前端API/类型/构建和导师Node3项通过，PR及main流水线同样成功。

可选Codex本机真实调用通过，服务器原生CLI0.166.0已安装。服务器device-auth返回403，本机隔离device-auth轮询亦失败，未获得新服务器授权，未读取/复制桌面auth.json；现用DeepSeek推进，不再等待Codex授权，也不复用过期设备码。Codex仅允许关闭注册的可信团队内测，应用侧额外工具禁用，真实小红书执行仍受Python允许列表和预算控制。

## 本轮验收与后续工作

- 已整合main、提交并attach PR #10和#11；最新固定采集器为官方v2.7.0，源码d6352e5435b45ebb48fe240dc03a2bec0476bd56，双平台官方SHA256记录在upstream.json。旧v2.5.5两次已登录搜索60秒超时；新版本两条真实流程均通过，不再重复重启/扫码或让用户购买模型。
- 本机完整后端313项、前端API一致性/类型/构建、导师Node3项通过；升级固定版本后连接器/目录66项通过；GitHub PR执行同类检查。发布结果以最新run与health核对，不把根目录文档提交当作新的运行版本。
- 两条成功结果在var/deployment/xhs-web-qa-summarize-20261103.json和xhs-web-qa-research-20261103.json（沿用原验收文件名，实际执行日为11月4日）。截图var/frontend-qa/xhs-deepseek-success-20261104.png；最终服务/版本核对在var/deployment/xhs-online-final-check-20261104.json。
- 已退出合成浏览器账号，精确清理本轮1个合成账号、5个会话和5条任务及其设置链接；其余用户/任务事务内校验保留。私有state已去除密码与Cookie并标记removed_after_validation，不能重跑旧验收helper。清理后备份20261104T125803Z-39436184。
- 密钥临时上传文件和本机暂存副本已删除，只保留服务器私密配置及正常私有备份；不进Git。配置变更前备份20261104T124548Z-aa7ffb48。服务器已有MODEL_*，本机.env为空不等于线上未配置，不要再次要求用户提供API。
- 下一步按真实样本评估新闻传播、法学、社会学的相关性、年份与结论支持度；本轮只验证少量连通及来源有效性。图片OCR/视觉、评论研究、持续订阅和逐用户小红书绑定仍未实现。

## 两模块接入与发布（2026-11-03）

用户要求两个模块今晚均在网站可用，并授权沿用原DeepSeek配置。PR #4、#5已合并：原版18题与所有分支、材料提取、五项AI辅助、草稿/确认/历史/恢复，以及原版导师工作台、私有Node/LangGraph进程与Cookie身份网关均已入库。PR #6修复同版本运行复用和稳定请求指纹。线上f61ae2d发布与真实HTTPS合成验收已全部通过，Actions run41643338127：账号登录、问卷草稿/确认/幂等、DeepSeek真实学科推荐、导师真实报告、一位有据候选、同版本重开和两账号隔离成功，合成账号及记录已清理。此前d211b13的模型字段失败已由一次有预算上限的格式修正解决，未降低字段或引用校验。

PR #7同步模型修正、嵌入高度和六份汇报材料；PR #8补齐原版咨询与评价表单所需allow-forms。后者浏览器实际POST200，咨询回答841字、评价成功，图谱双端依据和比较可点击，390px无横向溢出、无脚本异常。最终应用版本b57cd96已合并并发布成功，Actions run41643996401完整通过，公开health与该提交一致；恢复时仍以Actions与health实际版本为准。

密钥仅在GitHub加密Secrets与服务器私有环境，实际旧DeepSeek密钥已检查不在任何Git跟踪文件。原注册与小红书开关保留。

已验证：后端297项、前端API一致性/类型/构建；导师网关3项含同版本复用、账号隔离和运行凭证不泄露；新增Node3项含字段修正上限和认证不重试。合成浏览器覆盖原问卷18题、v1/v2、草稿恢复、历史、PDF/DOCX、390px；导师实际页面成功呈现DeepSeek真实报告与一位有据候选，无脚本异常。五项问卷DeepSeek真实成功。原版分析首次结构失败补回形状示例；导师字段失败经受限修正后线上成功，两轮最终发布验收均通过。

规范画像与完整原答卷快照共存，schema1→2迁移；私有持久目录分别保存画像SQLite与导师FileStore/SQLite checkpoint。导师仅有南京大学两位真实样本，不代表全网覆盖或真实推荐质量已验收。Windows虚拟环境用于本机联调，完整后端检查在WSL/CI Linux执行，不混用依赖。

本机仓库D:\保研agent\baoyan-platform。验收辅助资料在忽略的var/profile-intake-qa，包含合成数据与截图；原独立项目位于C盘保研agent/baoyan-survey，不作为新的线上入口。调研报告、问题清单、交互汇报与协作教程在docs/reports，同步覆盖C盘汇报材料及原ZIP，不创建版本副本。

## 代码与运行边界

- 本机仓库 /Users/yanxianglong/Desktop/保研agent/baoyan-platform；同事Windows工作区单独维护，不能将其本机路径当作当前路径。
- frontend/为网页；backend/src/baoyan/accounts为公共账号；业务modules现有xiaohongshu、profile_intake、mentor_matching。不固定模块数，一个模块不必对应一个Agent。
- 小红书模块聚合connector、研究流程、Skill、API、存储与worker；FastAPI/Pydantic实际路由生成OpenAPI及前端类型。
- 小红书网页任务依验证后的用户身份隔离，后台共用运营者采集账号。私有MCP仅监听127.0.0.1:18060；公共Caddy代理web的127.0.0.1:18080，不暴露MCP或内部Bearer API。
- 现有来源获取正文及图片链接，不读取图片内容。模型回答只有通过本次已读来源引用校验才发布；出处存在不证明所有结论均被支持。

## 香港运维与私有数据

- 阿里云本人账号的中国香港ECS，地域cn-hongkong，实例i-j6ca134davjw5oyv3lt2；Workbench1.0.4与阿里云CLI profile均为yanluai-hk。无需另发密码或AccessKey。
- Workbench本机 /Users/yanxianglong/.local/bin/workbench，阿里云CLI /opt/homebrew/bin/aliyun。只使用香港实例；var/deployment/connection.json属于同事上海旧机，不混用、不停机或改归属。
- 代码 /srv/yanluai/releases/<SHA>，current切换；数据 /var/lib/yanluai/accounts、xhs-app、xhs-mcp；画像SQLite保存在xhs-app/profile-intake.sqlite3，mentor按实际配置持久保存，不随发布覆盖。
- 私有配置 /etc/yanluai/workbench.env 和 xhs-mcp.env，root0600。MCP Cookie和token在专用私有目录；密钥、账号资料、采集正文不入Git。
- yanluai-web、worker、xhs-mcp、mentor、Caddy与backup.timer分别运行；应用服务为无sudo的yanluai用户，系统Python3.10不替换，应用使用独立Python3.12。
- GitHub发布采用OIDC短期凭证及Workbench。只有本仓库main发布；云角色还信任历史内测分支，不能声称IAM已完全收窄。发布重启服务，并非零停机。
- /var/backups/yanluai提供同机SQLite一致性备份和workbench.env保留，每日timer；不等于异地备份或完整MCP/Codex认证备份。恢复机器可能需要重新登录。最近一次额外上线前备份20261103T065022Z-792e916e。

## 私有验收记录

- var/deployment/xhs-login-sync-2026-11-03.json、xhs-web-qa-collect-20261103.json记录真实采集验收；后者含来源正文，不提交或整段复制到公开报告。
- var/deployment/xhs-web-qa-20261103.py及其state仅用于本轮明确标注的合成账号；其中凭据不打印，验收后清理。
- var/deployment/codex-server-auth-20261103为已失败的隔离登录目录，无有效授权，不展示过期设备码；未改变桌面Codex登录。
- team-members.json、team-access-2026-10-29.md为真实账号私有元数据/说明；首次链接已过期或使用，正常登录用用户密码。
- var/repository-backups/2026-11-01-before-main-merge.bundle为已verify的Git备份，不包含忽略的运行数据。PR #2及Nov1 main发布检查/清理细节保存在Git历史。

域名已购买实名，香港网站已上线，不重复要求购买域名/服务器、注册公司或商标。品牌研路 AI，标语让你研路无碍；小鹿、成长地图和长期记忆仍是后续方向。
