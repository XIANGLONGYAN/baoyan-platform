# Sources And Collection Rules

Use these sources for the daily Shenlun digest. Prefer direct official pages over third-party reposts.

## Web Sources

| Source | URL | Use For |
| --- | --- | --- |
| 人民网主站 | https://www.people.com.cn | 要闻、政策风向、权威表述 |
| 人民网江苏频道 | http://js.people.com.cn | 江苏本地治理案例、省考素材 |
| 人民网评论员观察 | https://opinion.people.com.cn/GB/8213/49160/457597/index.html | 理论评论、高分表达 |
| 中共江苏省委新闻网 | https://www.zgjssw.gov.cn/ | 江苏党建、治理、宣传思想素材 |
| 党员心语 | https://www.zgjssw.gov.cn/dangyuanxinyu/ | 党员干部表达、基层治理视角 |
| 大讲堂 | https://www.zgjssw.gov.cn/dajiangtang/ | 理论学习、政策阐释 |
| 求是网 | https://www.qstheory.cn | 理论文章、中央精神、政策论述 |
| 江苏宣传网 | https://www.jsxc.gov.cn | 江苏宣传思想、本地文明实践 |

Treat the general homepage, `党员心语`, and `大讲堂` as three separate sources. For the two named columns, collect only links listed inside that column. Do not classify homepage navigation, hot-news, city/county-news, or recommended-news links as column articles. If direct HTTP returns 403, use the persistent `agent-browser` browser session to read the page. If either named column has no article in the requested time window, include its latest 5 listed articles and label them as fallback items.

## WeChat Public Accounts

Search these through `$wechat-search-weread`:

- 江苏时代楷模发布厅
- 人民论坛网
- 学习时报

Rules:

- Prefer `mp.weixin.qq.com` direct links returned by `$wechat-search-weread`.
- If full WeChat extraction succeeds, include title, account, date, short summary, and link.
- If search needs login or cannot access the account, record `未能访问微信读书搜索` and do not invent updates.
- If a result looks unrelated to the official account name, exclude it.

## Categorization

Use `法治专题` for items containing or centrally about:

`法治`, `依法`, `法规`, `司法`, `检察`, `法院`, `普法`, `执法`, `营商环境`, `基层治理`, `社会治理`, `平安建设`, `法治政府`

Use `江苏省考本地素材` for 江苏来源, 江苏频道, 江苏省委新闻网, 江苏宣传网, and Jiangsu-specific cases.

Use `理论评论与高分表达` for 求是网、人民网评论员观察、大讲堂 and articles that contain argument-ready conceptual language.

Use `要闻与政策风向` for major official news, national policy signals, and central-level themes.
