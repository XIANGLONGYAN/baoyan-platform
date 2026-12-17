"""The same owner-scoped history is available before and after opening article records."""


def follow_history_sql(*, exclude_saved=True):
    query = """SELECT f.owner,e.source_key,f.target,f.label,e.title,e.url,e.excerpt,e.found
        FROM follows f JOIN follow_evidence e ON e.follow_id=f.id
        WHERE f.owner=? AND f.platform='wechat'
        AND f.target NOT LIKE 'discovery:%' AND f.target NOT LIKE 'topic-discovery:%'"""
    if exclude_saved:
        query += """ AND NOT EXISTS (SELECT 1 FROM personal_wechat_articles a
            WHERE a.owner=f.owner AND (a.source_key=e.source_key OR
            (a.target=f.target AND e.url LIKE 'https://mp.weixin.qq.com/s/%'
             AND substr(a.url,1,instr(a.url||'?','?')-1)=substr(e.url,1,instr(e.url||'?','?')-1))))"""
    return query
