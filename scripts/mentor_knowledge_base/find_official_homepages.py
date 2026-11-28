"""Resumable official homepage research. Read pages before accepting evidence."""
import argparse
import asyncio
import base64
from collections import defaultdict, Counter
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit, urljoin
import httpx


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def compact(value):
    return re.sub(r'\W+', '', str(value or '').casefold())


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links=[]; self.parts=[]; self.title=[]; self.in_title=False; self.hidden=0

    def handle_starttag(self, tag, attrs):
        if tag in {'script','style'}:self.hidden+=1
        if tag=='title':self.in_title=True
        if tag=='a':
            href=dict(attrs).get('href')
            if href:self.links.append(href)

    def handle_endtag(self, tag):
        if tag in {'script','style'} and self.hidden:self.hidden-=1
        if tag=='title':self.in_title=False

    def handle_data(self,data):
        if not self.hidden:self.parts.append(data)
        if self.in_title:self.title.append(data)


def public_url(url):
    try:
        p=urlsplit(url)
        return p.scheme in {'http','https'} and not p.username and p.port in {None,80,443} and bool(p.hostname) and not re.fullmatch(r'[\d.:]+',p.hostname) and '.' in p.hostname and not p.hostname.endswith(('.local','.localhost','.internal'))
    except ValueError:return False


def decode_search_url(url):
    from urllib.parse import parse_qs
    p=urlsplit(url)
    if (p.hostname or '').endswith('bing.com'):
        value=parse_qs(p.query).get('u',[''])[0]
        if value.startswith('a1'):
            try:return base64.urlsafe_b64decode(value[2:]+'='*((-len(value[2:]))%4)).decode()
            except (ValueError,UnicodeError):return ''
    return url


def accepted_page(mentor, url, title, body, domains):
    host=(urlsplit(url).hostname or '').lower()
    trusted=any(host==d or host.endswith('.'+d) for d in domains)
    cbody=compact(body);name=compact(mentor['name']);department=compact(mentor.get('department'))
    return (public_url(url) and trusted and bool(name) and name in compact(title) and name in cbody
            and bool(department) and department in cbody
            and not any(x in compact(title) for x in ['搜索结果','searchresults','facultylist']))


def academic_domain(host):
    return bool(re.search(r'\.(edu|edu\.cn|edu\.hk|edu\.au|edu\.sg|ac\.cn|cas\.cn|ac\.uk|ac\.jp|ac\.kr|ac\.nz)$',host.lower()))


def domain_supported(school,url,title,body,root):
    host=(urlsplit(url).hostname or '').lower()
    # A root landing page must identify the institution in its title and body.
    # News mentions and the teacher page itself cannot establish school ownership.
    return (bool(compact(school)) and public_url(url) and academic_domain(root) and (host==root or host.endswith('.'+root))
            and compact(school) in compact(title) and compact(school) in compact(body))


def search_queries(mentor,domains):
    school=re.split(r'\s+-\s+',mentor['institution'])[0].strip()
    name=mentor['name'].strip()
    chinese=bool(re.search(r'[\u4e00-\u9fff]',name))
    base=f'{school} {name}' if chinese else f'{name} {school}'
    suffix='教师主页' if chinese else 'faculty profile'
    sites=' ('+' OR '.join('site:'+d for d in sorted(domains)[:3])+')' if domains else ''
    queries=[f'{base} {mentor.get("department", "")} {suffix}{sites}',f'{base} {suffix}',f'"{name}" {school}']
    return list(dict.fromkeys(q[:180].strip() for q in queries))


def institution_domain(host):
    """Broaden a faculty host only to its institutional education-domain root."""
    parts=host.lower().split('.')
    if len(parts)>=3 and '.'.join(parts[-2:]) in {'edu.cn','edu.hk','ac.cn','cas.cn','ac.uk','edu.au','edu.sg','ac.jp','ac.kr','ac.nz'}:
        return '.'.join(parts[-3:])
    if len(parts)>=2 and parts[-1]=='edu':
        return '.'.join(parts[-2:])
    return host.lower()


def inputs(database):
    with closing(sqlite3.connect(database.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        masters=[json.loads(b) for b, in db.execute('select body from mentors order by institution,name,id')]
        evidence=[json.loads(b) for b, in db.execute("select body from records where kind='directory'")]
    domains=defaultdict(set);candidates=defaultdict(set)
    for m in masters:
        u=m.get('official_profile')
        if public_url(u or ''):domains[m['institution']].add(institution_domain(urlsplit(u).hostname))
    for r in evidence:
        u=r.get('official_url') or ''
        if public_url(u):
            domains[r['school']].add(institution_domain(urlsplit(u).hostname))
            candidates[(compact(r['school']),compact(r['teacher_name']),compact(r['department']))].add(u)
    return masters,domains,candidates


async def research(database, output, limit, candidate_only=False, env_file=None):
    output.mkdir(parents=True,exist_ok=True)
    queue=output/'homepage-research.sqlite3'
    masters,domains,candidates=inputs(database)
    config={}
    if env_file:
        for line in env_file.read_text(encoding='utf-8-sig').splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                k,v=line.split('=',1);config[k.strip()]=v.strip().strip('"').strip("'")
        if urlsplit(config.get('MODEL_API_BASE','')).hostname!='api.deepseek.com':
            raise ValueError('Official DeepSeek config required')
    with closing(sqlite3.connect(queue)) as db:
        db.execute('CREATE TABLE IF NOT EXISTS jobs(mentor_id TEXT PRIMARY KEY,profile TEXT NOT NULL,status TEXT NOT NULL,result TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS trusted_school_domains(school TEXT,domain TEXT,evidence TEXT NOT NULL,PRIMARY KEY(school,domain))')
        for school,domain in db.execute('select school,domain from trusted_school_domains'):
            domains[school].add(domain)
        domain_locks=defaultdict(asyncio.Lock)
        domain_failures=set()
        for m in masters:
            if not m.get('official_profile'):
                db.execute("INSERT OR IGNORE INTO jobs VALUES(?,?,'pending',NULL)",(m['id'],canonical(m)))
        db.commit()
        # Re-check all former results after tightening ambiguity handling.
        for mid,profile in db.execute("select mentor_id,profile from jobs where status='verified'").fetchall():
            m=json.loads(profile);key=tuple(compact(m[k]) for k in ('institution','name','department'))
            if len(candidates.get(key,[]))>1:
                db.execute("update jobs set status='ambiguous_candidates' where mentor_id=?",(mid,))
        db.commit()
        jobs=db.execute("select mentor_id,profile from jobs where status='pending' order by mentor_id").fetchall()
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='homepage_search_scope'").fetchone():
            china_ids={r[0] for r in db.execute("SELECT mentor_id FROM homepage_search_scope WHERE scope='china'")}
            jobs=[(mid,p) for mid,p in jobs if mid in china_ids]
        if candidate_only:
            jobs=[(mid,p) for mid,p in jobs if candidates.get(tuple(compact(json.loads(p)[k]) for k in ('institution','name','department')))]
        jobs=jobs[:limit]
        semaphore=asyncio.Semaphore(4)
        async with httpx.AsyncClient(timeout=18,follow_redirects=False,headers={'User-Agent':'Mozilla/5.0 (compatible; academic-profile-research)'}) as client:
            async def verify_domain(school,url,attempts,client):
                root=institution_domain(urlsplit(url).hostname or '')
                if not academic_domain(root):
                    attempts.append({'url':url,'reason':'unregistered_nonacademic_domain_requires_review'});return False
                async with domain_locks[(school,root)]:
                    if root in domains[school]:return True
                    if (school,root) in domain_failures:
                        attempts.append({'type':'domain_verification','domain':root,'reason':'ownership_not_confirmed_this_batch'});return False
                    for landing in [f'https://{root}/',f'https://www.{root}/']:
                        try:
                            async with client.stream('GET',landing) as stream:
                                content=bytearray()
                                async for chunk in stream.aiter_bytes():
                                    content.extend(chunk)
                                    if len(content)>2_000_000:break
                                if len(content)>2_000_000:
                                    attempts.append({'type':'domain_verification','url':landing,'reason':'page_too_large'});continue
                                r=httpx.Response(stream.status_code,headers=stream.headers,content=bytes(content),request=stream.request)
                            if r.status_code!=200:
                                attempts.append({'type':'domain_verification','url':landing,'http_status':r.status_code});continue
                            p=Page();p.feed(r.text);title=' '.join(p.title);body=' '.join(' '.join(p.parts).split())
                            if domain_supported(school,str(r.url),title,body,root):
                                evidence={'school':school,'domain':root,'url':str(r.url),'title':title,
                                    'identity_evidence':body[:20000],'sha256':sha256(r.content).hexdigest(),
                                    'checked_on':datetime.now(timezone.utc).isoformat(),'method':'independent_institution_landing_page'}
                                db.execute('insert or ignore into trusted_school_domains values(?,?,?)',(school,root,canonical(evidence)));db.commit()
                                domains[school].add(root);attempts.append({'type':'domain_verification','url':str(r.url),'reason':'verified_school_domain'});return True
                            attempts.append({'type':'domain_verification','url':str(r.url),'reason':'institution_ownership_not_supported'})
                        except httpx.HTTPError as exc:attempts.append({'type':'domain_verification','url':landing,'error':type(exc).__name__})
                    domain_failures.add((school,root))
                return False
            async def one(mid,profile):
                async with semaphore, httpx.AsyncClient(timeout=httpx.Timeout(18,pool=30),follow_redirects=False,
                        headers={'User-Agent':'Mozilla/5.0 (compatible; academic-profile-research)'}) as client:
                    m=json.loads(profile);key=tuple(compact(m[k]) for k in ('institution','name','department'))
                    urls=list(sorted(candidates.get(key,[])));attempts=[]
                    if len(urls)>1:
                        db.execute("update jobs set status='ambiguous_candidates',result=? where mentor_id=?",(canonical({'candidate_urls':urls}),mid));db.commit();return
                    queries=search_queries(m,domains[m['institution']])
                    query=queries[0]
                    try:
                        if candidate_only:raise LookupError('directory_candidates_only')
                        if config:
                            links=[]; successful_search=False
                            for query in queries:
                                for attempt in range(3):
                                    response=await client.post('https://api.deepseek.com/v1/tools/search',headers={'Authorization':'Bearer '+config['MODEL_API_KEY']},json={'query':query,'count':6,'need_content':False})
                                    if response.status_code not in {429,500,502,503,504}:break
                                    attempts.append({'type':'search_retry','http_status':response.status_code,'attempt':attempt+1,'query':query})
                                    await asyncio.sleep(2*(attempt+1))
                                if response.status_code in {401,402}:raise RuntimeError('SEARCH_AUTH_OR_QUOTA')
                                attempts.append({'type':'search_round','query':query,'http_status':response.status_code})
                                if response.status_code==200:
                                    successful_search=True
                                    payload=response.json()
                                    if not isinstance(payload.get('results'),list):raise ValueError('SEARCH_RESPONSE_INVALID')
                                    links.extend(r.get('url','') for r in payload['results'])
                            if response.status_code in {401,402}:raise RuntimeError('SEARCH_AUTH_OR_QUOTA')
                            if not successful_search:
                                attempts.append({'type':'search','http_status':response.status_code,'query':query,'reason':'search_http_failure'})
                                db.execute("update jobs set status='retryable_error',result=? where mentor_id=?",(canonical({'attempts':attempts}),mid));db.commit();return
                        else:
                            raise LookupError('reliable_native_search_not_configured')
                        for link in links:
                            u=decode_search_url(urljoin(str(response.url),link))
                            if public_url(u) and u not in urls:urls.append(u)
                        attempts.append({'type':'search','http_status':response.status_code,'query':query,'candidate_count':len(links)})
                    except (httpx.HTTPError,LookupError,ValueError) as e:
                        attempts.append({'type':'search','error':type(e).__name__,'reason':'search_transport_or_response_failure','query':query})
                        if not candidate_only:
                            db.execute("update jobs set status='retryable_error',result=? where mentor_id=?",(canonical({'attempts':attempts}),mid));db.commit();return
                    for url in urls:
                        host=(urlsplit(url).hostname or '').lower()
                        if not any(host==d or host.endswith('.'+d) for d in domains[m['institution']]):
                            if not await verify_domain(m['institution'],url,attempts,client):continue
                        if re.search(r'\.(pdf|docx?|xlsx?|zip)(?:$|\?)',urlsplit(url).path,re.I):
                            attempts.append({'url':url,'reason':'non_profile_document'});continue
                        try:
                            async with client.stream('GET',url) as streamed:
                                if 'html' not in streamed.headers.get('content-type','').lower():
                                    attempts.append({'url':url,'reason':'non_html_response','http_status':streamed.status_code});continue
                                content=bytearray()
                                async for chunk in streamed.aiter_bytes():
                                    content.extend(chunk)
                                    if len(content)>2_000_000:break
                                if len(content)>2_000_000:
                                    attempts.append({'url':url,'reason':'page_too_large'});continue
                                r=httpx.Response(streamed.status_code,headers=streamed.headers,content=bytes(content),request=streamed.request)
                            if r.status_code!=200:attempts.append({'url':url,'http_status':r.status_code});continue
                            p=Page();p.feed(r.text);title=' '.join(p.title);body=' '.join(' '.join(p.parts).split())
                            final=str(r.url)
                            if accepted_page(m,final,title,body,domains[m['institution']]):
                                evidence={'mentor_id':mid,'name':m['name'],'institution':m['institution'],'department':m['department'],
                                    'official_profile':final,'page_title':title,'checked_on':datetime.now(timezone.utc).isoformat(),
                                    'response_sha256':sha256(r.content).hexdigest(),'identity_evidence':body,
                                    'method':'official_domain_personal_title_name_department_v2','attempts':attempts,
                                    'domain_evidence':[json.loads(e) for e, in db.execute('select evidence from trusted_school_domains where school=?',(m['institution'],))]}
                                db.execute("update jobs set status='verified',result=? where mentor_id=?",(canonical(evidence),mid));db.commit();return
                            attempts.append({'url':final,'http_status':200,'reason':'identity_not_fully_supported'})
                        except httpx.HTTPError as e:attempts.append({'url':url,'error':type(e).__name__})
                    reason='no_candidates' if not urls else 'no_page_passed_identity_checks'
                    db.execute("update jobs set status='unresolved',result=? where mentor_id=?",(canonical({'failure_reason':reason,'attempts':attempts}),mid));db.commit()
            async def guarded(mid,profile):
                try:await one(mid,profile)
                except RuntimeError:
                    raise  # Authentication/balance failures stop; do not mark the entire queue failed.
                except Exception as exc:
                    db.execute("update jobs set status='retryable_error',result=? where mentor_id=?",(canonical({'failure_reason':'unexpected_worker_error','error':type(exc).__name__}),mid));db.commit()
            await asyncio.gather(*(guarded(mid,p) for mid,p in jobs))
        results=[json.loads(r) for r, in db.execute("select result from jobs where status='verified' order by mentor_id")]
        with (output/'verified-homepages.jsonl').open('w',encoding='utf-8') as stream:
            for r in results:stream.write(canonical(r)+'\n')
        report={'source_database_sha256':sha256(database.read_bytes()).hexdigest(),'statuses':dict(db.execute('select status,count(*) from jobs group by status')),
                'attempted_this_run':len(jobs),'verified_total':len(results)}
        (output/'report.json').write_text(canonical(report)+'\n',encoding='utf-8');print(canonical(report))


if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__);p.add_argument('--database',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--limit',type=int,default=100)
    p.add_argument('--candidate-only',action='store_true')
    p.add_argument('--env-file',type=Path)
    a=p.parse_args();asyncio.run(research(a.database,a.output,a.limit,a.candidate_only,a.env_file))
