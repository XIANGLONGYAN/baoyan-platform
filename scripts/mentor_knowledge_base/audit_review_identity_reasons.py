"""Mutually exclusive identity diagnostics; similarity never authorizes linking."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from import_review_bodies import norm, canonical


def classify(school, name, department, exact, school_name, name_department):
    if not all((school, name, department)):
        return 'missing_identity_fields'
    candidates = exact.get((school, name, department), [])
    if len(candidates) == 1:
        return 'unique_exact_identity'
    if len(candidates) > 1:
        return 'multiple_exact_identities'
    candidates = school_name.get((school, name), [])
    if len(candidates) > 1:
        return 'multiple_school_name_candidates_department_unresolved'
    if candidates:
        return 'same_school_name_department_differs'
    if name_department.get((name, department)):
        return 'same_name_department_school_differs_unverified'
    return 'no_matching_identity_candidate'


def audit(database, output):
    exact, school_name, name_department = defaultdict(list), defaultdict(list), defaultdict(list)
    totals, isolated, missing = Counter(), Counter(), Counter()
    with closing(sqlite3.connect(database.resolve().as_uri()+'?mode=ro', uri=True)) as db:
        for mid, school, name, department in db.execute('select id,institution,name,department from mentors'):
            s,n,d = map(norm, (school,name,department))
            exact[(s,n,d)].append(mid);school_name[(s,n)].append(mid);name_department[(n,d)].append(mid)
        output.mkdir(parents=True, exist_ok=False)
        with (output/'identity-reasons.jsonl').open('w', encoding='utf-8') as stream:
            for rid,s,n,d,status in db.execute('select record_id,institution,name,department,association_status from review_workbook_rows'):
                s,n,d = map(norm,(s,n,d))
                reason=classify(s,n,d,exact,school_name,name_department)
                totals[reason]+=1
                if status=='isolated':isolated[reason]+=1
                for field,value in [('institution',s),('name',n),('department',d)]:
                    if not value:missing[field]+=1
                stream.write(canonical({'record_id':rid,'reason':reason,'association_status':status})+'\n')
    report={'all_body_rows':dict(totals),'isolated_body_rows':dict(isolated),
            'missing_fields_overlapping':dict(missing),
            'note':'Counts are source rows, mutually exclusive reasons; school/department differences are candidates, not proven aliases.'}
    (output/'summary.json').write_text(canonical(report)+'\n', encoding='utf-8')
    print(canonical(report))
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__);p.add_argument('--database',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();audit(a.database,a.output)
