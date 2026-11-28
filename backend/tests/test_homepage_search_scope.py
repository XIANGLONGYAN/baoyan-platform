import sys
from pathlib import Path
import sqlite3
import json
sys.path.insert(0,str(Path(__file__).parents[2]/'scripts/mentor_knowledge_base'))
from homepage_search_scope import classify_institution,apply_scope,summary


def test_institution_scope_excludes_foreign_and_malformed_labels():
    assert classify_institution('清华大学')[0]=='china'
    assert classify_institution('香港科技大学')[0]=='china'
    assert classify_institution('台湾清华大学')[0]=='china'
    assert classify_institution('东京大学')[0]=='foreign'
    assert classify_institution('东北大学(日本)')[0]=='foreign'
    assert classify_institution('厦门大学马来西亚分校')[0]=='foreign'
    assert classify_institution('Auburn University')[0]=='foreign'
    assert classify_institution('张三')[0]=='unknown'
    assert classify_institution('其他高校')[0]=='unknown'


def test_scope_preserves_prior_status_and_counts():
    db=sqlite3.connect(':memory:')
    db.execute('create table jobs(mentor_id text,profile text,status text)')
    db.executemany('insert into jobs values(?,?,?)',[(str(i),json.dumps({'institution':s}),status)
        for i,(s,status) in enumerate([('清华大学','pending'),('东京大学','verified'),('张三','pending')])])
    apply_scope(db)
    assert summary(db)=={'china':{'pending':1},'foreign':{'verified':1},'unknown':{'pending':1}}
