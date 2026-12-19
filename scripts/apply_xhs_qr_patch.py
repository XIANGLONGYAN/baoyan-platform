#!/usr/bin/env python3
"""Apply the QR navigation overlay to the exact pinned upstream source."""
import hashlib
from pathlib import Path
import argparse

COMMIT = '3b352aa075d63cd5ebae546c9fe7d7d9b81fa7c9'
LOGIN_SHA256 = 'fef57955185e9770e75a0a84bc8cab0064e56122c05d8881b342f74b49800bd8'
REPLACEMENT = '''func (a *LoginAction) FetchQrcodeImage(ctx context.Context) (string, bool, error) {
	return a.fetchRegionalQrcode(ctx, "https://www.xiaohongshu.com/explore", "https://www.xiaohongshu.com/login", "rednote.com")
}
'''

CHECK_REPLACEMENT = '''func (a *LoginAction) CheckLoginStatus(ctx context.Context) (bool, error) {
	return a.checkRegionalLoginStatus(ctx, "https://www.xiaohongshu.com/explore", "https://www.xiaohongshu.com/login", "rednote.com")
}

'''


def patched_login(source):
    start = source.index(b'func (a *LoginAction) FetchQrcodeImage(')
    end = source.index(b'func (a *LoginAction) WaitForLogin(', start)
    result = source[:start] + REPLACEMENT.encode() + source[end:]
    start = result.index(b'func (a *LoginAction) CheckLoginStatus(')
    end = result.index(b'// CurrentUser ', start)
    result = result[:start] + CHECK_REPLACEMENT.encode() + result[end:]
    start = result.index(b'func (a *LoginAction) WaitForLogin(')
    return result[:start] + b'func (a *LoginAction) WaitForLogin(ctx context.Context) bool { return a.WaitForLoginResult(ctx) == "detected" }\n'


def patch_service(root, overlay):
    snapshot = (overlay/'service-original.go.txt').read_bytes()
    if hashlib.sha256(snapshot).hexdigest() != '8d9fbfd47bf8ca21af714151a0daa804e8ffbe3150e1d209327f3346f9622fb7':
        raise ValueError('Upstream service snapshot mismatch')
    start=snapshot.index(b'func (s *XiaohongshuService) waitScanInBackground(')
    end=snapshot.index(b'// PublishContent ',start)
    target=snapshot[:start]+(overlay/'wait_scan.go.txt').read_bytes()+snapshot[end:]
    entry = b'func (s *XiaohongshuService) CheckLoginStatus(ctx context.Context) (*LoginStatusResponse, error) {'
    # This status check owns the whole browser. A separate Page.close waits
    # for beforeunload and can stall the return of an already known state.
    opening = entry + b'\n\tb := newBrowser()\n\tdefer b.Close()\n\n\tpage := b.NewPage()\n\tdefer page.Close()'
    if target.count(opening) != 1:
        raise ValueError('Unsupported login status initialization')
    target = target.replace(opening, entry + b'''
	scanID := scanAtCheckStart()
	b, err := loginResource(newBrowser, browserStartFailed)
	if err != nil {
		emitScan(scanID, "checked", "error")
		return nil, err
	}
	defer b.Close()
	page, err := loginResource(b.NewPage, pageOpenFailed)
	if err != nil {
		emitScan(scanID, "checked", "error")
		return nil, err
	}''')
    target=target.replace(b'isLoggedIn, err := loginAction.CheckLoginStatus(ctx)', b'isLoggedIn, err := loginAction.CheckLoginStatus(ctx)\n\tif err != nil { emitScan(scanID, "checked", "error") } else if isLoggedIn { emitScan(scanID, "checked", "logged_in") } else { emitScan(scanID, "checked", "not_logged_in") }')
    path=root/'service.go'
    if path.read_bytes() not in (snapshot,target):raise ValueError('Unsupported upstream service source')
    path.write_bytes(target)
    for name in ('scan_events.go','scan_observe.go','scan_events_test.go','scan_browser_test.go'):
        expected=(overlay/name).read_bytes(); dest=root/name
        if dest.exists() and dest.read_bytes()!=expected:raise ValueError('Existing scan overlay differs')
        dest.write_bytes(expected)


def apply(root: Path):
    login = root / 'xiaohongshu/login.go'
    original = login.read_bytes()
    overlay = Path(__file__).with_name('xhs-patches')
    source = (overlay / 'login-original.go.txt').read_bytes()
    if hashlib.sha256(source).hexdigest() != LOGIN_SHA256:
        raise ValueError('Upstream snapshot checksum mismatch')
    target = patched_login(source)
    if original != source and original != target:
        raise ValueError('Unsupported upstream login source')
    for name in ('qr_navigation.go', 'qr_navigation_test.go'):
        dest = root / 'xiaohongshu' / name
        expected = (overlay / name).read_bytes()
        if dest.exists() and dest.read_bytes() != expected:
            raise ValueError('Existing QR overlay differs')
    integration = root / 'login_qrcode_integration_test.go'
    raw = integration.read_bytes()
    changed = raw.replace(b'TestLoginQrcodeClosesBrowserOnNavigationPanic', b'TestLoginQrcodeClosesBrowserOnNavigationError').replace(
        b'require.Panics(t, func() { NewXiaohongshuService().GetLoginQrcode(ctx) })',
        b'_, navigationErr := NewXiaohongshuService().GetLoginQrcode(ctx)\n\trequire.Error(t, navigationErr)')
    if hashlib.sha256(raw).hexdigest() != '0e9f1fed84d79e6553f7b33570f0a7ab5990132bdd77742cb2346fd74d28caed':
        source = (overlay / 'integration-original.go.txt').read_bytes()
        expected = source.replace(b'TestLoginQrcodeClosesBrowserOnNavigationPanic', b'TestLoginQrcodeClosesBrowserOnNavigationError').replace(
            b'require.Panics(t, func() { NewXiaohongshuService().GetLoginQrcode(ctx) })',
            b'_, navigationErr := NewXiaohongshuService().GetLoginQrcode(ctx)\n\trequire.Error(t, navigationErr)')
        if raw != expected:
            raise ValueError('Unsupported upstream integration test')
    patch_service(root, overlay)
    integration.write_bytes(changed)
    login.write_bytes(target)
    for name in ('qr_navigation.go', 'qr_navigation_test.go'):
        (root / 'xiaohongshu' / name).write_bytes((overlay / name).read_bytes())

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    apply(parser.parse_args().source)
