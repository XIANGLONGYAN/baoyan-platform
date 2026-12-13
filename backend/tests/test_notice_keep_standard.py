"""An extra provider template cannot replace an already verified normal article."""
import asyncio
from datetime import date
from urllib.parse import urlsplit

import pytest

from baoyan.modules.official_notices import official_only, reader, title_alerts


@pytest.mark.parametrize('detail', [
    'https://me.sjtu.edu.cn/YanJS/mainnotice/123.html',
    'https://cse.csu.edu.cn/info/88/123.htm',
    'https://mse.csu.edu.cn/info/88/123.htm',
])
def test_standard_article_on_same_paths_keeps_original_reader(detail, monkeypatch):
    title = '2027年硕士研究生招生专业报名材料通知'
    published = date(2026, 9, 5)
    html = (f'<title>{title}</title><h1>{title}</h1><div class="publish">发布时间：{published}</div>'
            f'<article>{"报名时间、材料、咨询方式及考核流程。" * 8}</article>').encode()
    fixture = detail, 'text/html', html
    monkeypatch.setattr(reader, 'download', lambda *args, **kwargs: fixture)
    original = reader.direct_read(detail, (urlsplit(detail).netloc,), attachments=False, downloaded=fixture)
    assert title_alerts._confirmed_detail(original, detail, title, published)
    result = asyncio.run(official_only.Direct().read(detail))
    assert result['text'] == original['text'] and result['_discovery'] == original['_discovery']
    assert title_alerts._confirmed_detail(result, detail, title, published)
    assert not title_alerts._confirmed_detail(result, detail, '另一个报名通知', published)
    assert not title_alerts._confirmed_detail(result, detail, title, date(2026, 9, 6))
