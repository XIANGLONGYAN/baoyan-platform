"""Collections freeze owned evidence without changing legacy task or notice data."""
from concurrent.futures import ThreadPoolExecutor
import sqlite3
from uuid import uuid4

import pytest
from private_file_checks import assert_private_file

from test_web import HEADERS, signup, web
from test_official_notices import data, source, TEXT
from baoyan.modules.xiaohongshu.schemas import ResearchRequest, ResearchResult, SourceRecord
from baoyan.modules.xiaohongshu.library.store import LibraryStore
from baoyan.modules.xiaohongshu.library.schemas import Capture, Paragraph, SummaryResult

BASE = '/web-api/information-library'


def seed(web, *, note_id='synthetic_note', text='合成社会学面经：方法论与英语问答。', read=True,
         title='合成面经'):
    client, tasks, _, _, _, user = web
    task, _ = tasks.create(ResearchRequest(mode='collect', keywords=['合成面经']), user['id'])
    tasks.claim(task.id)
    tasks.finish(task.id, 'succeeded', ResearchResult(sources=[SourceRecord(note_id=note_id, title=title,
                 source_url='https://www.xiaohongshu.com/explore/'+note_id, fetched_at='2026-11-18T00:00:00Z',
                 detail_read=read, text=text if read else None, image_urls=['https://image.xhscdn.com/synthetic.jpg'])]))
    return dict(kind='xhs', task_id=task.id, note_id=note_id)


def test_capture_is_idempotent_and_keeps_original_task_and_first_snapshot(web):
    client, tasks, *_ = web
    payload = seed(web)
    original = tasks.get(payload['task_id']).model_dump_json()
    item = client.post(BASE+'/items', json=payload, headers=HEADERS).json()
    again = client.post(BASE+'/items', json=payload, headers=HEADERS).json()
    assert again == item and item['snapshot']['image_count'] == 1
    newer = seed(web, text='新的合成正文，不自动覆盖旧收藏。')
    assert client.post(BASE+'/items', json=newer, headers=HEADERS).json() == item
    assert tasks.get(payload['task_id']).model_dump_json() == original
    assert item['snapshot']['text'] == '合成社会学面经：方法论与英语问答。'
    assert client.get(BASE+'/items', headers=HEADERS).json()['total'] == 1


def test_edit_conflicts_filters_archive_restore_and_persistent_notes(web):
    client, *_ = web
    item = client.post(BASE+'/items', json=seed(web), headers=HEADERS).json()
    url = BASE+'/items/'+item['id']
    edit = dict(expected_revision=1, tags=['社会学', '  上海  ', '社会学'], note='我的私人核对笔记 ABC', active=True)
    updated = client.patch(url, json=edit, headers=HEADERS).json()
    assert updated['revision'] == 2 and updated['tags'] == ['社会学', '上海']
    assert client.patch(url, json=edit, headers=HEADERS).status_code == 409
    result = client.get(BASE+'/items?query=abc%20方法论&tag=社会学&kind=xhs', headers=HEADERS).json()
    assert result['total'] == 1 and 'snapshot' not in result['items'][0]
    assert client.get(BASE+'/items?query=%25', headers=HEADERS).json()['total'] == 0
    archived = client.patch(url, json={**edit, 'expected_revision':2, 'active':False}, headers=HEADERS).json()
    assert archived['revision'] == 3
    assert client.get(BASE+'/items', headers=HEADERS).json()['total'] == 0
    assert client.get(BASE+'/items?active=false', headers=HEADERS).json()['total'] == 1
    restored = client.post(BASE+'/items', json=seed(web), headers=HEADERS).json()
    assert restored['id'] == item['id'] and restored['note'] == edit['note'] and restored['revision'] == 4
    reopened = LibraryStore(client.app.state.information_library.path)
    reopened.init()
    assert reopened.get(web[-1]['id'], item['id']).note == edit['note']


@pytest.mark.parametrize("host", ["xhslink.cn", "www.xhslink.cn"])
def test_short_note_can_be_bookmarked_without_expanding_redirects(web, monkeypatch, host):
    from baoyan.modules.official_notices import reader
    from baoyan.modules.xiaohongshu.library.xhs_link_body import can_collect_link

    client, *_ = web
    monkeypatch.setattr(reader, "download", lambda *a, **kw: pytest.fail("unexpected short-link fetch"))
    url = f"https://{host}/a/Example?from=share"
    assert not can_collect_link(url)
    payload = {"url": url, "title": "推免面试回忆"}
    response = client.post(BASE + "/links", json=payload, headers=HEADERS)
    assert response.status_code == 200, response.text
    item = response.json()
    assert (item["kind"], item["url"], item["title"]) == ("xhs", url, payload["title"])
    assert client.post(BASE + "/links", json=payload, headers=HEADERS).json()["id"] == item["id"]
    assert client.get(BASE + "/saved-link", params={"url": url}, headers=HEADERS).json()["id"] == item["id"]
    for bad in (f"https://{host}.invalid/a/x", f"https://{host}@example.org/a/x", f"https://{host}/"):
        assert client.post(BASE + "/links", json={"url": bad}, headers=HEADERS).status_code == 422
    client.post("/web-api/auth/logout", headers=HEADERS)
    signup(client, web[4], "short-link-peer@example.org")
    assert client.get(BASE + "/saved-link", params={"url": url}, headers=HEADERS).json() is None
    assert client.get(BASE + "/items/" + item["id"], headers=HEADERS).status_code == 404


def test_public_link_title_limit_and_snapshot_reopen(web, monkeypatch):
    from baoyan.modules.xiaohongshu.library import organization

    client, *_ = web
    owner = web[-1]['id']
    monkeypatch.setattr(organization, 'read_public_link', lambda snapshot: snapshot)
    title = '研🔎' * 250
    url = 'https://mp.weixin.qq.com/s/synthetic-long-title?year=2026'
    response = client.post(BASE + '/links', json={
        'title': title + '尾', 'url': url + '#section',
    }, headers=HEADERS)
    assert response.status_code == 422
    assert client.get(BASE + '/items', headers=HEADERS).json()['total'] == 0

    response = client.post(BASE + '/links', json={
        'title': title, 'url': url + '#section', 'excerpt': '来源摘要',
    }, headers=HEADERS)
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved['title'] == saved['snapshot']['title'] == title
    assert saved['url'] == saved['snapshot']['url'] == url
    assert saved['snapshot']['preview'] == '来源摘要'
    assert saved['snapshot']['text'] == '' and not saved['snapshot']['text_truncated']
    reopened = LibraryStore(client.app.state.information_library.path)
    reopened.init()
    assert reopened.get(owner, saved['id']).model_dump(mode='json') == saved


@pytest.mark.parametrize('kind', ['native', 'link'])
@pytest.mark.parametrize('destination', ['omitted', 'unfiled', 'other-folder'])
def test_restore_respects_selected_folder_and_retains_owned_record(web, kind, destination):
    client, _, _, _, account_dir, owner = web
    owner_id = owner['id']
    folder_a = client.post(BASE + '/folders', headers=HEADERS, json={'name': '原文件夹'}).json()['id']
    folder_b = client.post(BASE + '/folders', headers=HEADERS, json={'name': '目标文件夹'}).json()['id']
    endpoint = BASE + ('/items' if kind == 'native' else '/links')
    payload = seed(web) if kind == 'native' else {
        'url': 'https://mp.weixin.qq.com/s/synthetic-folder-test',
        'title': '合成正文',
        'text': '首次收藏的测试正文。',
    }

    # Preserve compatibility for native clients using the legacy query parameter.
    initial_url = endpoint + '?folder=' + folder_a if kind == 'native' else endpoint
    initial_body = payload if kind == 'native' else {**payload, 'folder_id': folder_a}
    initial = client.post(initial_url, headers=HEADERS, json=initial_body)
    assert initial.status_code == (201 if kind == 'native' else 200), initial.text
    item = initial.json()
    archived = client.patch(BASE + '/items/' + item['id'], headers=HEADERS, json={
        'expected_revision': item['revision'], 'active': False, 'tags': ['核对'], 'note': '私人原笔记',
    })
    assert archived.status_code == 200 and not archived.json()['active']

    restore_body = dict(payload)
    if destination != 'omitted':
        restore_body['folder_id'] = None if destination == 'unfiled' else folder_b
    restored = client.post(endpoint, headers=HEADERS, json=restore_body)
    assert restored.status_code == initial.status_code, restored.text
    restored = restored.json()
    assert restored['active'] and restored['id'] == item['id']
    assert restored['note'] == '私人原笔记' and restored['tags'] == ['核对']
    assert restored['snapshot'] == item['snapshot']
    expected = {'omitted': folder_a, 'unfiled': 'unfiled', 'other-folder': folder_b}[destination]
    reopened = LibraryStore(client.app.state.information_library.path)
    reopened.init()
    for folder in (folder_a, folder_b, 'unfiled'):
        query = {'folder': folder}
        rows = client.get(BASE + '/items', headers=HEADERS, params=query)
        assert rows.status_code == 200
        ids = [entry['id'] for entry in rows.json()['items']]
        expected_ids = [item['id']] if folder == expected else []
        assert ids == expected_ids
        assert [str(entry.id) for entry in reopened.list(owner_id, folder=folder).items] == expected_ids
    persisted = reopened.get(owner_id, item['id'])
    assert persisted.note == restored['note'] and persisted.snapshot.model_dump(mode='json') == restored['snapshot']

    client.post('/web-api/auth/logout', headers=HEADERS)
    other = signup(client, account_dir, 'other-restore@example.com')
    assert client.get(BASE + '/items/' + item['id'], headers=HEADERS).status_code == 404
    assert reopened.get(other['id'], item['id']) is None
    if kind == 'native':
        assert client.post(endpoint, headers=HEADERS, json=restore_body).status_code == 404
        other_payload = seed((*web[:-1], other))
    else:
        other_payload = payload
    denied = client.post(endpoint, headers=HEADERS, json={**other_payload, 'folder_id': folder_a})
    assert denied.status_code == 409 and denied.json()['detail']['code'] == 'LIBRARY_FOLDER_NOT_FOUND'
    assert client.get(BASE + '/items', headers=HEADERS).json()['total'] == 0


def test_owned_sources_only_cookie_identity_and_foreign_metadata_never_readable(web):
    client, _, _, _, accounts, user = web
    payload = seed(web)
    item = client.post(BASE+'/items', json=payload, headers=HEADERS).json()
    client.post('/web-api/auth/logout', headers=HEADERS)
    assert client.get(BASE+'/items', headers=HEADERS).status_code == 401
    signup(client, accounts, 'library-other@example.com')
    assert client.get(BASE+'/items', headers=HEADERS).json()['total'] == 0
    assert client.get(BASE+'/sources', headers=HEADERS).json()['total'] == 0
    assert client.get(BASE+'/items/'+item['id'], headers=HEADERS).status_code == 404
    assert client.patch(BASE+'/items/'+item['id'], json={'expected_revision':1}, headers=HEADERS).status_code == 404
    assert client.post(BASE+'/items', json=payload, headers=HEADERS).status_code == 404
    assert client.post(BASE+'/items', json={**payload,'owner':user['id']}, headers=HEADERS).status_code == 422


def test_unread_source_cannot_be_frozen_or_claimed_as_evidence(web):
    client, *_ = web
    response = client.post(BASE+'/items', json=seed(web, read=False), headers=HEADERS)
    assert response.status_code == 409 and response.json()['detail']['code'] == 'LIBRARY_SOURCE_UNREAD'
    assert client.get(BASE+'/sources', headers=HEADERS).json()['total'] == 0


def test_snapshot_keeps_exact_whitespace_and_hash_of_stored_data(web):
    import hashlib
    from baoyan.modules.xiaohongshu.library.store import dump
    client, *_ = web
    text = '\n  合成原文，保留空格。  \n'
    payload = seed(web, text=text)
    original = web[1].get(payload['task_id']).result.sources[0].text
    item = client.post(BASE+'/items', json=payload, headers=HEADERS).json()
    snapshot = item['snapshot']
    # The legacy SourceRecord normalizes whitespace itself. Capture must preserve
    # that exposed source exactly, not assume an unnormalized input was stored.
    assert snapshot['text'] == original
    digest = snapshot.pop('sha256')
    assert digest == hashlib.sha256(dump(snapshot).encode()).hexdigest()
    official = web[0].app.state.notices
    record, _ = official.upsert(web[-1]['id'], source('\n  '+TEXT+'  \n'), data(), [], None)
    saved = client.post(BASE+'/items', json={'kind':'notice','notice_id':record['id'],'source_revision':1}, headers=HEADERS).json()
    assert saved['snapshot']['text'] == '\n  '+TEXT+'  \n'


def test_notice_capture_freezes_requested_version_without_changing_read_state(web):
    client, _, _, _, _, user = web
    notices = client.app.state.notices
    first, _ = notices.upsert(user['id'], source(), data(), [], None)
    notices.read_notice(user['id'], first['id'])
    notices.upsert(user['id'], source(TEXT.replace('25日','26日')), data(26), [], None)
    current = notices.notice(user['id'], first['id'])
    payload = dict(kind='notice', notice_id=first['id'], source_revision=1)
    item = client.post(BASE+'/items', json=payload, headers=HEADERS).json()
    assert item['snapshot']['source_revision'] == 1 and item['snapshot']['text'] == TEXT
    assert notices.notice(user['id'], first['id']) == current
    second = client.post(BASE+'/items', json={**payload, 'source_revision':2}, headers=HEADERS).json()
    assert second['id'] != item['id']


def test_text_search_covers_older_tasks_deduplicates_and_paginates(web):
    client, *_ = web
    older = seed(web, note_id='old', text='只有旧任务正文出现：hiddenneedle')
    for index in range(25): seed(web, note_id='n'+str(index))
    result = client.get(BASE+'/sources?query=hiddenneedle', headers=HEADERS).json()
    assert result['total'] == 1 and result['items'][0]['capture'] == {**older,'notice_id':None,'source_revision':None}
    client.post(BASE+'/items', json=older, headers=HEADERS)
    assert client.get(BASE+'/sources?query=hiddenneedle', headers=HEADERS).json()['items'][0]['saved_id']
    seed(web, note_id='old', text='只有旧任务正文出现：hiddenneedle')
    assert client.get(BASE+'/sources', headers=HEADERS).json()['total'] == 26
    assert len(client.get(BASE+'/sources?offset=20&limit=10', headers=HEADERS).json()['items']) == 6


def test_concurrent_capture_creates_one_item_and_keeps_private_file(web):
    client, *_ = web
    from baoyan.modules.xiaohongshu.library.service import capture_source
    snapshot = capture_source(web[-1]['id'], Capture(**seed(web)), web[1], client.app.state.notices)
    store = client.app.state.information_library
    with ThreadPoolExecutor(max_workers=4) as pool:
        saved = list(pool.map(lambda _: store.capture(web[-1]['id'], snapshot), range(8)))
    assert len({i.id for i in saved}) == 1
    assert_private_file(store.path)


def test_summary_freezes_selection_replay_and_export_survive_changes(web, monkeypatch):
    client, tasks, _, _, accounts, user = web
    from baoyan.modules.xiaohongshu.library import summary as service
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic-only')
    calls = []

    async def model(config, instructions, payload, schema, **kwargs):
        calls.append(payload)
        source = payload['sources'][0]
        return SummaryResult(paragraphs=[Paragraph(text='合成整理，仅核对提供的正文。', source_id=source['id'], quote='方法论与英语问答')]), {'total_tokens':31}, 'synthetic'

    monkeypatch.setattr(service, 'json_completion', model)
    item = client.post(BASE+'/items', json=seed(web), headers=HEADERS).json()
    payload = dict(request_id=str(uuid4()), title='合成整理', question='整理已选来源', items=[{'id':item['id'],'snapshot_sha256':item['snapshot_sha256']}])
    response = client.post(BASE+'/summaries', json=payload, headers=HEADERS)
    assert response.status_code == 201, response.text
    summary = response.json()
    assert summary['status'] == 'succeeded' and summary['total_tokens'] == 31 and summary['model_requests'] == 1
    assert len(calls) == 1 and 'note' not in calls[0]['sources'][0]
    client.patch(BASE+'/items/'+item['id'], json={'expected_revision':1,'active':False,'note':'后来修改的私人笔记'}, headers=HEADERS)
    assert client.post(BASE+'/summaries', json=payload, headers=HEADERS).json() == summary
    assert len(calls) == 1
    assert client.post(BASE+'/summaries', json={**payload,'question':'不同问题'}, headers=HEADERS).status_code == 409
    export_url=BASE+'/summaries/'+summary['id']+'/material'
    file = client.post(export_url, headers=HEADERS).json()
    assert client.post(export_url, headers=HEADERS).json()['id'] == file['id']
    content=client.get('/web-api/materials/files/'+file['id']+'/download',headers=HEADERS).text
    assert '方法论与英语问答' in content and '固定来源正文' in content
    assert client.post(BASE+'/summaries',json=payload,headers=HEADERS).json()['material_file_id'] == file['id']
    client.delete('/web-api/materials/files/'+file['id'],headers=HEADERS)
    assert client.post(export_url,headers=HEADERS).status_code == 409
    client.post('/web-api/auth/logout',headers=HEADERS)
    signup(client,accounts,'summary-other@example.com')
    assert client.get(BASE+'/summaries',headers=HEADERS).json() == []
    assert client.get(BASE+'/summaries/'+summary['id'],headers=HEADERS).status_code == 404
    assert client.post(export_url,headers=HEADERS).status_code == 404


def test_invalid_quote_failure_is_saved_and_replayed_without_new_call(web, monkeypatch):
    client,*_=web
    from baoyan.modules.xiaohongshu.library import summary as service
    monkeypatch.setenv('MODEL_API_KEY','synthetic-only')
    calls=[]
    async def model(config,instructions,payload,schema,**kwargs):
        calls.append(1)
        return SummaryResult(paragraphs=[Paragraph(text='不发布',source_id=payload['sources'][0]['id'],quote='原文里不存在的原话')]),{'total_tokens':9},'synthetic'
    monkeypatch.setattr(service,'json_completion',model)
    item=client.post(BASE+'/items',json=seed(web),headers=HEADERS).json()
    payload=dict(request_id=str(uuid4()),title='失败合成',question='整理',items=[{'id':item['id'],'snapshot_sha256':item['snapshot_sha256']}])
    first=client.post(BASE+'/summaries',json=payload,headers=HEADERS).json()
    assert first['status']=='failed' and first['error']=='LIBRARY_INVALID_CITATION' and first['result'] is None
    assert first['total_tokens']==9
    assert client.post(BASE+'/summaries',json=payload,headers=HEADERS).json()==first and len(calls)==1


def test_summary_invalid_selection_and_restart_never_reissue_model(web):
    client,*_=web
    from baoyan.modules.xiaohongshu.library.schemas import Summarize
    item=client.post(BASE+'/items',json=seed(web),headers=HEADERS).json()
    payload=dict(request_id=str(uuid4()),title='中断合成',question='整理',items=[{'id':item['id'],'snapshot_sha256':'0'*64}])
    assert client.post(BASE+'/summaries',json=payload,headers=HEADERS).status_code==409
    payload['items'][0]['snapshot_sha256']=item['snapshot_sha256']
    store=client.app.state.information_library
    summary,created=store.begin_summary(web[-1]['id'],Summarize(**payload))
    assert created and summary.status=='running'
    repeated,replay=store.begin_summary(web[-1]['id'],Summarize(**payload))
    assert not replay and repeated.id==summary.id
    reopened=LibraryStore(store.path);reopened.init()
    assert reopened.summary(web[-1]['id'],summary.id).status=='interrupted'
    assert client.post(BASE+'/summaries',json=payload,headers=HEADERS).json()['status']=='interrupted'


def test_folders_links_supplement_and_folder_note_reopen(web, monkeypatch):
    client, _, _, _, accounts, _ = web
    from baoyan.modules.xiaohongshu.library import organization, summary
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic-only')
    monkeypatch.setattr(organization, 'read_public_link', lambda source: source)
    folder = client.post(BASE+'/folders', headers=HEADERS, json={'name':'厦大夏令营'}).json()['id']
    def post(path, data):
        return client.post(BASE+path, json=data, headers=HEADERS)
    urls = ['https://mp.weixin.qq.com/s/sample', 'https://www.zhihu.com/question/123', 'https://www.xiaohongshu.com/explore/123']
    entries = [post('/links', {'url':url, 'excerpt':'检索摘录，不能作为正文', 'text':'学校报名要求' if index==0 else '我的面试经验' if index==1 else ''}).json()
               for index,url in enumerate(urls)]
    assert entries[-1]['snapshot']['text']=='' and entries[-1]['excerpt']=='检索摘录，不能作为正文'
    ids = [row['id'] for row in entries]
    assert client.get(BASE+'/items?folder=unfiled', headers=HEADERS).json()['total']==3
    assert post('/move', {'ids':ids+[str(uuid4())], 'folder_id':folder}).status_code==409
    assert client.get(BASE+'/items?folder='+folder, headers=HEADERS).json()['total']==0
    assert post('/move', {'ids':ids, 'folder_id':folder}).status_code==204
    assert post('/links', {'url':urls[0]+'#source'}).json()['id']==ids[0]
    selected=[{'id':r['id'], 'snapshot_sha256':r['snapshot_sha256']} for r in entries]
    payload={'request_id':str(uuid4()), 'items':selected,'title':'厦大夏令营','question':'比较官方要求与经验'}
    assert post('/summaries', payload).json()['detail']['code']=='LIBRARY_BODY_MISSING'
    completed = client.patch(BASE+'/items/'+ids[-1]+'/body',headers=HEADERS,json={'expected_revision':1,'text':'申请经验'}).json()
    assert completed['snapshot']['preview'] == '检索摘录，不能作为正文'
    search = client.get(BASE + '/items', headers=HEADERS, params={'query': '检索摘录 申请经验'})
    assert [row['id'] for row in search.json()['items']] == [ids[-1]]
    assert post('/summaries',payload).json()['detail']['code']=='LIBRARY_SELECTION_CHANGED'
    selected[-1]['snapshot_sha256']=completed['snapshot_sha256']
    async def model(config,instructions,data,schema,**kwargs):
        return SummaryResult(paragraphs=[Paragraph(text=row['text'],source_id=row['id'],quote=row['text'])
                                          for row in data['sources']]), {'total_tokens':30}, 'mock'
    monkeypatch.setattr(summary,'json_completion',model)
    result=post('/summaries',payload).json()
    assert result['status']=='succeeded' and result['source_ids']==ids
    note='/folders/'+folder+'/notes'
    assert post(note+'/'+result['id'],{}).status_code==204
    assert post(note+'/'+result['id'],{}).status_code==204
    assert [r['id'] for r in client.get(BASE+note,headers=HEADERS).json()]==[result['id']]
    client.post('/web-api/auth/logout',headers=HEADERS)
    signup(client,accounts,'folder-other@example.com')
    assert client.get(BASE+'/folders',headers=HEADERS).json()==[]
    assert client.get(BASE+note,headers=HEADERS).status_code==404
    assert client.get(BASE+'/items?folder='+folder,headers=HEADERS).json()['total']==0
    assert post('/links', {'url':urls[0],'folder_id':folder,'text':'example'}).status_code==409


def test_message_bookmark_rechecks_permissions_without_storing_message_text(web,monkeypatch):
    import json
    from baoyan.modules.message_sources.inbox import database
    client,*_=web
    owner=web[-1]['id']
    monkeypatch.setenv('BAOYAN_QQ_GROUPS',json.dumps({owner:['sandbox-qq']}))
    with database(client.app.state.message_path) as db:
        retired_id=db.execute("INSERT INTO alerts(owner,source,event,content) VALUES(?,?,?,?)",
                              (owner,'qq:sandbox-qq','old-fixture','retired group alert')).lastrowid
        identifier=db.execute("INSERT INTO alerts(owner,source,event,content) VALUES(?,?,?,?)",
                              (owner,'wechat','fixture','synthetic WeChat text')).lastrowid
    assert client.post(BASE+f'/message-bookmarks/{retired_id}',headers=HEADERS).status_code==404
    item=client.post(BASE+f'/message-bookmarks/{identifier}',headers=HEADERS).json()
    assert item['kind']=='message' and 'synthetic WeChat text' not in json.dumps(item,ensure_ascii=False)
    assert client.patch(BASE+'/items/'+item['id']+'/body',headers=HEADERS,json={'expected_revision':1,'text':'禁止覆盖'}).status_code==409
    payload={'request_id':str(uuid4()),'title':'消息','question':'整理','items':[{'id':item['id'],'snapshot_sha256':item['snapshot_sha256']}]}
    assert client.post(BASE+'/summaries',headers=HEADERS,json=payload).json()['detail']['code']=='LIBRARY_PRIVATE_REFERENCE'
    with database(client.app.state.message_path) as db:
        db.execute('UPDATE alerts SET source=? WHERE id=?', ('qq:sandbox-qq', identifier))
    assert client.post(BASE+'/summaries',headers=HEADERS,json=payload).status_code==404
    assert client.get('/web-api/information-messages/alerts/'+str(identifier),headers=HEADERS).status_code==404


@pytest.mark.parametrize('archived', [False, True])
def test_native_body_completion_refreshes_saved_title_and_keeps_personal_fields(web, monkeypatch, archived):
    from baoyan.modules.information_search import xhs_queue

    client, _, _, _, accounts, owner = web
    monkeypatch.setattr(xhs_queue, "WAIT_SECONDS", .02)
    note_id = 'a' * 24
    url = 'https://www.xiaohongshu.com/explore/' + note_id
    old_title, old_excerpt = '旧链接标题甲', '旧检索摘录乙'
    new_title, new_text = '目标院校面试安排', '六月一日线上答辩'
    note, tag = '私人备注丙', '自设标签丁'
    response = client.post(BASE + '/links', headers=HEADERS, json={
        'url': url, 'title': old_title, 'excerpt': old_excerpt,
    })
    assert response.status_code == 200 and not response.json()['snapshot']['text']
    item = response.json()
    item_path = BASE + '/items/' + item['id']
    assert client.patch(item_path, headers=HEADERS, json={
        'expected_revision': item['revision'], 'note': note, 'tags': [tag], 'active': not archived,
    }).status_code == 200

    def search(query, active=True):
        response = client.get(BASE + '/items', headers=HEADERS, params={'query': query, 'active': active})
        assert response.status_code == 200
        return [row['id'] for row in response.json()['items']]

    assert search(old_title, not archived) == search(old_excerpt, not archived) == [item['id']]
    source = seed(web, note_id=note_id, text=new_text, title=new_title)
    completed = client.post(BASE + '/items', headers=HEADERS, json=source)
    assert completed.status_code == 201, completed.text
    saved = completed.json()
    assert saved['id'] == item['id'] and saved['active']
    assert saved['title'] == new_title and saved['snapshot']['text'] == new_text
    assert saved['snapshot']['preview'] == '' and saved['snapshot_sha256'] != item['snapshot_sha256']
    assert saved['note'] == note and saved['tags'] == [tag]

    reopened = LibraryStore(client.app.state.information_library.path)
    reopened.init()
    for query in (new_title, new_text, note, tag, f'{new_title} {tag}'):
        assert search(query) == [item['id']]
        assert [str(row.id) for row in reopened.list(owner['id'], query=query).items] == [item['id']]
    for query in (old_title, old_excerpt):
        assert search(query) == []
        assert reopened.list(owner['id'], query=query).total == 0
    assert reopened.get(owner['id'], item['id']).model_dump(mode='json') == saved

    client.post('/web-api/auth/logout', headers=HEADERS)
    other = signup(client, accounts, 'native-completion-other@example.com')
    assert client.get(item_path, headers=HEADERS).status_code == 404
    assert search(new_title) == search(note) == search(tag) == []
    assert reopened.list(other['id'], query=new_title).total == 0


def test_native_and_public_note_share_collection_in_both_orders(web,monkeypatch):
    from baoyan.modules.xiaohongshu.library import organization
    monkeypatch.setattr(organization,'read_public_link',lambda source:source)
    client=web[0]
    folder=client.post(BASE+'/folders',headers=HEADERS,json={'name':'我的面经'}).json()['id']
    for index, external_first in enumerate((False,True)):
        note_id=f'{index+1:024x}'
        source=seed(web,note_id=note_id)
        link={'url':'https://www.xiaohongshu.com/explore/'+note_id+'?app_platform=ios'}
        first=client.post(BASE+('/links' if external_first else '/items?folder='+folder),headers=HEADERS,
                          json={**link,'folder_id':folder} if external_first else source).json()
        client.patch(BASE+'/items/'+first['id'],headers=HEADERS,json={'expected_revision':first['revision'],'note':'保留笔记'})
        second=client.post(BASE+('/items' if external_first else '/links'),headers=HEADERS,
                           json=source if external_first else link).json()
        assert first['id']==second['id'] and second['note']=='保留笔记' and second['snapshot']['text']
        assert client.get(BASE+'/saved-link',headers=HEADERS,params={'url':link['url']}).json()['id']==first['id']
    assert client.get(BASE+'/items?folder='+folder,headers=HEADERS).json()['total']==2


def test_native_search_index_upgrade_repairs_only_stale_fields_and_retries_atomically(web, monkeypatch):
    from baoyan.modules.information_search import xhs_queue

    client, _, _, _, _, owner = web
    owner_id = owner['id']
    old_title, old_excerpt, body = '旧标题甲', '旧摘录乙', '旧版补全正文'
    note, tag = '私人备注', '自设标签'
    monkeypatch.setattr(xhs_queue, "WAIT_SECONDS", .02)
    store = client.app.state.information_library
    folder = client.post(BASE + '/folders', headers=HEADERS, json={'name': '我的目录'}).json()['id']
    records = []

    def set_state(item, active):
        response = client.patch(BASE + '/items/' + item['id'], headers=HEADERS, json={
            'expected_revision': item['revision'], 'note': note, 'tags': [tag], 'active': active,
        })
        assert response.status_code == 200, response.text
        return response.json()

    for index, active in enumerate((True, False), start=1):
        note_id = f'{index:024x}'
        native_title = f'补全的新标题{index}'
        link = client.post(BASE + '/links', headers=HEADERS, json={
            'url': 'https://www.xiaohongshu.com/explore/' + note_id,
            'title': old_title, 'excerpt': old_excerpt, 'folder_id': folder,
        }).json()
        set_state(link, True)
        payload = seed(web, note_id=note_id, title=native_title, text=body)
        completed = client.post(BASE + '/items', headers=HEADERS, json=payload).json()
        if not active:
            completed = set_state(completed, False)
        records.append(completed)
    healthy = client.post(BASE + '/items', headers=HEADERS,
                          json=seed(web, note_id='f' * 24, title='无须修复的原生标题')).json()

    def rows():
        with store.db() as db:
            return {row['id']: dict(row) for row in db.execute('SELECT * FROM information_items')}

    # The old capture appended the native body to the exact pre-completion
    # index, while storing the new native snapshot separately.
    stale = '\n'.join((old_title, '', old_excerpt, note, tag, body)).casefold()
    healthy_index = '\n'.join((healthy['title'], healthy['snapshot']['text'], '')).casefold()
    with store.db() as db:
        db.execute('PRAGMA user_version=0')
        db.executemany('UPDATE information_items SET search_text=? WHERE id=?',
                       [(stale, item['id']) for item in records] + [(healthy_index, healthy['id'])])
        db.execute(f"""CREATE TRIGGER fail_migration BEFORE UPDATE OF search_text ON information_items
            WHEN old.id = '{records[-1]['id']}' BEGIN SELECT RAISE(ABORT, 'injected upgrade failure'); END""")
    before = rows()
    assert store.list(owner_id, query=old_excerpt).total == 1
    assert not store.list(owner_id, query=records[0]['title']).items

    with pytest.raises(sqlite3.IntegrityError, match='injected upgrade failure'):
        LibraryStore(store.path).init()
    assert rows() == before
    with store.db() as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 0
        db.execute('DROP TRIGGER fail_migration')

    reopened = LibraryStore(store.path)
    reopened.init()
    repaired = rows()
    for record in records:
        identifier = record['id']
        assert {**repaired[identifier], 'search_text': stale} == before[identifier]
        assert reopened.get(owner_id, identifier).model_dump(mode='json') == record
        match = reopened.list(owner_id, query=f"{record['title']} {note} {tag} {body}",
                              active=record['active'], folder=folder)
        assert [str(item.id) for item in match.items] == [identifier]
        assert not reopened.list(owner_id, query=old_title, active=record['active']).items
        assert not reopened.list(owner_id, query=old_excerpt, active=record['active']).items
        assert not reopened.list('another-owner', query=record['title'], active=record['active']).items
    assert repaired[healthy['id']] == before[healthy['id']]

    with store.db() as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 1
        db.execute("""CREATE TRIGGER no_rewrite BEFORE UPDATE OF search_text ON information_items
                      BEGIN SELECT RAISE(ABORT, 'unexpected re-run'); END""")
    LibraryStore(store.path).init()
    assert rows() == repaired


def test_public_article_variants_preserve_one_bookmark_and_distinct_issue(web):
    client=web[0]
    base='https://mp.weixin.qq.com/s?__biz=sample&mid=123&idx='
    urls=[base+'1&utm_source=test',base+'1&scene=another',base+'2']
    ids=[client.post(BASE+'/links',headers=HEADERS,json={'url':url,'text':'明确补录'}).json()['id'] for url in urls]
    assert ids[0]==ids[1] and ids[0]!=ids[2]
    assert client.get(BASE+'/saved-link',headers=HEADERS,params={'url':base+'1'}).json()['id']==ids[0]

def test_zhihu_answer_save_search_and_summary_use_only_linked_answer(web, monkeypatch):
    from baoyan.modules.official_notices import reader
    from baoyan.modules.xiaohongshu.library import summary as service

    client = web[0]
    url = 'https://www.zhihu.com/question/10/answer/22'
    html = """<h1>Interview</h1><div class="AnswerItem" data-answer-id="21">
        <div class="RichContent-inner"><div class="RichText">wrong-first-answer</div></div></div>
        <div class="AnswerItem" data-zop='{"itemId":22}'>
        <meta itemprop="url" content="/question/10/answer/22">
        <div class="RichContent-inner"><div class="RichText">target-second-answer</div></div></div>"""
    monkeypatch.setattr(reader, 'download', lambda *_: (url, 'text/html', html.encode()))
    item = client.post(BASE+'/links', json={'url':url}, headers=HEADERS).json()
    assert item['snapshot']['text'] == 'target-second-answer'
    assert client.get(BASE+'/items', params={'query':'wrong-first-answer'}, headers=HEADERS).json()['total'] == 0
    for term, expected in [('target-second-answer',1), ('wrong-first-answer',0)]:
        plan = client.post('/web-api/information-search/topic-plan', json={'query':term,'sources':['zhihu']}, headers=HEADERS)
        assert plan.status_code == 200, plan.text
        assert len(plan.json()['cached']) == expected

    monkeypatch.setenv('MODEL_API_KEY','synthetic-only')
    async def model(config, instructions, payload, schema, **kwargs):
        source, = payload['sources']
        assert source['url'] == url and source['text'] == 'target-second-answer'
        paragraph = Paragraph(text='Summary of second answer.', source_id=source['id'], quote=source['text'])
        return SummaryResult(paragraphs=[paragraph]), {'total_tokens':7}, 'synthetic'
    monkeypatch.setattr(service, 'json_completion', model)
    response = client.post(BASE+'/summaries', json={
        'request_id':str(uuid4()), 'title':'Review', 'question':'Summarize the answer',
        'items':[{'id':item['id'], 'snapshot_sha256':item['snapshot_sha256']}],
    }, headers=HEADERS)
    assert response.status_code == 201 and response.json()['status'] == 'succeeded', response.text


def test_zhihu_unconfirmed_answer_stays_link_only(web, monkeypatch):
    from baoyan.modules.official_notices import reader

    client = web[0]
    for number, card, destination in [
        (31, 'data-answer-id="99"', '/question/10/answer/31'),
        (32, 'data-answer-id="32"', '/question/11/answer/32'),
        (33, 'data-answer-id="33"', '/question/10/answer/33'),
        (34, '', '/question/10/answer/34'),
        (35, 'data-answer-id="35"', '/question/10/answer/35'),
    ]:
        url = f'https://www.zhihu.com/question/10/answer/{number}'
        marker = '<meta itemprop="url" content="/question/11/answer/33">' if number == 33 else ''
        if number == 35:
            marker = '<meta itemprop="url" content="https://[">'
        html = f'<div class="AnswerItem" {card}>{marker}<div class="RichContent-inner"><span class="RichText">unconfirmed</span></div></div>'
        monkeypatch.setattr(reader, 'download', lambda *_: ('https://www.zhihu.com'+destination,'text/html',html.encode()))
        item = client.post(BASE+'/links', json={'url':url}, headers=HEADERS).json()
        assert item['url'] == url and not item['snapshot']['text']

def test_zhihu_question_redirected_answer_and_column_have_distinct_read_rules(web, monkeypatch):
    from baoyan.modules.official_notices import reader

    host = 'https://www.zhihu.com'
    question = host+'/question/10'
    column = 'https://zhuanlan.zhihu.com/p/50'
    html = b"""<h1>Title</h1><div class="Post-RichText">column body</div>
        <div class="AnswerItem" data-answer-id="21"><div class="RichContent-inner">first answer</div></div>
        <div class="AnswerItem" data-answer-id="22"><div class="RichContent-inner">second answer</div></div>"""
    cases = [
        (question, question, ''),
        (question+'/answer/21', question+'/answer/22', ''),
        (column, column+'?utm_source=redirect', 'column body'),
        ('https://zhuanlan.zhihu.com/p/51', column, ''),
    ]
    for requested, final, expected in cases:
        monkeypatch.setattr(reader, 'download', lambda *_: (final, 'text/html', html))
        response = web[0].post(BASE+'/links', json={'url':requested}, headers=HEADERS)
        assert response.status_code == 200, response.text
        item = response.json()
        assert item['url'] == requested and item['snapshot']['text'] == expected


def test_zhihu_original_reader_rejects_cross_document_and_nested_card_metadata(web, monkeypatch):
    from baoyan.modules.official_notices import reader

    answer = 'https://www.zhihu.com/question/12/answer/34'
    nested = ('<head><link rel="canonical" href="/question/12"></head><h1>问答</h1>'
              '<div class="AnswerItem"><div class="RichContent-inner">外层错文</div>'
              '<div class="AnswerItem"><link itemprop="url" href="/question/12/answer/34">'
              '<div class="RichContent-inner"><span class="RichText">同一回答正文</span></div></div></div>')
    column = 'https://zhuanlan.zhihu.com/p/62'
    wrong_column = ('<head><link rel="canonical" href="/p/63"></head>'
                    '<article><h1>另一篇</h1><div class="Post-RichText">错文</div></article>')
    for url, markup, expected in [(answer, nested, '同一回答正文'), (column, wrong_column, '')]:
        monkeypatch.setattr(reader, 'download', lambda *_: (url, 'text/html', markup.encode()))
        result = web[0].post(BASE+'/links', headers=HEADERS, json={'url':url})
        assert result.status_code == 200 and result.json()['snapshot']['text'] == expected

def test_official_reader_truncation_survives_capture_reopen_and_summary(web, monkeypatch):
    from io import BytesIO
    from reportlab.pdfgen.canvas import Canvas
    from baoyan.modules.official_notices import reader
    from baoyan.modules.xiaohongshu.library import summary as service

    pdf_bytes = BytesIO()
    pdf = Canvas(pdf_bytes)
    for page in range(1, 14):
        pdf.drawString(40, 700, f'Application materials for section {page}.')
        pdf.showPage()
    pdf.save()
    oversized = BytesIO()
    long_pdf = Canvas(oversized)
    for page in range(1, 25):
        long_pdf.drawString(40, 700, f'Application materials for section {page}.')
        for line in range(20):
            long_pdf.drawString(40, 660 - line * 20, 'Prepare your official application material copy.')
        long_pdf.showPage()
    long_pdf.save()
    body = 'Application materials. ' * 900 + 'Omitted tail.'
    short = 'Application materials. ' * 4
    documents = {
        'long.html': ('text/html', f'<article>{body}</article>'.encode(), True),
        'complete.pdf': ('application/pdf', pdf_bytes.getvalue(), False),
        'long.pdf': ('application/pdf', oversized.getvalue(), True),
        'short.html': ('text/html', f'<article>{short}</article>'.encode(), False),
    }

    def download(url, domains):
        mime, content, _ = documents[url.rsplit('/', 1)[1]]
        return url, mime, content

    monkeypatch.setattr(reader, 'download', download)
    client = web[0]
    items = []
    for name, (_, _, truncated) in documents.items():
        url = 'https://example.edu.cn/' + name
        response = client.post(BASE+'/links', json={'url':url}, headers=HEADERS)
        assert response.status_code == 200, response.text
        item = response.json()
        snapshot = client.get(BASE+'/items/'+item['id'], headers=HEADERS).json()['snapshot']
        assert snapshot == item['snapshot']
        assert snapshot['text_truncated'] is truncated, name
        assert 'Application materials' in snapshot['text']
        assert 'Omitted tail.' not in snapshot['text'] and 'section 24.' not in snapshot['text']
        if name.endswith('.pdf'):
            assert 'section 13.' in snapshot['text']
        items.append({'id':item['id'], 'snapshot_sha256':item['snapshot_sha256']})

    async def model(config, instructions, payload, schema, **kwargs):
        flags = {s['url'].rsplit('/', 1)[1]:s['text_truncated'] for s in payload['sources']}
        assert flags == {name:truncated for name, (_, _, truncated) in documents.items()}
        source = payload['sources'][0]
        paragraph = Paragraph(text='Materials.', source_id=source['id'], quote='Application materials')
        return SummaryResult(paragraphs=[paragraph]), {'total_tokens':7}, 'test'

    monkeypatch.setenv('MODEL_API_KEY', 'synthetic')
    monkeypatch.setattr(service, 'json_completion', model)
    result = client.post(BASE+'/summaries', headers=HEADERS, json={
        'request_id':str(uuid4()), 'title':'Sources', 'question':'List materials', 'items':items,
    })
    assert result.status_code == 201 and result.json()['status'] == 'succeeded', result.text
