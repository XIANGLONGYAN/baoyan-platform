# 学科术语库

版本：`discipline-vocabulary-20261204-v2`；本轮分支`feat/vocabulary-outreach-focus`。

## 范围

官方分类完整覆盖《研究生教育学科专业目录（2022年）》14个门类、117个一级学科、67个专业学位类别。来源为[中国政府网原文](https://www.gov.cn/zhengce/zhengceku/2022-09/14/content_5709785.htm)及其附件1；2026-11-24实际下载提取，PDF哈希和物理页码保存在discipline-taxonomy.json。这是2022版完整快照，不宣称包含后续增补。

运行词库895个唯一概念：181个按名称合并的学科分类、714个项目整理研究概念，另有375个别名。官方198个分类节点完整保留，不因同名合并而丢失学科代码。14个门类仅用于导航，不作为研究方向自动命中词。

714个研究概念覆盖全部14个门类，包含研究主题、对象、方法和材料；保留旧14个术语ID。英文对应词和扩展概念为项目整理，未经逐条外部核验或学科专家审定，不冒充官方术语标准，也不宣称穷尽全部研究主题。来源及审核状态见vocabulary-sources.json。短缩写仍可能跨学科歧义，词面命中需要结合导师原文判断。

MOF、COF、PFAS、PFOA、PFOS、UiO-66、吸附、膜分离、密度泛函理论、分子动力学等已覆盖。PFOA/PFOS属于PFAS、UiO-66属于MOF；上下位和关联关系不当同义词扩展。吸附不等于催化。

## 2026-12-04 问卷双目录整合

来源：`frontend/src/modules/profile-intake/original/field-catalog.js`与`fields.txt`。主目录14门类、56领域、478方向条目（476个不同名称），同时保留补充目录不同表述。加载领域名称及全部方向后，534个概念关联问卷来源；较旧词库新增386个概念、14个别名，原有概念ID不变。

明确简称合并为别名，例如微观经济→微观经济学、认知心理→认知心理学、数据库→数据库系统、船舶水动力→船舶水动力学。数据库与数据管理、催化与反应工程、电化学与储能等组合主题独立保留；关联或上下位关系不当同义词。两份问卷的差异选项全部保留，本轮未修改问卷选项。

`questionnaire-directions.json`为可独立打包的后端快照，含来源哈希、领域学科代码归属和合并表；归属是项目整理，不表示每个细分方向都已逐条官方归类。修改问卷目录后运行`python scripts/mentor_knowledge_base/sync_questionnaire_vocabulary.py`，使用`--check`核对快照同步。

推荐规则为`confirmed-interest-topic-scope-v4`：对“化学工程与技术 / 分离工程”等已知问卷格式剔除导航领域，只按具体方向检索，防止新增宽泛领域词污染召回；其他自由描述保持原逻辑，既有推荐结果不回写。

## 接入与使用

`vocabulary.load_keywords()`是统一加载入口；词典校验ID/名称唯一、别名冲突、空值和关系引用。默认导入使用扩展词库；自定义keywords仍可传入并接受相同校验。导入元数据保存词库release及完整内容哈希，推荐继续固定数据及词典版本。原research-keywords.json仅保留兼容种子，不能把单读该文件当全部运行词库。

已有SQLite版本不会自动重建；`directory-admitted-20261124-v2`未被修改或切换。新词典须在后续新版本构建时重建导师术语关联，再经过匹配质量验收及激活。此次没有改变推荐评分或启用Embedding；确认画像的方向来源不变，仅剔除已知问卷格式中的导航前缀。

```powershell
$env:PYTHONPATH='backend/src'
python -m baoyan.modules.mentor_matching.library.vocabulary
python scripts/mentor_knowledge_base/audit_vocabulary_coverage.py --database <只读导师库> --output var/vocabulary-audit
python scripts/mentor_knowledge_base/build_discipline_taxonomy.py <官方附件1.pdf>
```

审计导出JSON、CSV和汇总，仅扫描directions/domain原文，不改库、不联网。词面覆盖不是Precision/Recall，不是研究契合质量，尤其不能把宽泛学科命中当具体方向符合。学校、城市、性别、年龄等结构化条件属于其他字段，不混入学科同义词。

## 2026-11-24 真实版本只读覆盖

对directory-admitted-20261124-v2的22,278位导师扫描：10,588位命中至少一个分类或研究概念，8,572位命中至少一个研究概念，2,438位在具体directions字段中命中词典。统计中domain宽泛标签也可能命中研究概念，不能把8,572当有详细研究资料的人数。数据库SHA256前后对应原版本2b9d6d7c04d870b40d8400b448ecc43df28cb13325660df403e331556aeedcbd。导出文件位于本工作树忽略目录var/vocabulary-audit。
