"""Read the documented anonymous SkillsMP API without installing any skills."""
import json,subprocess,time,hashlib
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'skills/collections/2026-11-04/searches/skillsmp'
PLAN=[('information','推免'),('information','website monitor'),('profile','resume extraction'),('profile','个人知识库'),('mentor','advisor selection'),('mentor','导师'),('outreach','professor outreach'),('outreach','套磁'),('resume','academic cv'),('resume','学术简历'),('application_writing','research proposal'),('application_writing','个人陈述'),('language','english speaking'),('language','自我介绍'),('interview','mock interview'),('interview','模拟面试'),('research','literature review'),('research','论文阅读'),('documents','pdf'),('documents','幻灯片'),('planning','study plan'),('planning','申请管理'),('decision','offer comparison'),('decision','决策分析')]
OUT.mkdir(parents=True,exist_ok=True)
for category,query in PLAN:
    key=hashlib.sha256((category+'|'+query).encode()).hexdigest()[:20]
    target=OUT/(key+'.json')
    if target.exists():continue
    p=subprocess.run(['curl','--silent','--show-error','--get','--max-time','30','--data-urlencode','q='+query,'--data-urlencode','limit=50','--data-urlencode','page=1','--write-out','\n%{http_code}','https://skillsmp.com/api/v1/skills/search'],capture_output=True,text=True,timeout=40)
    body,_,status=p.stdout.rpartition('\n')
    try:response=json.loads(body)
    except ValueError:response={'parseable_json':False,'received_bytes':len(body)}
    record={'channel':'skillsmp-public-api','query':query,'category':category,'round':'initial','page':1,'limit':50,'http_status':status,'retrieved_at':datetime.now(timezone.utc).isoformat(),'pagination_scope':'first page, up to 50; public anonymous quota applies','response':response}
    target.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'query':query,'http_status':status,'success':response.get('success'),'returned':len(response.get('data',{}).get('skills',[]))},ensure_ascii=False),flush=True)
    if status in ('401','403','429'):break
    time.sleep(7)
