"""Official metadata must expose full authors without trusting a collapsed HTML label."""
import asyncio
import pytest
import httpx2
from baoyan.modules.mentor_matching.outreach import arxiv

XML=b'''<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/2404.06395v3</id><title>Full author metadata fixture</title><author><name>First Author</name></author><author><name>Zhiyuan Liu</name></author><published>2024-04-09T00:00:00Z</published><updated>2024-06-03T00:00:00Z</updated><summary>Only an abstract.</summary></entry></feed>'''


def test_complete_authors_identity_date_kind_and_public_metadata_endpoint(monkeypatch):
    real=httpx2.AsyncClient;requests=[]
    def handler(request):requests.append(request);return httpx2.Response(200,content=XML)
    monkeypatch.setattr(arxiv,'delay',lambda:0)
    monkeypatch.setattr(arxiv.httpx2,'AsyncClient',lambda **kwargs:real(**kwargs,transport=httpx2.MockTransport(handler)))
    source=asyncio.run(arxiv.read('https://arxiv.org/abs/2404.06395'))
    assert 'First Author, Zhiyuan Liu' in source['text']
    assert 'arXiv first submission' in source['text'] and '不等于期刊发表日期' in source['text']
    assert str(requests[0].url)=='https://export.arxiv.org/api/query?id_list=2404.06395'
    assert 'authorization' not in requests[0].headers and source['url'].startswith('https://export.arxiv.org/api/query')


def test_arxiv_metadata_rejects_spoofed_hosts_wrong_articles_and_entities():
    for url in ('https://arxiv.org.evil.example/abs/2404.06395','http://127.0.0.1/abs/2404.06395','https://secret@arxiv.org/abs/2404.06395','https://arxiv.org/abs/../../private'):
        assert arxiv.identifier(url) is None
    assert arxiv.identifier('https://arxiv.org/pdf/2404.06395v3.pdf')=='2404.06395v3'
    with pytest.raises(ValueError,match='ID_MISMATCH'):arxiv.parse(XML,'2404.00000')
    with pytest.raises(ValueError,match='ID_MISMATCH'):arxiv.parse(XML,'2404.06395v1')
    with pytest.raises(ValueError,match='INVALID'):arxiv.parse(b'<!DOCTYPE feed [<!ENTITY x "secret">]>'+XML,'2404.06395')
