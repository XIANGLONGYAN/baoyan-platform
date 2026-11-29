import sys
from pathlib import Path
import sqlite3
import json

sys.path.insert(0,str(Path(__file__).parents[2]/'scripts/mentor_knowledge_base'))
from expand_review_mentors import expansion,write_manual_review


def test_three_field_identity_expansion_preserves_departments_and_replays(tmp_path):
    db=sqlite3.connect(':memory:')
    db.executescript('''CREATE TABLE mentors(id TEXT PRIMARY KEY,name TEXT,normalized_name TEXT,institution TEXT,department TEXT,scope TEXT,city TEXT,body TEXT,classification TEXT);
    CREATE TABLE review_workbook_rows(record_id TEXT PRIMARY KEY,institution TEXT,name TEXT,department TEXT,file TEXT,sheet TEXT,physical_row INTEGER,mentor_id TEXT,body_sha256 TEXT);''')
    for rid,department in [('1','化工'),('2','材料'),('3','化工')]:
        db.execute('insert into review_workbook_rows values(?,?,?,?,?,?,?,?,?)',(rid,'甲大学','同名',department,'a.xlsx','s',int(rid),None,'text'+rid))
    added=expansion(db)
    assert len(added)==2 and len(set(added))==2
    assert expansion(db)==[]
    bodies=[json.loads(b) for b, in db.execute('select body from mentors')]
    assert all(b['identity_verification_status']=='review_attachment_only_unverified' and b['directions']=='' for b in bodies)
    assert {b['department'] for b in bodies}=={'化工','材料'}
    report=write_manual_review(db,tmp_path/'review.csv')
    assert report=={'manual_review_groups':1,'manual_review_profile_rows':2}
    assert '待审' in (tmp_path/'review.csv').read_text(encoding='utf-8-sig')
    db.close()
