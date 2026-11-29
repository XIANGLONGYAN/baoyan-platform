import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('xhs_ops_diagnostics', ROOT/'tools/diagnostics/xhs_sessions.py')
diagnostics = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diagnostics)


def fixture(monkeypatch,tmp_path,*,worker_socket=None,deny_environment=False,deny_socket=False):
    socket=tmp_path/'personal.sock';socket.touch()
    personal=tmp_path/'personal.env';personal.write_text('MUST_NOT_READ_SECRET')
    monkeypatch.setattr(diagnostics,'SOCKET',socket)
    monkeypatch.setattr(diagnostics,'PERSONAL_ENV',personal)
    # Represent a socket without opening it or provisioning a collector.
    monkeypatch.setattr(diagnostics.stat,'S_ISSOCK',lambda mode:True)
    calls=[];read_paths=[]
    def run(args,**kwargs):
        calls.append(args)
        if args[:2]==['systemctl','show']:
            pid='11' if args[2]=='yanluai-web' else '12' if args[2]=='yanluai-worker' else '13'
            return SimpleNamespace(returncode=0,stdout=f'MainPID={pid}\nUser=yanluai\nActiveState=active\nUnitFileState=enabled\n')
        assert args[:5]==['runuser','-u','yanluai','--','test'] and args[5]=='-w'
        return SimpleNamespace(returncode=int(deny_socket),stderr='')
    def read(path):
        read_paths.append(path.as_posix())
        assert path.as_posix() in ('/proc/11/environ','/proc/12/environ')
        if deny_environment and path.as_posix()=='/proc/12/environ':raise PermissionError()
        value=str(socket) if path.as_posix()=='/proc/11/environ' or worker_socket is None else worker_socket
        return b'AUTH_TOKEN=DO_NOT_PRINT_TOKEN\0COOKIE=DO_NOT_PRINT_COOKIE\0XHS_SESSION_SOCKET='+value.encode()+b'\0'
    monkeypatch.setattr(diagnostics.subprocess,'run',run)
    monkeypatch.setattr(Path,'read_bytes',read)
    return socket,calls,read_paths


def test_diagnostic_checks_live_routing_without_secrets_or_collector_calls(monkeypatch,tmp_path,capsys):
    socket,calls,read_paths=fixture(monkeypatch,tmp_path)
    monkeypatch.setattr(diagnostics.os,'geteuid',lambda:0,raising=False)
    assert diagnostics.main()==0
    text=capsys.readouterr().out;result=json.loads(text)
    assert all(type(value) is bool for value in result.values())
    assert result['web_expected_socket_loaded'] and result['worker_expected_socket_loaded']
    assert result['web_worker_same_nonempty_socket'] and result['personal_running'] and result['personal_enabled_on_boot']
    assert result['socket_present'] and result['web_socket_permission'] and result['worker_socket_permission']
    assert str(socket) not in text and 'DO_NOT_PRINT' not in text and 'yanluai' not in text
    assert read_paths==['/proc/11/environ','/proc/12/environ']
    assert len(calls)==5  # systemctl metadata and permission checks only.


@pytest.mark.parametrize('worker_socket',['','/different/socket'])
def test_missing_or_different_loaded_socket_is_not_consistent(monkeypatch,tmp_path,worker_socket):
    fixture(monkeypatch,tmp_path,worker_socket=worker_socket)
    result=diagnostics.collect()
    assert result['web_environment_inspected'] and result['worker_environment_inspected']
    assert not result['worker_expected_socket_loaded'] and not result['web_worker_same_nonempty_socket']
    assert result['worker_personal_socket_loaded']==bool(worker_socket)


def test_unreadable_environment_is_distinct_from_proven_absence(monkeypatch,tmp_path):
    fixture(monkeypatch,tmp_path,deny_environment=True,deny_socket=True)
    result=diagnostics.collect()
    assert not result['worker_environment_inspected']
    assert not result['worker_personal_socket_loaded'] and not result['web_worker_same_nonempty_socket']
    assert not result['worker_socket_permission']
    assert result['worker_socket_permission_inspected']


def test_unprivileged_diagnostic_emits_only_denial_booleans(monkeypatch,capsys):
    monkeypatch.setattr(diagnostics.os,'geteuid',lambda:1000,raising=False)
    monkeypatch.setattr(diagnostics,'collect',lambda:pytest.fail('Must not inspect another service without operator access'))
    assert diagnostics.main()==1
    assert json.loads(capsys.readouterr().out)==dict(read_only=True,authorized_operator=False)


def test_absent_socket_and_config_are_reported_without_opening_them(monkeypatch,tmp_path):
    socket,_,_=fixture(monkeypatch,tmp_path)
    socket.unlink();diagnostics.PERSONAL_ENV.unlink()
    result=diagnostics.collect()
    assert not result['socket_present'] and result['socket_metadata_inspected']
    assert not result['personal_config_file_present'] and result['personal_config_metadata_inspected']


def test_service_inspection_failure_does_not_claim_routing_is_enabled(monkeypatch):
    def unavailable(*args,**kwargs):raise OSError('synthetic failure without credentials')
    monkeypatch.setattr(diagnostics.subprocess,'run',unavailable)
    monkeypatch.setattr(Path,'read_bytes',lambda path:pytest.fail('No process environment read without a running service'))
    result=diagnostics.collect()
    assert not result['web_service_inspected'] and not result['worker_service_inspected']
    assert not result['personal_running'] and not result['web_worker_same_nonempty_socket']
    assert all(type(value) is bool for value in result.values())


def test_permission_command_failure_is_not_reported_as_proven_denial(monkeypatch,tmp_path):
    fixture(monkeypatch,tmp_path)
    run=diagnostics.subprocess.run
    def failed_permission(args,**kwargs):
        if args[0]=='runuser':return SimpleNamespace(returncode=1,stderr='Synthetic operator access failure')
        return run(args,**kwargs)
    monkeypatch.setattr(diagnostics.subprocess,'run',failed_permission)
    result=diagnostics.collect()
    assert result['web_environment_inspected']
    assert not result['web_socket_permission'] and not result['web_socket_permission_inspected']
