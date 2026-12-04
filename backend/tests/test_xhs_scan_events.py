import json
import logging
from types import SimpleNamespace

import pytest

from baoyan.modules.xiaohongshu import session_service as service


def event(instance, scan='a'*32, stage='waiting', code='wait_started'):
    return dict(instance_id=instance, scan_id=scan, stage=stage, code=code,
                timestamp='2026-12-03T01:02:03.123456789Z')


def write(item, events):
    directory=item.state/'.xhs-scan-events'
    directory.mkdir(mode=0o700,exist_ok=True)
    path=directory/'events.json'
    path.write_text(json.dumps({'version':1,'events':events}));path.chmod(0o600)
    return path


def instance(tmp_path):
    tmp_path.mkdir(exist_ok=True)
    return service.Instance(SimpleNamespace(), 1, 'secret', tmp_path)


def logs(caplog):
    return [json.loads(record.message) for record in caplog.records if json.loads(record.message).get('event')=='xhs_scan']


def test_replacement_timeout_old_instance_and_late_old_scan(tmp_path,caplog):
    caplog.set_level(logging.INFO)
    pool=service.Pool(tmp_path,'unused',2);item=instance(tmp_path)
    first=event(item.instance_id)
    write(item,[first]);pool.collect_events('private@example.org',item)
    new=event(item.instance_id,'b'*32)
    write(item,[first,event(item.instance_id,stage='replaced',code='replaced'),new,
                event(item.instance_id,stage='saved',code='save_succeeded'),
                event(item.instance_id,'b'*32,'timed_out','wait_timeout')])
    pool.collect_events('private@example.org',item);pool.collect_events('private@example.org',item)
    assert [r['stage'] for r in logs(caplog)]==['waiting','replaced','waiting','saved','timed_out']
    assert 'private@example.org' not in caplog.text
    assert [r['current'] for r in logs(caplog)]==[True,False,True,False,True]
    assert len(item.seen_events)<=32 and len(item.known_scans)<=32
    replacement=instance(tmp_path)
    pool.collect_events('private@example.org',replacement)
    assert len(logs(caplog))==5


def test_failure_checks_and_two_owner_isolation(tmp_path,caplog):
    caplog.set_level(logging.INFO)
    pool=service.Pool(tmp_path,'unused',2)
    for owner in ('alice-private','bob-private'):
        item=instance(tmp_path/owner)
        write(item,[event(item.instance_id),event(item.instance_id,stage='save_failed',code='save_failed'),
                    *[event(item.instance_id,stage='checked',code=value) for value in ('logged_in','not_logged_in','unknown','error')]])
        pool.collect_events(owner,item)
    rows=logs(caplog)
    assert len(rows)==12 and len({r['owner_ref'] for r in rows})==2
    assert all(len(r['owner_ref'])==32 for r in rows)
    assert not any(owner in caplog.text for owner in ('alice-private','bob-private'))
    assert [r['code'] for r in rows[:6]]==['wait_started','save_failed','logged_in','not_logged_in','unknown','error']


@pytest.mark.parametrize('mutation',[
    lambda e:e.update(error='private-cookie-url'),
    lambda e:e.update(code='private-cookie-url'),
    lambda e:e.update(scan_id='private-owner'),
    lambda e:e.update(timestamp='private-path'),
    lambda e:e.update(stage='lease_succeeded'),
])
def test_unsafe_payload_never_reaches_journal(tmp_path,caplog,mutation):
    caplog.set_level(logging.INFO);item=instance(tmp_path)
    row=event(item.instance_id);mutation(row);write(item,[row])
    service.Pool(tmp_path,'unused',1).collect_events('owner',item)
    assert len(caplog.records)==1
    assert 'private-cookie-url' not in caplog.text
    assert json.loads(caplog.records[0].message)['outcome']=='diagnostics_unavailable'


def test_symlink_size_and_count_rejected(tmp_path):
    item=instance(tmp_path);path=write(item,[event(item.instance_id)]*33)
    with pytest.raises(ValueError):service.read_scan_events(item.state,item.instance_id)
    path.write_bytes(b' '*32769)
    with pytest.raises(ValueError):service.read_scan_events(item.state,item.instance_id)
    path.unlink()
    try:path.symlink_to(tmp_path/'private')
    except OSError:pytest.skip('symlink requires platform permission')
    with pytest.raises(ValueError):service.read_scan_events(item.state,item.instance_id)


def test_instance_environment_is_random_and_raw_streams_remain_discarded(tmp_path,monkeypatch):
    launched=[]
    def launch(*args,**kwargs):
        launched.append(kwargs)
        return SimpleNamespace(poll=lambda:None)
    monkeypatch.setattr(service.subprocess,'Popen',launch)
    pool=service.Pool(tmp_path,'unused',2)
    first=pool.acquire('private-owner-one','qr');second=pool.acquire('private-owner-two','qr')
    assert first.instance_id!=second.instance_id
    assert [data['env']['XHS_SCAN_INSTANCE_ID'] for data in launched]==[first.instance_id,second.instance_id]
    assert all(data['stdout']==service.subprocess.DEVNULL and data['stderr']==service.subprocess.DEVNULL for data in launched)


def test_diagnostic_failure_reported_once_then_recovers(tmp_path,caplog):
    caplog.set_level(logging.INFO);item=instance(tmp_path);pool=service.Pool(tmp_path,'unused',1)
    bad=event(item.instance_id);bad['code']='secret-cookie-url'
    write(item,[bad]);pool.collect_events('owner',item);pool.collect_events('owner',item)
    assert len(caplog.records)==1 and item.diagnostic_failed
    write(item,[event(item.instance_id)]);pool.collect_events('owner',item)
    assert not item.diagnostic_failed and logs(caplog)[0]['stage']=='waiting'
