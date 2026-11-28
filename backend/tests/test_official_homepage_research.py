import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[2]/'scripts/mentor_knowledge_base'))
from find_official_homepages import accepted_page,decode_search_url,public_url


def test_personal_page_needs_domain_name_title_and_department():
    mentor={'name':'张三','department':'化工学院'}
    assert accepted_page(mentor,'https://faculty.example.edu.cn/zhang','张三 教师主页','张三 化工学院',{'example.edu.cn'})
    assert not accepted_page(mentor,'https://example.edu.cn.evil.test/a','张三','张三 化工学院',{'example.edu.cn'})
    assert not accepted_page(mentor,'https://example.edu.cn/list','师资目录','张三 化工学院',{'example.edu.cn'})
    assert not accepted_page(mentor,'https://example.edu.cn/a','张三','张三 材料学院',{'example.edu.cn'})


def test_public_profile_redirect_never_requests_private_destination(tmp_path, monkeypatch):
    import asyncio, httpx
    from collections import defaultdict
    import find_official_homepages as module
    mentor = {'id': 'M1', 'name': 'Alice', 'institution': 'Example University', 'department': 'Chemistry', 'official_profile': ''}
    monkeypatch.setattr(module, 'inputs', lambda _: ([mentor], defaultdict(set, {'Example University': {'example.edu'}}), {}))
    requests = []
    def handler(request):
        requests.append(str(request.url))
        if request.url.host == 'api.deepseek.com':
            return httpx.Response(200, json={'results': [{'url': 'https://faculty.example.edu/alice'}]})
        if request.url.host.endswith('example.edu'):
            return httpx.Response(302, headers={'Location': 'http://169.254.169.254/latest/meta-data/', 'content-type': 'text/html'})
        raise AssertionError('Redirect destination must never be fetched')
    original = httpx.AsyncClient
    monkeypatch.setattr(module.httpx, 'AsyncClient', lambda **kw: original(transport=httpx.MockTransport(handler), **kw))
    config = tmp_path / 'config'
    config.write_text('MODEL_API_BASE=https://api.deepseek.com\nMODEL_API_KEY=synthetic', encoding='utf-8')
    database = tmp_path / 'source'
    database.write_bytes(b'synthetic')
    asyncio.run(module.research(database, tmp_path / 'research', 1, env_file=config))
    assert requests and not any('169.254.169.254' in url for url in requests)
    assert not accepted_page(mentor,'ftp://example.edu.cn/a','张三','张三 化工学院',{'example.edu.cn'})
    assert not public_url('http://127.0.0.1/a')
    assert not public_url('https://user:pass@example.edu.cn/a')


def test_school_domain_root_does_not_limit_to_one_department():
    from find_official_homepages import institution_domain
    assert institution_domain('cs.ustc.edu.cn')=='ustc.edu.cn'
    assert institution_domain('faculty.csu.edu.cn')=='csu.edu.cn'
    assert institution_domain('www.eng.auburn.edu')=='auburn.edu'
    assert institution_domain('example.com')=='example.com'


def test_unregistered_school_domain_requires_independent_ownership_evidence():
    from find_official_homepages import domain_supported
    assert domain_supported('Auburn University','https://www.auburn.edu/','Auburn University','Welcome to Auburn University','auburn.edu')
    assert not domain_supported('Auburn University','https://aminer.cn/','Auburn University','Auburn University','aminer.cn')
    assert not domain_supported('Auburn University','https://other.edu/','Other University','Auburn University speaker','other.edu')
    assert not domain_supported('Auburn University','https://auburn.edu.evil.test/','Auburn University','Auburn University','auburn.edu')
    assert not domain_supported('','https://auburn.edu/','','','auburn.edu')


def test_layered_queries_shorten_multilingual_school_and_remove_restrictions():
    from find_official_homepages import search_queries
    queries=search_queries({'name':'Alexandre Rosado','institution':'KAUST - جامعة الملك','department':'Biology'}, {'kaust.edu.sa'})
    assert len(queries)==3 and 'site:kaust.edu.sa' in queries[0]
    assert all('جامعة' not in q and len(q)<=180 for q in queries)
    assert 'site:' not in queries[1] and 'Biology' not in queries[1]


def test_new_domain_discovery_is_persisted_and_personal_page_read(tmp_path,monkeypatch):
    import asyncio,json,httpx,sqlite3
    import find_official_homepages as module
    mentor={'id':'M1','name':'Alice Example','institution':'Example University','department':'Chemistry','official_profile':''}
    monkeypatch.setattr(module,'inputs',lambda _:([mentor],__import__('collections').defaultdict(set),{}))
    requests=[]
    def handler(request):
        requests.append(str(request.url))
        if request.url.host=='api.deepseek.com':
            return httpx.Response(200,json={'results':[{'url':'https://faculty.example.edu/alice'},{'url':'https://aminer.cn/alice'}]})
        if request.url.host=='example.edu':
            return httpx.Response(200,text='<title>Example University</title>Welcome to Example University',headers={'content-type':'text/html'})
        if request.url.host=='faculty.example.edu':
            return httpx.Response(200,text='<title>Alice Example</title>Alice Example Chemistry',headers={'content-type':'text/html'})
        raise AssertionError('Third party must not be fetched')
    original=httpx.AsyncClient
    monkeypatch.setattr(module.httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(handler),**kw))
    config=tmp_path/'config';config.write_text('MODEL_API_BASE=https://api.deepseek.com\nMODEL_API_KEY=synthetic',encoding='utf-8')
    database=tmp_path/'source';database.write_bytes(b'synthetic-source')
    asyncio.run(module.research(database,tmp_path/'research',1,env_file=config))
    with sqlite3.connect(tmp_path/'research/homepage-research.sqlite3') as db:
        assert db.execute('select status from jobs').fetchone()[0]=='verified'
        school,domain,evidence=db.execute('select * from trusted_school_domains').fetchone()
        assert (school,domain)==('Example University','example.edu')
        assert json.loads(evidence)['method']=='independent_institution_landing_page'
    assert 'https://example.edu/' in requests and 'https://faculty.example.edu/alice' in requests


def test_fill_only_new_version_preserves_sources(tmp_path):
    import sqlite3,json,hashlib
    from apply_homepage_research import build
    from baoyan.modules.mentor_matching.library.importer import DDL
    source=tmp_path/'source';source.mkdir();(source/'attachments').mkdir()
    mentor={'id':'M1','institution':'甲大学','name':'张三','department':'化工学院','official_profile':''}
    with sqlite3.connect(source/'mentors.sqlite3') as db:
        db.executescript(DDL)
        db.execute('insert into mentors values(?,?,?,?,?,?,?,?,?)',('M1','张三','张三','甲大学','化工学院','unknown',None,json.dumps(mentor),'{}'))
        directory={'school':'甲大学','teacher_name':'张三','department':'化工学院','official_url':'https://faculty.example.edu.cn/zhang'}
        db.execute('insert into records values(?,?,?,?)',('dir','directory','M1',json.dumps(directory)))
        db.execute('insert into metadata values(?,?)',('dataset_version','"old"'))
    (source/'manifest.json').write_text('{"ready":true}',encoding='utf-8')
    research=tmp_path/'research';research.mkdir()
    h=hashlib.sha256((source/'mentors.sqlite3').read_bytes()).hexdigest()
    (research/'report.json').write_text(json.dumps({'source_database_sha256':h}),encoding='utf-8')
    evidence={**mentor,'mentor_id':'M1','official_profile':'https://faculty.example.edu.cn/zhang',
              'page_title':'张三 教师主页','identity_evidence':'张三 化工学院','checked_on':'2026-11-24'}
    (research/'verified-homepages.jsonl').write_text(json.dumps(evidence)+'\n',encoding='utf-8')
    assert build(source,research,tmp_path/'out','new')==1
    assert hashlib.sha256((source/'mentors.sqlite3').read_bytes()).hexdigest()==h
    with sqlite3.connect(tmp_path/'out/versions/new/mentors.sqlite3') as db:
        m=json.loads(db.execute('select body from mentors').fetchone()[0])
        assert m['official_profile']==evidence['official_profile']
        assert db.execute('select count(*) from records').fetchone()[0]==1
    assert not (tmp_path/'out/current.json').exists()
    import pytest
    with sqlite3.connect(source/'mentors.sqlite3') as db:
        another={**mentor,'id':'M2','official_profile':evidence['official_profile']}
        db.execute('insert into mentors values(?,?,?,?,?,?,?,?,?)',('M2','张三','张三','甲大学','化工学院','unknown',None,json.dumps(another),'{}'))
    (research/'report.json').write_text(json.dumps({'source_database_sha256':hashlib.sha256((source/'mentors.sqlite3').read_bytes()).hexdigest()}),encoding='utf-8')
    with pytest.raises(ValueError,match='already belongs'):
        build(source,research,tmp_path/'out','conflict')
    assert not (tmp_path/'out/versions/conflict').exists()
    with sqlite3.connect(source/'mentors.sqlite3') as db:
        db.execute('delete from mentors where id=?',('M2',))
        another={**mentor,'id':'M2','name':'李四'}
        db.execute('insert into mentors values(?,?,?,?,?,?,?,?,?)',('M2','李四','李四','甲大学','化工学院','unknown',None,json.dumps(another),'{}'))
    (research/'report.json').write_text(json.dumps({'source_database_sha256':hashlib.sha256((source/'mentors.sqlite3').read_bytes()).hexdigest()}),encoding='utf-8')
    (research/'verified-homepages.jsonl').write_text(json.dumps(evidence)+'\n'+json.dumps({**evidence,'mentor_id':'M2','name':'李四'})+'\n',encoding='utf-8')
    with pytest.raises(ValueError,match='already belongs'):
        build(source,research,tmp_path/'out','same-batch-conflict')
