"""Retry one synthetic model smoke and continue all known release checks.

Print fixed script names/return codes only; no model output or credentials.
"""
import json
import os
from pathlib import Path
import subprocess

SCRIPTS=('check_profile_intake.py','check_materials.py','check_mentor_discovery.py','check_interview.py',
         'check_applications.py','check_notices.py','check_reading.py','check_mentor_outreach.py','check_resume_review.py')


def main():
    if os.geteuid()!=0:raise RuntimeError('Operator required')
    root=Path('/srv/yanluai/current').resolve()
    if root.name!='b1def47c80a86cf4f8d8c3928cad9d25204fce13':raise RuntimeError('Expected PR174 release')
    results=[]
    for script in SCRIPTS:
        try:
            result=subprocess.run([str(root/'backend/.venv/bin/python'),'-B',str(root/'scripts'/script)],
                                  cwd=root,capture_output=True,timeout=180)
            row={'script':script,'returncode':result.returncode,'output_withheld':True}
        except subprocess.TimeoutExpired:
            row={'script':script,'timeout':True,'output_withheld':True}
        results.append(row);print(json.dumps(row),flush=True)
    print(json.dumps({'revision':root.name,'all_passed':all(r.get('returncode')==0 for r in results),'results':results}),flush=True)


if __name__=='__main__':main()
