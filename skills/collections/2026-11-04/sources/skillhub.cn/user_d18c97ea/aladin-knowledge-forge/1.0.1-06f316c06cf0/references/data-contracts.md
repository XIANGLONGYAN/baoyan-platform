# 数据契约（data-contracts.md）

两级数据契约：`aladin.kb-ir/v1`（归一层）与 `aladin.kb-build/v1`（知识层）。

## IR（kb-ir/v1）—— `knowledge_ingest.py` 输出

```jsonc
{
  "version": "aladin.kb-ir/v1",
  "generated_at": "ISO8601",
  "stats": {
    "inputs": 0, "parsed": 0, "dedup": 0, "skipped_empty": 0,
    "sources": ["笔记.md", "notes.csv", "..."]
  },
  "records": [
    {
      "id": "N001",
      "title": "笔记标题",
      "raw_text": "正文全文……",
      "word_count": 123
    }
  ]
}
```

`records[].id` 由 `N{序号:03d}` 生成，去重键为 `(title, md5(body))`。

## Build（kb-build/v1）—— `knowledge_build.py` 输出

```jsonc
{
  "version": "aladin.kb-build/v1",
  "generated_at": "ISO8601",
  "source_ir": "aladin.kb-ir/v1",
  "notes": [
    {
      "id": "N001",
      "title": "笔记标题",
      "word_count": 123,
      "entities": {
        "chinese": [{"term": "项目管理", "count": 3}],
        "english": [{"term": "api", "count": 2}],
        "numbers": ["12%"],
        "urls": ["https://..."],
        "tags": ["第二大脑"],
        "mentions": ["aladin"]
      },
      "domain": "Resource",
      "key_sentences": ["核心句1", "核心句2"],
      "summary": {
        "layer1_full": "原文",
        "layer2_highlights": ["高亮句"],
        "layer3_core": "核心句",
        "layer4_oneliner": "一句话",
        "layer5_label": "标签词"
      },
      "atomic_notes": [{"id": "N001-A01", "text": "原子卡内容"}],
      "atom_count": 3,
      "terms": ["项目管理", "api", "#第二大脑"],
      "links_out_explicit": ["N002"],
      "links_out_implicit": ["N003"],
      "links_in": ["N004"],
      "quality_score": 84,
      "quality_gate": "READY"
    }
  ],
  "moc": {
    "by_domain": {"Resource": ["N001", "N004"], "Project": ["N002"]},
    "by_theme": {"项目管理": ["N001", "N002"]}
  },
  "review_cards": [
    {"note_id": "N001", "note_title": "笔记标题", "type": "fact",
     "front": "《笔记标题》的一条关键知识：", "back": "关键句"}
  ],
  "health": {
    "note_count": 5,
    "domain_coverage": ["Archive", "Area", "Project", "Resource"],
    "avg_outlinks": 1.2,
    "orphan_notes": ["N003"],
    "orphan_count": 1,
    "redundancy_pairs": [{"a": "N001", "b": "N002", "common": 6}],
    "connectivity_score": 62.4
  }
}
```
