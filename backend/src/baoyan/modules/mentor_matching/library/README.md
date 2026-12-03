# 导师知识库（本地开发版）

2026-11-24新增分层学科词库，默认新导入使用`vocabulary.load_keywords()`：完整2022官方学科分类快照及跨门类研究主题基线，当前895个概念和375个别名（含2026-12-04问卷双目录整合）。旧14词JSON保留为兼容种子；现有私有库不自动改写或激活。覆盖范围、来源、复现命令和限制见[术语库说明](../../../../../../docs/discipline-vocabulary.md)。

新入口`/mentor-library`、`/mentor-library/matching`，详情`/mentor-library/mentors/{mentor_id}`。仅查询版本化数据库，不自动联网。原联网发现、两样本推荐和意向导师URL保留。

当前本地导航：“导师推荐”包含发现导师、匹配比较、意向导师和联系准备。“发现导师”进入 `/mentor-library` 姓名查询。“匹配比较”进入 `/mentor-discovery`，由模型联网检索，姓名、学校、院系唯一核对到库内身份的候选优先展示。原库内匹配记录仍可通过 `/mentor-library/matching` 读取。

评价接口仅在记录明确标记 `display_permission=authenticated_display` 且正文非空时返回正文；其余记录继续仅返回允许的索引字段。页面只展示获准正文，翻页仍使用完整索引数量。该标记是技术过滤条件，不证明来源许可已独立审核；本次未激活新数据或部署。

## 当前实现

- 2026-11-28 本地调整：发现导师的“学院或学校”为可选筛选，`institution` 参数对学校和院系字段做连续片段包含匹配，英文忽略大小写，首尾空白忽略；不自动展开简称或纠正错字，百分号/下划线按普通字符处理。独立 `department` 参数仍为精确筛选。页面移除地域范围选项并始终检索全部机构，旧URL的scope不再限制页面查询。保留姓名和机构输入的搜索历史。

- 交付包SHA256、ID/分类/详情/评价关联审计、工作簿物理行身份核验、不可覆盖版本构建和原子激活。
- SQLAlchemy只读版本查询、姓名非唯一索引、经核对别名、RapidFuzz候选、机构范围、分页、详情、评价出处及管理员附件下载。
- 术语字典与导师原文字段关联，固定画像/数据/词典/规则版本，研究线索召回、同任务比较。
- 账号隔离任务、请求幂等、活动任务限制、取消/继续、重启中断处理、Huey派发和有限模型解释尝试。
- 模型只选择候选证据、画像事实及分析类别，事实文字由程序渲染。解释方法读取模块Skill；不输出自由生成的导师事实。
- 离线Recall/Precision/NDCG及区分供给的覆盖指标计算。没有完成人工相关性数据集或推荐质量验收。

当前排序基线是研究术语线索数量，不是完整能力评估。无法结构化核验的画像限制和地区偏好将候选归入待核实，不能声称满足全部条件。机构/城市登记由显式registry输入，未登记为unknown，不根据985/211标签推断。

最新范围决策：姓名查询与画像匹配默认检索全部4,339位，暂不按地域分类过滤。姓名页仍可主动选择已登记范围；保留原scope与city字段。全库候选不代表适用于国内保研；城市未知或画像地区条件无法核验时仍列待核实。新任务规则版本为literal-evidence-all-scope-v2，旧推荐快照不改写，重新生成才使用新范围。

## 导入与激活

安装运行`api`、导入工具`mentor-import`依赖；模型解释另需`model`。所有真实数据、报告、附件及registry留在私有目录，不进入Git。

```powershell
uv run --project backend --extra api --extra mentor-import --frozen python -m baoyan.modules.mentor_matching.library.importer --source <交付包目录> --check --workbooks --report var/mentor-library/audit.json
uv run --project backend --extra api --extra mentor-import --frozen python -m baoyan.modules.mentor_matching.library.importer --source <交付包目录> --destination <私有库目录> --version delivery-20261120-v1 --registry <机构映射.json> --report var/mentor-library/build.json
uv run --project backend --extra api --frozen python -m baoyan.modules.mentor_matching.library.importer --destination <私有库目录> --version delivery-20261120-v1 --activate --report var/mentor-library/activation.json
```

registry格式为`{"机构全称":{"scope":"domestic","city":"上海","evidence":{"url":"...","note":"核对依据"}}}`；city缺失不自动填。scope为domestic/foreign/unknown，非unknown必须有依据。`--aliases`可提供已核验姓名别名数组，含mentor_id、alias、review_status=verified及evidence。

默认调用模块`vocabulary.load_keywords()`，组合2022官方学科分类、项目整理研究术语和兼容种子，及问卷双目录，共895个概念。`research-keywords.json`仅保留旧14词作为兼容种子，不是默认词库的全部内容；自定义`--keywords`支持keyword_id、canonical_name、category、aliases。扩展词库仍是有限术语起点，不代表穷尽的学科词典。MOF与催化不作为同义词合并。

`MENTOR_LIBRARY_DIR`指定私有库目录，默认`XHS_APP_DATA_DIR/mentor-library`；推荐任务库位于`XHS_APP_DATA_DIR/mentor-recommendations.sqlite3`。web和worker需使用同一数据根。导入应使用生产服务账号并核验读取权限，不能仅证明管理员能打开文件。启动现有worker才能执行模型解释。

## 接口及版本

统一`/web-api/mentor-library`。status、facets、mentors、详情/reviews、sources、attachments，以及recommendations列表/创建/详情/compare/cancel/resume，真实契约由FastAPI导出并生成前端类型。

前端公共request自动补`/web-api`和浏览器边界头。数据未就绪503，未知版本409，未登录401，记录不存在404，私有任务越权404；无匹配200。历史早期开发记录缺少检索版本时显示unrecorded，不伪造版本。

current.json只指定当前版本；查询和任务固定版本。新版本构建失败不切换；旧版本和附件保留到全部历史引用解除。只读知识库文件不能运行中改写，更新用新目录；回滚重新激活旧版本。个人任务库用SQLite backup API备份。现有部署脚本只备份SQLite，知识库manifest/current.json和附件另需成套私有备份，部署前完成恢复演练，不能只备份数据库便声称完整可恢复。

模块已提供`backup`命令，成套保存版本库、current.json、manifest、附件和推荐任务库，逐文件记录哈希；任务数据库通过SQLite backup API生成独立快照并显式关闭连接。备份期间不得导入、切版或清理版本，目标必须为新目录；恢复先核对完整文件集合和哈希，失败快照不能用于恢复。

```powershell
uv run --project backend --extra api --frozen python -m baoyan.modules.mentor_matching.library.backup snapshot --library <私有库目录> --jobs <推荐任务库.sqlite3> --target <新备份目录>
uv run --project backend --extra api --frozen python -m baoyan.modules.mentor_matching.library.backup restore --snapshot <备份目录> --target <新恢复目录>
```

恢复产物为`<新恢复目录>/library`和`<新恢复目录>/recommendations.sqlite3`。先在独立环境验证，再在维护窗口配置知识库目录并将任务库放到应用配置的数据根，确认服务账号权限后重启web/worker；不要覆盖正在写入的任务库。本地已验证恢复后4,339位导师可查询，生产备份自动化、生产服务账号权限及恢复演练尚待验收。

## 验证及尚未完成

本轮交付包19个文件哈希、4,339条档案及关联通过，2,083个工作簿定位通过。真实数据构建、姓名详情及规则推荐在本机独立合成账号预览验证；不使用真实学生画像。

专项测试和前端检查见project-state；Windows不能替代Linux全量CI。尚未上线、未做真实模型解释/HTTPS验收，未完成学科人工标注与排序校准，未启用Embedding或中文FTS。本地主要导师导航已指向知识库，原工具以明确名称保留。

上线前必须完成：实际检索范围及未知地区提示核验、方法/经历与地区偏好的更细规则、全量Linux回归、真实模型新任务验收、生产私有备份/恢复及发布验证。地域分类补齐后置，不阻断全库检索。本地跨账号接口和375px窄屏检查已通过，生产环境仍需复验。联系准备尚不接受知识库导师来源，不能伪造discovery_id。


## 2026-11-23 审核修复

Web lifespan仅初始化任务库；worker持有原排他锁后恢复运行中断任务，保留queued并重新派发，取消中的任务收敛为cancelled。重复队列消息仍由queued→running原子认领去重，不自动重做运行中断的模型调用；恢复入口受累计两次调用预算限制。

规则版本`confirmed-interest-all-scope-v3`仅从确认画像的custom_topic和accepted_topics提取兴趣；对话原话（含否定）、助手问题、草稿及待确认摘要均不自动变成正向方向或解释依据。仅有对话的画像需先将方向填写到明确兴趣字段。兼容问卷真实不限值“全国均可／暂无硬性条件”及旧别名；具体和未知限制仍保守列为待核实。

初始化使用SQLite写事务串行建表，业务连接不切换journal_mode；新库保留SQLite默认日志模式，旧WAL库继续原模式。线程锁避免同实例重复初始化，SQLite事务处理跨进程冷启动；异常路径关闭连接。


前端评价索引及推荐历史均按20条分页加载，评价页固定详情的数据版本；取消/恢复响应按返回任务ID写缓存，切换历史任务不会把迟到响应写入另一个任务。`frontend/tests/mentor_library_browser.py`以合成API验证延迟取消/恢复、21条列表、账号重载、桌面和375px，已接入CI；不代表生产库或真实HTTPS验收。
