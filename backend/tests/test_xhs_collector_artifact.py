"""A reviewed artifact must replace the binary only after checksum validation."""
import hashlib
from pathlib import Path
import importlib.util
import subprocess
import sys
import pytest
from baoyan.modules.xiaohongshu.connector import service


@pytest.mark.parametrize('browser', ['', '/missing/chromium'])
def test_explicit_invalid_browser_fails_before_build(browser):
    script=Path(__file__).resolve().parents[2]/'scripts/build_xhs_collector.py'
    result=subprocess.run([sys.executable,str(script),'--browser',browser],capture_output=True,text=True)
    assert result.returncode==2
    assert '--browser requires an existing executable' in result.stderr


def test_install_artifact_preserves_old_on_failure_then_recovers(tmp_path, monkeypatch):
    binary = tmp_path/'bin/collector'
    binary.parent.mkdir(); binary.write_bytes(b'old')
    good = tmp_path/'artifact'; good.write_bytes(b'reviewed')
    asset = {'sha256':hashlib.sha256(b'reviewed').hexdigest()}
    monkeypatch.setattr(service, 'config', lambda: ({'tag':'v2.7.3+qr'},asset,binary))
    bad = tmp_path/'bad';bad.write_bytes(b'changed')
    with pytest.raises(RuntimeError, match='校验失败'): service.install(bad)
    assert binary.read_bytes()==b'old'
    with pytest.raises(RuntimeError, match='不会回退'): service.install()
    assert binary.read_bytes()==b'old'
    service.install(good)
    assert binary.read_bytes()==b'reviewed'
    service.install()  # Existing exact checksum remains installed; no old release download.
    assert binary.read_bytes()==b'reviewed'


def test_patch_is_complete_and_rejects_drift(tmp_path):
    root=Path(__file__).resolve().parents[2]
    spec=importlib.util.spec_from_file_location('xhs_qr_patch',root/'scripts/apply_xhs_qr_patch.py')
    patch=importlib.util.module_from_spec(spec);spec.loader.exec_module(patch)
    fixtures=root/'scripts/xhs-patches'
    (tmp_path/'xiaohongshu').mkdir()
    (tmp_path/'service.go').write_bytes((fixtures/'service-original.go.txt').read_bytes())
    login=tmp_path/'xiaohongshu/login.go'
    login.write_bytes((fixtures/'login-original.go.txt').read_bytes())
    (tmp_path/'login_qrcode_integration_test.go').write_bytes((fixtures/'integration-original.go.txt').read_bytes())
    patch.apply(tmp_path);first=login.read_bytes();patch.apply(tmp_path)
    assert login.read_bytes()==first
    # A check owns a private browser. Waiting on an individual tab first can
    # block forever on beforeunload even once the login decision has returned.
    service_source = (tmp_path/'service.go').read_bytes()
    status = service_source.split(b') CheckLoginStatus(', 1)[1].split(b') GetLoginQrcode(', 1)[0]
    assert status.count(b'defer b.Close()') == 1
    assert b'page.Close()' not in status
    assert b'require.Panics' not in (tmp_path/'login_qrcode_integration_test.go').read_bytes()
    login.write_bytes(first.replace(b'WaitForLogin',b'UnexpectedChange'))
    with pytest.raises(ValueError):patch.apply(tmp_path)
