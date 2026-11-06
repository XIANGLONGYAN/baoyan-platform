# 完整固定索引

共 57631 条来源记录。CSV和JSONL为同一份完整索引的两种格式；每种格式的所有分片合起来才是完整集合，行顺序、来源与重复项全部保留。

每片不超过约20MiB，避免GitHub单文件限制。完整元数据在record_file对应的records文件中。

| 文件 | 记录行数 | 字节数 |
| --- | ---: | ---: |
| [indexes/frozen/0001.jsonl](indexes/frozen/0001.jsonl) | 16513 | 20970348 |
| [indexes/frozen/0002.jsonl](indexes/frozen/0002.jsonl) | 16460 | 20970672 |
| [indexes/frozen/0003.jsonl](indexes/frozen/0003.jsonl) | 16472 | 20970457 |
| [indexes/frozen/0004.jsonl](indexes/frozen/0004.jsonl) | 8186 | 10406887 |
| [indexes/frozen/0001.csv](indexes/frozen/0001.csv) | 48704 | 20971204 |
| [indexes/frozen/0002.csv](indexes/frozen/0002.csv) | 8927 | 3841976 |

[清单和SHA256](INDEX-MANIFEST.json) · [按保研操作浏览](BROWSE.md) · [保研专用入口](BAOYAN-DIRECT.md)

本地单文件INDEX.csv、index.jsonl、STAGED-INDEX系列仅为可再生的便捷导出；Git归档使用本清单中的完整分片，二者不计作额外Skill。
