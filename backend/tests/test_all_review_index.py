import sys,json,sqlite3
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[2]/'scripts/mentor_knowledge_base'))
from index_all_review_sources import index_reviews, body_hash, privacy_flags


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
    db.execute("update review_workbook_rows set department='' where record_id='1'")
    db.execute("update review_workbook_rows set institution='张三' where record_id='2'")
    result=index_reviews(db)
    assert result['unresolved_rows']=={'missing_identity_fields':1,'malformed_institution':1}
    assert db.execute("select count(*) from review_workbook_rows where record_id in ('1','2') and mentor_id is null and review_record_id is null and association_status='isolated'").fetchone()[0]==2
