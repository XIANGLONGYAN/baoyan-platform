import sys,json,sqlite3
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[2]/'scripts/mentor_knowledge_base'))
from index_all_review_sources import index_reviews, body_hash, privacy_flags
from test_mentor_library import installed, delivery


def test_indexed_unapproved_body_is_withheld_by_review_api(installed):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from baoyan.modules.mentor_matching.library.api import create_router
    with sqlite3.connect(installed.root / 'versions/v1/mentors.sqlite3') as db:
        db.execute('create table review_workbook_rows(record_id text primary key,institution text,name text,department text,text text,body_sha256 text,file text,sheet text,physical_row integer,raw_cells_json text,original_issues_json text,mentor_id text,review_record_id text,association_status text,display_permission text)')
        db.execute('insert into review_workbook_rows values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                   ('raw', '甲大学', '张明', '材料系', 'private narrative', body_hash('private narrative'),
                    'a.xlsx', 'sheet', 2, '[]', '[]', None, None, 'isolated', 'withheld'))
        index_reviews(db)
    app = FastAPI()
    app.include_router(create_router(installed, lambda: 'test', lambda: None))
    response = TestClient(app).get('/web-api/mentor-library/mentors/M1/reviews')
    assert response.status_code == 200
    assert response.json()['total'] == 1
    assert 'private narrative' not in response.text
    assert 'text' not in response.json()['items'][0]['data']


def test_privacy_check_handles_long_chinese_text_and_preserves_email_flag():
    assert privacy_flags('一段很长的匿名评价' * 10000) == []
    assert 'possible_email' in privacy_flags('匿名评价' * 10000 + ' person@example.edu.cn')


def test_source_identity_index_preserves_cross_identity_and_replay():
    from baoyan.modules.mentor_matching.library.importer import DDL
    db=sqlite3.connect(':memory:');db.executescript(DDL)
    db.execute('create table review_workbook_rows(record_id text primary key,institution text,name text,department text,text text,body_sha256 text,file text,sheet text,physical_row integer,raw_cells_json text,original_issues_json text,mentor_id text,review_record_id text,association_status text,display_permission text)')
    for rid,name in [('1','张三'),('2','张三'),('3','李四')]:
        db.execute('insert into review_workbook_rows values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(rid,'甲大学',name,'化工学院','同文',body_hash('同文'),'a.xlsx','s',int(rid),'[]','[]',None,None,'isolated','withheld'))
    result=index_reviews(db)
    assert result['added_mentor_source_identities']==2
    assert result['added_review_records']==2
    assert result['cross_identity_text_groups_marked']==2
    assert db.execute("select count(*) from review_workbook_rows where association_status='linked'").fetchone()[0]==3
    second=index_reviews(db)
    assert second['added_review_records']==second['changed_reviews']==second['added_mentor_source_identities']==0
    assert all(json.loads(body)['same_text_other_identities'] for body, in db.execute("select body from records where kind='reviews'"))
    from baoyan.modules.mentor_matching.library.repository import visible_review
    assert all('text' not in visible_review(json.loads(body)) for body, in db.execute("select body from records where kind='reviews'"))
    assert db.execute("select count(*) from review_workbook_rows where display_permission='withheld'").fetchone()[0] == 3
    approvals = [{'record_id': rid, 'mentor_id': mid, 'body_sha256': body_hash('同文'),
                  'reviewer': 'test-reviewer', 'identity_evidence': 'checked fixture',
                  'content_checked': True, 'permission': 'authenticated_display'}
                 for rid, mid in db.execute('select record_id,mentor_id from review_workbook_rows')]
    index_reviews(db, approvals=approvals)
    assert db.execute("select count(*) from review_workbook_rows where display_permission='withheld'").fetchone()[0] == 3
    index_reviews(db, approvals=approvals, release=True)
    assert all('text' in visible_review(json.loads(body)) for body, in db.execute("select body from records where kind='reviews'"))
    import pytest
    with pytest.raises(ValueError, match='approvals'):
        index_reviews(db, release=True)
    db.execute("update review_workbook_rows set department='' where record_id='1'")
    db.execute("update review_workbook_rows set institution='张三' where record_id='2'")
    result=index_reviews(db)
    assert result['unresolved_rows']=={'missing_identity_fields':1,'malformed_institution':1}
    assert db.execute("select count(*) from review_workbook_rows where record_id in ('1','2') and mentor_id is null and review_record_id is null and association_status='isolated'").fetchone()[0]==2
