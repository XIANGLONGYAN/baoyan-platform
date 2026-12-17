"""Re-use reviewed bibliographic metadata without claiming to have read a paper."""
import hashlib
import re


def inherit(job, identity, papers, fetched_at):
    seen = set()
    for work in papers:
        title = work['title'].strip()
        key = re.sub(r'[^\w]', '', title).casefold()
        if not key or key in seen or title == '未提供题名' or len(title) < 3:
            continue
        seen.add(key)
        index = len(job['papers']) + 1
        sid = f'NET{index}'
        on_paper = work.get('author_name') or identity['name']
        author = f"OpenAlex 索引作者署名：{on_paper} ({identity['author_id']})"
        year = work.get('year')
        text = '\n'.join([title, author, str(year or ''), work['id']])
        job['sources'].append(dict(id=sid, url=work['id'], title=title, text=text,
            fetched_at=fetched_at, sha256=hashlib.sha256(text.encode()).hexdigest(), text_truncated=False))
        job['papers'].append(dict(id=f'P{index}', title=title, title_evidence=dict(source_id=sid, quote=title),
            author_evidence=dict(source_id=sid, quote=on_paper), published_year=year,
            date_evidence=dict(source_id=sid, quote=str(year)) if year else None,
            content_level='metadata', content_evidence=[], profile_fact_ids=[],
            unknowns=['署名来自 OpenAlex 索引元数据，并非论文原文或官网原文。'],
            fit_note='来自意向导师的合作网络，已核对共同署名。', article_url=work.get('url') or work['id'], download_url=''))
