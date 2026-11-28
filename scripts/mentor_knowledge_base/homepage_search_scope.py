"""Operational institution scope for homepage research, not nationality."""
import re
from urllib.parse import urlsplit

FOREIGN_NAMES = ('东京大学', '东京工业大学', '东北大学(日本)', '东北大学（日本）',
                 '京都大学', '大阪大学', '九州大学', '北海道大学', '筑波大学',
                 '名古屋大学', '新加坡', '马来西亚', '悉尼', '墨尔本', '澳大利亚',
                 '韩国', '美国', '英国', '加拿大', '德国', '法国')


def classify_institution(school, registered_china=()):
    """Conservative label classification; ambiguous/malformed labels do not run."""
    if any(value in school for value in FOREIGN_NAMES):
        return 'foreign', 'explicit_foreign_institution_or_location'
    if school in registered_china:
        return 'china', 'existing_china_institution_evidence'
    if not re.search(r'[\u4e00-\u9fff]', school):
        return 'foreign', 'non_chinese_label_outside_registered_china'
    if school.startswith(('香港', '澳门', '臺灣', '台湾')):
        return 'china', 'china_region_institution_label'
    if re.search(r'大学|学院|研究所|研究院|科学|实验室|医院|地震局', school) and not any(
            value in school for value in ('其他高校', '大部分老师', '小程序')):
        return 'china', 'chinese_institution_label_provisional'
    return 'unknown', 'malformed_or_unresolved_institution'


def apply_scope(db, registered_china=()):
    import json
    db.execute('CREATE TABLE IF NOT EXISTS homepage_search_scope(mentor_id TEXT PRIMARY KEY,scope TEXT NOT NULL,reason TEXT NOT NULL)')
    for mid, profile in db.execute('SELECT mentor_id,profile FROM jobs').fetchall():
        school = json.loads(profile)['institution']
        scope, reason = classify_institution(school, registered_china)
        db.execute('INSERT OR REPLACE INTO homepage_search_scope VALUES(?,?,?)', (mid, scope, reason))
    db.commit()


def summary(db):
    return {scope: dict(db.execute('SELECT j.status,count(*) FROM jobs j JOIN homepage_search_scope s USING(mentor_id) WHERE s.scope=? GROUP BY j.status', (scope,)))
            for scope in ('china','foreign','unknown')}
