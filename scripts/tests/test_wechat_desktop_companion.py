import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import contextlib
import io
from datetime import datetime, timedelta
from types import SimpleNamespace

PATH = Path(__file__).resolve().parents[1] / 'wechat_desktop_companion.py'
spec = importlib.util.spec_from_file_location('companion', PATH)
c = importlib.util.module_from_spec(spec); sys.modules[spec.name] = c; spec.loader.exec_module(c)
BIZ = 'MTIzNDU2Nzg='
CONFIG = dict(workbench_origin='http://127.0.0.1:18180', boundfollow_id='a'*32,
              profile_username='gh_012345abcdef', account_name='测试号', expected_biz=BIZ, owner_id='user-a')
PROFILE = c.Profile('WeChatAppEx.exe','RootWebArea','Document',
    'weixin://resourceid/SubscriptionProfile/profile.html?userName=gh_012345abcdef', '测试号')
NOON = datetime(2026,12,2,12,0,tzinfo=c.CHINA)

class UI:
    def __init__(self): self.current = PROFILE; self.restored=True; self.closed=[]; self.opened=[]; self.blocked=False
    def busy(self): return self.blocked
    def profile(self): return self.current
    def cards(self, limit): return [c.Card('p','置顶',True), c.Card('1','同题'),c.Card('2','同题')]
    def open_article(self, card):
        self.opened.append(card.handle)
        return c.Article(card.handle, f'https://mp.weixin.qq.com/s?__biz={BIZ}&mid={card.handle}&idx=1&sn={"a"*32}&uin=PRIVATE&key=PRIVATE&exportkey=PRIVATE#BODY', '同题', '测试号')
    def close_article(self, token): self.closed.append(token); return self.restored

class HTTP:
    def __init__(self): self.calls=[]; self.fail=False
    def verify_owner(self): pass
    def register(self,batch):
        self.submit(batch);return {'id':'b'*32,'baseline_established':True}
    def submit(self, batch):
        if self.fail: raise RuntimeError('PRIVATEURL_COOKIE_BODY')
        self.calls.append(batch); return {'baseline_established': len(self.calls)==1}

class MigrationHTTP(HTTP):
    def __init__(self):
        super().__init__(); self.owner_ok=True;self.target='biz:'+BIZ;self.follow_id=CONFIG['boundfollow_id']
        self.evidence=[c.canonical_metadata(UI().open_article(c.Card(str(i),'同题')),BIZ)[1] for i in (1,2)]
        self.gets=[]
    def verify_owner(self):
        if not self.owner_ok:raise c.Deferred('owner_mismatch')
    def request(self,path):
        self.gets.append(path)
        if path.endswith('/follows'):return {'follows':[{'id':self.follow_id,'platform':'wechat','evidence':self.evidence,'enabled':False}]}
        if path.endswith('/wechat-accounts'):return [{'id':self.follow_id,'target':self.target}]
        raise AssertionError('unexpected request')
    def register(self,*args):raise AssertionError('migration must never register')
    def submit(self,batch):self.calls.append(batch);return {'baseline_established':False,'evidence_added':0,'inbox_added':0}

class Migration(unittest.TestCase):
    def prepare(self,root):
        legacy=c.load_ledger(root/'unused',CONFIG);legacy.pop('origin')
        legacy.update(baseline=True,completed_day=NOON.date().isoformat(),retry_after=42,extension={'keep':['x']},
            seen=[c.canonical_metadata(UI().open_article(c.Card(str(i),'同题')),BIZ)[0] for i in (1,2)])
        path=root/'ledger.json';path.write_bytes((json.dumps(legacy,ensure_ascii=False,indent=3)+'\n').encode())
        proof=root/'proof.json';proof.write_text(json.dumps({'request':{'origin':CONFIG['workbench_origin'],
            'owner_id':CONFIG['owner_id'],'follow_id':CONFIG['boundfollow_id'],'profile_id':CONFIG['profile_username'],'biz':BIZ},
            'response':{'id':CONFIG['boundfollow_id'],'baseline_established':True,'provenance':'desktop_user_metadata','inbox_added':0}}),encoding='utf-8')
        return path,proof,root/'backup.bin',legacy
    def test_exact_preservation_idempotence_and_scheduled_resume(self):
        with TemporaryDirectory() as d:
            path,proof,backup,old=self.prepare(Path(d));raw=path.read_bytes();http=MigrationHTTP()
            self.assertTrue(c.migrate_legacy_ledger(CONFIG,path,proof,backup,http))
            migrated=json.loads(path.read_bytes());self.assertEqual(backup.read_bytes(),raw)
            self.assertEqual({k:v for k,v in migrated.items() if k not in ('origin','origin_migration')},old)
            again=path.read_bytes();self.assertFalse(c.migrate_legacy_ledger(CONFIG,path,proof,backup,http));self.assertEqual(path.read_bytes(),again)
            self.assertEqual(c.run_once(CONFIG,path,UI(),http,send=True,scheduled=True,now=NOON),('not_due',0))
            self.assertEqual(http.calls,[])
            c.run_once(CONFIG,path,UI(),http,send=True,scheduled=True,now=NOON+timedelta(days=1))
            self.assertEqual(len(http.calls),1) # server idempotent batch, no baseline rebuild
    def test_snapshot_preserves_long_history_and_rejects_foreign_or_incomplete_proof(self):
        import sqlite3
        import hashlib
        for failure in (None,'owner','native','baseline','history','hash','wal','shm','journal'):
            with self.subTest(failure=failure),TemporaryDirectory() as d:
                root=Path(d);path,proof,backup,old=self.prepare(root)
                http=MigrationHTTP()
                articles=[c.canonical_metadata(UI().open_article(c.Card(str(i),'same')),BIZ) for i in range(1,25)]
                old['seen']=[key for key,_ in articles[:23]]
                path.write_text(json.dumps(old),encoding='utf-8');original=path.read_bytes()
                snapshot=root/'snapshot.sqlite'
                with sqlite3.connect(snapshot) as db:
                    db.executescript('CREATE TABLE follows(id,owner,platform,target); CREATE TABLE wechat_desktop_profiles(owner,profile_id,biz); CREATE TABLE wechat_desktop_baselines(owner,follow_id,baseline_at); CREATE TABLE follow_evidence(follow_id,title,url);')
                    db.execute('INSERT INTO follows VALUES(?,?,?,?)',(CONFIG['boundfollow_id'],'foreign' if failure=='owner' else CONFIG['owner_id'],'wechat','biz:'+BIZ))
                    db.execute('INSERT INTO wechat_desktop_profiles VALUES(?,?,?)',(CONFIG['owner_id'],'gh_foreign' if failure=='native' else CONFIG['profile_username'],BIZ))
                    if failure!='baseline': db.execute('INSERT INTO wechat_desktop_baselines VALUES(?,?,?)',(CONFIG['owner_id'],CONFIG['boundfollow_id'],42))
                    for _,article in (articles[1:] if failure=='history' else articles):
                        db.execute('INSERT INTO follow_evidence VALUES(?,?,?)',(CONFIG['boundfollow_id'],article['title'],article['url']))
                db.close()
                snapshot_bytes=snapshot.read_bytes()
                data=json.loads(proof.read_text());data['snapshot_sha256']='wrong' if failure=='hash' else hashlib.sha256(snapshot_bytes).hexdigest()
                proof.write_text(json.dumps(data))
                if failure in ('wal','shm','journal'):
                    Path(str(snapshot)+'-'+failure).write_bytes(b'dirty input')
                sidecars_before={item.name:item.read_bytes() for item in root.glob('snapshot.sqlite-*')}
                if failure:
                    with self.assertRaises(c.Deferred): c.migrate_legacy_ledger(CONFIG,path,proof,backup,http,snapshot=snapshot)
                    self.assertEqual(path.read_bytes(),original);self.assertFalse(backup.exists())
                else:
                    self.assertTrue(c.migrate_legacy_ledger(CONFIG,path,proof,backup,http,snapshot=snapshot))
                    migrated=c.load_ledger(path,CONFIG)
                    self.assertEqual({k:v for k,v in migrated.items() if k not in ('origin','origin_migration')},old)
                    self.assertEqual(backup.read_bytes(),original)
                    self.assertFalse(c.migrate_legacy_ledger(CONFIG,path,proof,backup,http,snapshot=snapshot))
                self.assertEqual(snapshot.read_bytes(),snapshot_bytes)
                self.assertEqual({item.name:item.read_bytes() for item in root.glob('snapshot.sqlite-*')},sidecars_before)
                self.assertEqual(http.calls,[])

    def test_snapshot_rejects_wal_history_and_sidecars_without_creating_any(self):
        import sqlite3
        import hashlib
        with TemporaryDirectory() as d:
            path=Path(d)/'snapshot.sqlite'
            db=sqlite3.connect(path)
            try:
                db.execute('CREATE TABLE history(value)');db.commit()
                db.execute('PRAGMA journal_mode=WAL')
                db.execute('PRAGMA wal_autocheckpoint=0')
                db.execute('INSERT INTO history VALUES(42)');db.commit()
                before={item.name:item.read_bytes() for item in Path(d).iterdir()}
                with self.assertRaisesRegex(c.Deferred,'migration_snapshot_dirty'):
                    c.snapshot_evidence(path,hashlib.sha256(path.read_bytes()).hexdigest(),[])
                self.assertEqual({item.name:item.read_bytes() for item in Path(d).iterdir()},before)
                # A copied main file without its WAL must also be refused, not
                # mistaken for complete history merely because no sidecar exists.
                copied=Path(d)/'incomplete.sqlite';copied.write_bytes(path.read_bytes())
                before=set(Path(d).iterdir())
                with self.assertRaisesRegex(c.Deferred,'migration_snapshot_dirty'):
                    c.snapshot_evidence(copied,hashlib.sha256(copied.read_bytes()).hexdigest(),[])
                self.assertEqual(set(Path(d).iterdir()),before)
            finally: db.close()

    def test_backup_creation_interrupt_and_publish_recover_without_partial_final(self):
        for fault in ('flush','publish-after','abandoned-temp'):
            with self.subTest(fault=fault),TemporaryDirectory() as d:
                path,proof,backup,old=self.prepare(Path(d));raw=path.read_bytes();http=MigrationHTTP()
                if fault=='flush':
                    with patch.object(c.os,'fsync',side_effect=OSError('backup flush interruption')):
                        with self.assertRaises(OSError):c.migrate_legacy_ledger(CONFIG,path,proof,backup,http)
                    self.assertFalse(backup.exists())
                elif fault=='publish-after':
                    real=c.os.link
                    def publish(source,target):
                        real(source,target)
                        raise OSError('after atomic backup publication')
                    with patch.object(c.os,'link',side_effect=publish):
                        with self.assertRaises(OSError):c.migrate_legacy_ledger(CONFIG,path,proof,backup,http)
                    self.assertEqual(backup.read_bytes(),raw)
                else:
                    abandoned=backup.with_name(backup.name+'.migration-backup-interrupted')
                    abandoned.write_bytes(raw[:9])
                self.assertEqual(path.read_bytes(),raw)
                self.assertTrue(c.migrate_legacy_ledger(CONFIG,path,proof,backup,http))
                self.assertEqual(backup.read_bytes(),raw)
                self.assertEqual(c.load_ledger(path,CONFIG)['seen'],old['seen'])
                if fault=='abandoned-temp':self.assertEqual(abandoned.read_bytes(),raw[:9])
                self.assertEqual(http.calls,[])

    def test_atomic_backup_never_overwrites_racing_conflicting_backup(self):
        with TemporaryDirectory() as d:
            path,proof,backup,_=self.prepare(Path(d));raw=path.read_bytes();real=c.os.link
            def conflict(source,target):
                target.write_bytes(b'unknown historical backup')
                return real(source,target)
            with patch.object(c.os,'link',side_effect=conflict):
                with self.assertRaisesRegex(c.Deferred,'migration_backup_conflict'):
                    c.migrate_legacy_ledger(CONFIG,path,proof,backup,MigrationHTTP())
            self.assertEqual(backup.read_bytes(),b'unknown historical backup')
            self.assertEqual(path.read_bytes(),raw)

    def test_wrong_owner_follow_origin_evidence_and_backup_rejected(self):
        for case in ('owner','follow','origin','evidence','backup','missing-proof'):
            with self.subTest(case=case),TemporaryDirectory() as d:
                path,proof,backup,_=self.prepare(Path(d));raw=path.read_bytes();http=MigrationHTTP();config=dict(CONFIG)
                if case=='owner':http.owner_ok=False
                if case=='follow':http.follow_id='c'*32
                if case=='origin':config['workbench_origin']='http://localhost:18441'
                if case=='evidence':http.evidence=[]
                if case=='backup':backup.write_bytes(b'conflict')
                if case=='missing-proof':proof.unlink()
                with self.assertRaises((c.Deferred,FileNotFoundError)):c.migrate_legacy_ledger(config,path,proof,backup,http)
                self.assertEqual(path.read_bytes(),raw);self.assertEqual(http.calls,[])
    def test_interrupted_before_or_after_replace_recovers_without_reset(self):
        for after in (False,True):
            with self.subTest(after=after),TemporaryDirectory() as d:
                path,proof,backup,old=self.prepare(Path(d));raw=path.read_bytes();http=MigrationHTTP()
                real=c.atomic_migration_write
                def crash(path,data):
                    if after:real(path,data)
                    raise OSError('simulated interruption')
                with patch.object(c,'atomic_migration_write',side_effect=crash):
                    with self.assertRaises(OSError):c.migrate_legacy_ledger(CONFIG,path,proof,backup,http)
                self.assertEqual(backup.read_bytes(),raw)
                self.assertEqual(c.migrate_legacy_ledger(CONFIG,path,proof,backup,http),not after)
                self.assertEqual(c.load_ledger(path,CONFIG)['seen'],old['seen'])

class Companion(unittest.TestCase):
    def test_ledger_never_reuses_baseline_across_origin_or_unbound_legacy(self):
        with TemporaryDirectory() as d:
            path=Path(d)/'ledger.json';state=c.load_ledger(path,CONFIG)
            c.save_ledger(path,state)
            with self.assertRaises(c.Deferred):c.load_ledger(path,{**CONFIG,'workbench_origin':'http://127.0.0.1:18441'})
            state.pop('origin');c.save_ledger(path,state)
            with self.assertRaises(c.Deferred):c.load_ledger(path,CONFIG)
    def test_origin_equivalence_is_scheme_host_port_not_dns_equivalence(self):
        self.assertEqual(c.canonical_origin('http://LOCALHOST/'),'http://localhost:80')
        self.assertEqual(c.canonical_origin('http://localhost:80'),'http://localhost:80')
        self.assertEqual(c.canonical_origin(CONFIG['workbench_origin']+'/'),c.canonical_origin(CONFIG['workbench_origin']))
        self.assertNotEqual(c.canonical_origin('http://localhost:18180'),c.canonical_origin('http://127.0.0.1:18180'))
        self.assertEqual(c.canonical_origin('http://[::1]:18441/'),'http://[::1]:18441')
    def test_busy_defers_without_delivery_and_resumes_only_after_scope_restored(self):
        with TemporaryDirectory() as d:
            path=Path(d)/'ledger.json';ui=UI();http=HTTP();ui.blocked=True
            with self.assertRaises(c.Deferred):c.run_once(CONFIG,path,ui,http,send=True,now=NOON)
            self.assertEqual(http.calls,[]);self.assertFalse(path.exists())
            ui.blocked=False;ui.current=None
            with self.assertRaises(c.Deferred):c.run_once(CONFIG,path,ui,http,send=True,now=NOON)
            self.assertEqual(http.calls,[])
            ui.current=PROFILE
            self.assertEqual(c.run_once(CONFIG,path,ui,http,send=True,now=NOON),('submitted',2))
    def test_publication_header_requires_explicit_date_and_time(self):
        expected = int(NOON.timestamp())
        for text in ('2026年12月2日 12:00', '2026-12-02 12:00:00'):
            self.assertEqual(c.header_published_at(text), expected)
        for text in ('今天 12:00', '星期六', '2026年12月2日', '2026年12-2日 12:00',
                     '2026-02-30 12:00', '2026-12-02 25:00', '', None):
            self.assertIsNone(c.header_published_at(text))
        # Minute precision never advances into that minute or uses discovery time.
        self.assertEqual(c.header_published_at('2026-12-02 12:00'), expected)
    def test_publication_time_metadata_is_optional_and_strict(self):
        article = UI().open_article(c.Card('1', '同题'))
        self.assertNotIn('published_at', c.canonical_metadata(article, BIZ)[1])
        timed = c.Article(article.token, article.url, article.title, article.publisher, int(NOON.timestamp()))
        self.assertEqual(c.canonical_metadata(timed, BIZ)[1]['published_at'], int(NOON.timestamp()))
        for invalid in (True, '1796184000', -1):
            with self.assertRaises(c.Deferred):
                c.canonical_metadata(c.Article(article.token, article.url, article.title, article.publisher, invalid), BIZ)
    def test_metadata_batch_dryrun_and_strip(self):
        with TemporaryDirectory() as d:
            ledger=Path(d)/'ledger.json'; ui=UI(); http=HTTP()
            self.assertEqual(c.run_once(CONFIG,ledger,ui,http,now=NOON),('dry_run',2))
            self.assertFalse(ledger.exists()); self.assertEqual(http.calls,[])
            c.run_once(CONFIG,ledger,ui,http,send=True,now=NOON)
            self.assertEqual(len(http.calls),1); self.assertEqual(len(http.calls[0]),2)
            for serialized in (json.dumps(http.calls),ledger.read_text()):
                for secret in ('PRIVATE','uin','exportkey','BODY','publisher'):
                    self.assertNotIn(secret,serialized)
            self.assertEqual(ui.closed,['1','2','1','2'])
            self.assertEqual(c.run_once(CONFIG,ledger,ui,http,send=True,now=NOON,scheduled=True),('not_due',0))
    def test_scope_busy_restore_fail_stop(self):
        for condition in ('busy','profile','restore'):
            ui=UI()
            if condition=='busy': ui.blocked=True
            if condition=='profile': ui.current=c.Profile('Weixin.exe','RootWebArea','Document',PROFILE.value,'测试号')
            if condition=='restore': ui.restored=False
            with self.assertRaises(c.Deferred): c.capture(ui,CONFIG)
            self.assertLessEqual(len(ui.opened),1)
    def test_clock_noon_weekday_weekend_and_restart_cooldown(self):
        self.assertFalse(c.due(NOON-timedelta(seconds=1), {'completed_day':None}))
        self.assertTrue(c.due(NOON, {'completed_day':None}))
        self.assertTrue(c.due(NOON+timedelta(days=3), {'completed_day':None})) # Saturday is also daily
        with TemporaryDirectory() as d:
            ledger=Path(d)/'ledger.json'; http=HTTP(); http.fail=True
            with self.assertRaises(RuntimeError): c.run_once(CONFIG,ledger,UI(),http,send=True,now=NOON)
            self.assertIsNone(json.loads(ledger.read_text())['completed_day'])
            http.fail=False
            self.assertEqual(c.run_once(CONFIG,ledger,UI(),http,send=True,now=NOON+timedelta(seconds=1)),('cooldown',0))
            c.run_once(CONFIG,ledger,UI(),http,send=True,now=NOON+timedelta(minutes=5))
            self.assertEqual(len(http.calls),1)
            changed={**CONFIG,'owner_id':'other'}
            with self.assertRaises(c.Deferred): c.run_once(changed,ledger,UI(),http,send=True,now=NOON)
    def test_origin_and_owner(self):
        for origin in ('https://example.org','http://127.0.0.1@evil.test','http://127.0.0.1/path'):
            with self.assertRaises(c.Deferred): c.validate_config({**CONFIG,'workbench_origin':origin})
        with TemporaryDirectory() as d:
            auth=Path(d)/'auth.json';auth.write_text(json.dumps({'owner_id':'other','cookie':'PRIVATE'}))
            with self.assertRaises(c.Deferred): c.Workbench({**CONFIG,'login_file':str(auth)})
    def test_register_entire_baseline_then_persist_id(self):
        with TemporaryDirectory() as d:
            root=Path(d);config={**CONFIG};config.pop('boundfollow_id');http=HTTP()
            c.run_once(config,root/'ledger.json',UI(),http,send=True,register=True,config_path=root/'config.json',now=NOON)
            self.assertEqual(json.loads((root/'config.json').read_text(encoding='utf-8'))['boundfollow_id'],'b'*32)
            self.assertEqual(len(http.calls),1);self.assertEqual(len(http.calls[0]),2)
            self.assertEqual(json.loads((root/'ledger.json').read_text())['binding'][1],'b'*32)
    def test_restart_after_registration_before_ledger_save(self):
        with TemporaryDirectory() as d:
            ledger=Path(d)/'ledger.json';unbound={**CONFIG};unbound.pop('boundfollow_id')
            c.save_ledger(ledger,c.load_ledger(ledger,unbound))
            state=c.load_ledger(ledger,CONFIG)
            self.assertEqual(state['binding'][1],CONFIG['boundfollow_id'])
            wrong={**CONFIG,'owner_id':'other'}
            with self.assertRaises(c.Deferred):c.load_ledger(ledger,wrong)
    def test_actual_driver_fails_before_unknown_click(self):
        driver=c.PywinautoDriver(CONFIG)
        with patch.object(c,'exact_profile'):
            with self.assertRaises(c.Deferred): driver.open_article(c.Card('1','标题'))
    def test_wrong_header_closes_only_owned_article_and_stops(self):
        ui=UI()
        with patch.object(ui,'open_article',return_value=c.Article('owned',f'https://mp.weixin.qq.com/s?__biz={BIZ}&mid=1&idx=1&sn={"a"*32}','其他题','测试号')):
            with self.assertRaises(c.Deferred): c.capture(ui,CONFIG)
        self.assertEqual(ui.closed,['owned'])
    def test_cli_never_logs_raw_error(self):
        with TemporaryDirectory() as d:
            config=Path(d)/'config.json'; config.write_text(json.dumps(CONFIG))
            stream=io.StringIO()
            with patch.object(sys,'argv',['companion','--config',str(config),'--ledger',str(Path(d)/'ledger.json')]), patch.object(c,'run_once',side_effect=RuntimeError('COOKIE_PASSWORD_PRIVATEURL_BODY')), contextlib.redirect_stdout(stream):
                self.assertEqual(c.main(), 1)
            self.assertEqual(stream.getvalue(),'deferred error=RuntimeError count=0\n')
    def test_cli_once_deferred_fails_and_success_succeeds(self):
        with TemporaryDirectory() as d:
            config=Path(d)/'config.json'; config.write_text(json.dumps(CONFIG))
            arguments=['companion','--config',str(config),'--ledger',str(Path(d)/'ledger.json'),'--once']
            for result, expected in ((c.Deferred('PRIVATE'),1),(('dry_run',2),0)):
                with self.subTest(result=result), patch.object(sys,'argv',arguments), contextlib.redirect_stdout(io.StringIO()):
                    options={'side_effect':result} if isinstance(result,Exception) else {'return_value':result}
                    with patch.object(c,'run_once',**options): self.assertEqual(c.main(),expected)
    def test_biz_plus_preserved_and_duplicate_rejected(self):
        article=c.Article('owned',f'https://mp.weixin.qq.com/s?__biz=x+y=&mid=1&idx=1&sn={"a"*32}','标题','测试号')
        self.assertIn('x%2By%3D',c.canonical_metadata(article,'x+y=')[1]['url'])
        with self.assertRaises(c.Deferred):c.canonical_metadata(c.Article('owned',article.url+'&mid=2','标题','测试号'),'x+y=')
    def test_document_value_bounded_legacy_fallback(self):
        doc=SimpleNamespace()
        with patch.object(c,'legacy_document_value',return_value='https://mp.weixin.qq.com/s'):
            self.assertEqual(c.PywinautoDriver.document_value(doc),'https://mp.weixin.qq.com/s')
        with patch.object(c,'legacy_document_value',return_value='x'*32769):
            with self.assertRaises(c.Deferred):c.PywinautoDriver.document_value(doc)
    def test_click_scope_rejects_offscreen_disabled_and_outside_profile(self):
        rect=lambda l,t,r,b:SimpleNamespace(left=l,top=t,right=r,bottom=b)
        control=SimpleNamespace(is_visible=lambda:True,is_enabled=lambda:True,rectangle=lambda:rect(20,20,40,40))
        driver=c.PywinautoDriver(CONFIG)
        driver.window=SimpleNamespace(handle=1)
        driver.document=SimpleNamespace(rectangle=lambda:rect(10,10,80,80))
        self.assertFalse(hasattr(driver.window,'client_rect'))
        with patch.object(c,'client_screen_bounds',return_value=(0,0,100,100)):
            self.assertTrue(driver.click_scope(control,card=True))
            control.rectangle=lambda:rect(120,120,140,140)
            self.assertFalse(driver.click_scope(control,card=True))
            control.rectangle=lambda:rect(0,0,4,4)
            self.assertFalse(driver.click_scope(control,card=True))
            control.is_visible=lambda:False
            self.assertFalse(driver.click_scope(control))

class Node:
    def __init__(self, kind, name='', aid='', rid=None, children=(), value='', action=None):
        self.element_info=SimpleNamespace(control_type=kind,name=name,automation_id=aid,runtime_id=rid)
        self.nodes=list(children);self.iface_value=SimpleNamespace(CurrentValue=value);self.action=action
    def children(self, **filters):
        if 'auto_id' in filters: raise TypeError('unsupported pywinauto condition')
        return [n for n in self.nodes if all(getattr(n.element_info,{'auto_id':'automation_id'}.get(k,k))==v for k,v in filters.items())]
    def descendants(self, **filters):
        if 'auto_id' in filters: raise TypeError('unsupported pywinauto condition')
        return self.children(**filters)+[n for child in self.nodes for n in child.descendants(**filters)]
    def click_input(self):
        if self.action:self.action()
    def is_visible(self):return True
    def is_enabled(self):return True

class Lifecycle(c.PywinautoDriver):
    def __init__(self):
        super().__init__(CONFIG);self.state='profile';self.clicked=[];self.extra=False
        self.card=Node('Group',children=[Node('Text','同题')],action=self.open_new)
        self.card_controls={'1':self.card};self.window=self;self.handle=1
    def open_new(self):self.clicked.append('card');self.state='article'
    def close_new(self):self.clicked.append('new_close');self.state='profile'
    def busy(self):return False
    def foreground(self):return 1
    def input_clock(self):return 1,20000
    def click_scope(self,control,card=False):return True
    def profile(self):return PROFILE if self.state=='profile' else None
    def tree(self):
        tabs=[]
        for rid in (10,20)+((30,) if self.state=='article' else ()):
            active=(rid==30 if self.state=='article' else rid==20)
            buttons=[Node('Button','更多'),Node('Button','关闭',action=self.close_new if rid==30 else lambda:self.clicked.append('OLD_CLOSE'))] if active else []
            tabs.append(Node('Pane',rid=[rid],children=buttons))
        if self.extra:tabs.append(Node('Pane',rid=[40]))
        nodes=[Node('Pane',aid='view_22',children=[Node('Pane',children=tabs)]),Node('Button','关闭',action=lambda:self.clicked.append('GLOBAL_CLOSE'))]
        if self.state=='article':
            nodes.append(Node('Document',aid='RootWebArea',value=f'https://mp.weixin.qq.com/s?__biz={BIZ}&mid=1&idx=1&sn={"a"*32}&uin=SECRET',children=[Node('Text','同题',aid='activity-name'),Node('Button','测试号',aid='js_name')]))
            # A small iframe must not become the article document.
            nodes.append(Node('Document',aid='RootWebArea',value='https://iframe.invalid'))
        return Node('Window',children=nodes)
    def descendants(self,**filters):return self.tree().descendants(**filters)

class TabLifecycle(unittest.TestCase):
    def test_two_owned_tab_cycles_never_close_original_or_global_tab(self):
        driver=Lifecycle()
        for _ in range(2):
            article=driver.open_article(c.Card('1','同题'))
            self.assertTrue(driver.close_article(article.token))
            self.assertEqual(driver.profile(),PROFILE)
        self.assertEqual(driver.clicked,['card','new_close','card','new_close'])
    def test_screensaver_foreground_does_not_read_or_restore_focus(self):
        driver=c.PywinautoDriver(CONFIG)
        window=SimpleNamespace(element_info=SimpleNamespace(process_id=1),descendants=lambda **kwargs:self.fail('screensaver docs must not be read'))
        desktop=SimpleNamespace(window=lambda **kwargs:SimpleNamespace(wrapper_object=lambda:window))
        with patch.object(driver,'foreground',return_value=99),patch.object(driver,'desktop',return_value=desktop),patch.object(driver,'process_name',return_value='ScreenSaver.exe'):
            with self.assertRaises(c.Deferred):driver.profile()
    def test_explicit_header_time_survives_owned_tab_capture(self):
        driver=Lifecycle()
        original=driver.tree
        def tree():
            root=original()
            for doc in root.nodes:
                if doc.element_info.control_type=='Document' and doc.iface_value.CurrentValue.startswith('https://mp.weixin.qq.com/s?'):
                    doc.nodes.extend([Node('Text','2026年12月2日 12:00',aid='publish_time'),
                                      Node('Text','2099年1月1日 00:00',aid='js_content')])
            return root
        driver.tree=tree
        article=driver.open_article(c.Card('1','同题'))
        self.assertEqual(article.published_at,int(NOON.timestamp()))
        self.assertTrue(driver.close_article(article.token))
    def test_group_publication_header_and_ambiguous_or_missing_time(self):
        stamp='2026年12月2日 12:00'
        header=Node('Group',aid='publish_time',children=[Node('Text',stamp)])
        doc=Node('Document',children=[header,Node('Text','2099年1月1日 00:00',aid='js_content')])
        self.assertEqual(c.document_published_at(doc),int(NOON.timestamp()))
        header.nodes.append(Node('Text','2026年12月3日 12:00'))
        self.assertIsNone(c.document_published_at(doc))
        header.nodes.clear()
        self.assertIsNone(c.document_published_at(doc))

    def test_foreground_binding_works_when_enumeration_omits_window(self):
        config={**CONFIG,'article_tab_confirmed_at':'2026-12-02T12:00:00+08:00'}
        driver=c.PywinautoDriver(config)
        doc=Node('Document',CONFIG['account_name'],aid='RootWebArea',value=PROFILE.value)
        window=Node('Window',children=[doc]);window.handle=58660214;window.element_info.process_id=16312
        desktop=SimpleNamespace(window=lambda **kwargs:SimpleNamespace(wrapper_object=lambda:window),
            windows=lambda: self.fail('must not enumerate desktop windows'))
        with patch.object(driver,'foreground',return_value=58660214),patch.object(driver,'desktop',return_value=desktop),patch.object(driver,'process_name',return_value='WeChatAppEx.exe'):
            self.assertEqual(driver.profile(),PROFILE)
    def test_nonwechat_foreground_never_reads_document(self):
        driver=c.PywinautoDriver(CONFIG)
        window=SimpleNamespace(element_info=SimpleNamespace(process_id=1),descendants=lambda **kwargs:self.fail('non-WeChat document read'))
        desktop=SimpleNamespace(window=lambda **kwargs:SimpleNamespace(wrapper_object=lambda:window))
        with patch.object(driver,'foreground',return_value=100),patch.object(driver,'desktop',return_value=desktop),patch.object(driver,'process_name',return_value='notepad.exe'):
            with self.assertRaises(c.Deferred):driver.profile()
    def test_uia_autoid_filtered_locally_not_passed_to_pywinauto(self):
        desired=Node('Text','标题',aid='activity-name')
        root=Node('Document',children=[desired,Node('Text','正文',aid='body')])
        self.assertEqual(c.uia_controls(root,'descendants',control_type='Text',auto_id='activity-name'),[desired])
        self.assertEqual(c.uia_controls(root,'children',control_type='Text',auto_id='activity-name'),[desired])
    def test_weekday_boundary_skips_pinned_and_uses_visible_subset(self):
        driver=Lifecycle()
        pinned=Node('Group',children=[Node('Text','置顶旧文')])
        ordinary=Node('Group',children=[Node('Text','普通文'),Node('Text','阅读 100 赞 3')])
        doc=Node('Document',children=[Node('Group',children=[Node('Group',aid='app',children=[Node('Text','置顶'),pinned,Node('Text','星期六'),ordinary])])])
        driver.document=doc
        cards=driver.cards(10)
        self.assertEqual([card.title for card in cards],['普通文'])
        # No publication timestamp is synthesized from the weekday label.
        self.assertFalse(hasattr(cards[0],'published_at'))
    def test_runtime_owned_tab_only(self):
        driver=Lifecycle(); article=driver.open_article(c.Card('1','同题'))
        self.assertEqual(article.title,'同题');self.assertNotEqual(article.token,'')
        self.assertTrue(driver.close_article(article.token))
        self.assertEqual(driver.clicked,['card','new_close'])
        self.assertEqual(driver.profile(),PROFILE)
    def test_extra_tab_or_unknown_token_never_closes(self):
        driver=Lifecycle();article=driver.open_article(c.Card('1','同题'));driver.extra=True
        self.assertFalse(driver.close_article(article.token));self.assertFalse(driver.close_article('old'))
        self.assertEqual(driver.clicked,['card'])
    def test_no_new_tab_defers_without_closing(self):
        driver=Lifecycle();driver.card.action=lambda:driver.clicked.append('card')
        with patch.object(c.time,'monotonic',side_effect=[0,9]):
            with self.assertRaises(c.Deferred):driver.open_article(c.Card('1','同题'))
        self.assertEqual(driver.clicked,['card'])

if __name__=='__main__': unittest.main()
