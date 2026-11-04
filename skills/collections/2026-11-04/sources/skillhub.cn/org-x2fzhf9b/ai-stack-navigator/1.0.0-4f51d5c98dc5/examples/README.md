# 示例

本目录的示例数据**一律虚构**，不含真实姓名、企业名、联系方式与客户资料。

| 文件 | 说明 |
|---|---|
| `sample-output-content-creator.md` | 一次完整推荐的产出样本：身份「内容创作者」，需求「写文案 + 做图 + 做视频 + 查资料 + 客户跟进」，阶段 beginner，预算 free |

## 复现这条示例

```bash
python3 ../scripts/recommend.py --persona "内容创作者" \
  --needs "写文案,做图,做视频,查资料,客户跟进" \
  --level beginner --budget free --name "内容创作者示例" \
  --out sample-output-content-creator.md
```

## 试一条你自己的

```bash
python3 ../scripts/recommend.py --persona "小微老板" \
  --needs "写文案,做图,客服答疑" --level beginner --budget free
```

需求标签支持自由文本，未命中内置库时会输出「未匹配」提示，按 `references/ai-landscape.md` 人工补一条即可。
