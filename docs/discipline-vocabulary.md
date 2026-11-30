# 学科术语库

版本：`discipline-vocabulary-20261124-v1`，独立分支`feat/discipline-vocabulary`。

## 范围

官方分类完整覆盖《研究生教育学科专业目录（2022年）》14个门类、117个一级学科、67个专业学位类别。来源为[中国政府网原文](https://www.gov.cn/zhengce/zhengceku/2022-09/14/content_5709785.htm)及其附件1；2026-11-24实际下载提取，PDF哈希和物理页码保存在discipline-taxonomy.json。这是2022版完整快照，不宣称包含后续增补。

运行词库509个唯一概念：181个按名称合并的学科分类、328个项目整理研究概念，另有361个别名。官方198个分类节点完整保留，不因同名合并而丢失学科代码。14个门类仅用于导航，不作为研究方向自动命中词。

328个研究概念覆盖全部14个门类，包含研究主题、对象、方法和材料；保留旧14个术语ID。英文对应词和扩展概念为项目整理，未经逐条外部核验或学科专家审定，不冒充官方术语标准，也不宣称穷尽全部研究主题。来源及审核状态见vocabulary-sources.json。短缩写仍可能跨学科歧义，词面命中需要结合导师原文判断。

MOF、COF、PFAS、PFOA、PFOS、UiO-66、吸附、膜分离、密度泛函理论、分子动力学等已覆盖。PFOA/PFOS属于PFAS、UiO-66属于MOF；上下位和关联关系不当同义词扩展。吸附不等于催化。

## 接入与使用

`vocabulary.load_keywords()`是统一加载入口；词典校验ID/名称唯一、别名冲突、空值和关系引用。默认导入使用扩展词库；自定义keywords仍可传入并接受相同校验。导入元数据保存词库release及完整内容哈希，推荐继续固定数据及词典版本。原research-keywords.json仅保留兼容种子，不能把单读该文件当全部运行词库。

已有SQLite版本不会自动重建；`directory-admitted-20261124-v2`未被修改或切换。新词典须在后续新版本构建时重建导师术语关联，再经过匹配质量验收及激活。此次没有改变推荐评分、确认画像提取规则或启用Embedding。

```powershell
$env:PYTHONPATH='backend/src'
python -m baoyan.modules.mentor_matching.library.vocabulary
python scripts/mentor_knowledge_base/audit_vocabulary_coverage.py --database <只读导师库> --output var/vocabulary-audit
python scripts/mentor_knowledge_base/build_discipline_taxonomy.py <官方附件1.pdf>
```

审计导出JSON、CSV和汇总，仅扫描directions/domain原文，不改库、不联网。词面覆盖不是Precision/Recall，不是研究契合质量，尤其不能把宽泛学科命中当具体方向符合。学校、城市、性别、年龄等结构化条件属于其他字段，不混入学科同义词。

## 2026-11-24 真实版本只读覆盖

对directory-admitted-20261124-v2的22,278位导师扫描：10,588位命中至少一个分类或研究概念，8,572位命中至少一个研究概念，2,438位在具体directions字段中命中词典。统计中domain宽泛标签也可能命中研究概念，不能把8,572当有详细研究资料的人数。数据库SHA256前后对应原版本2b9d6d7c04d870b40d8400b448ecc43df28cb13325660df403e331556aeedcbd。导出文件位于本工作树忽略目录var/vocabulary-audit。
