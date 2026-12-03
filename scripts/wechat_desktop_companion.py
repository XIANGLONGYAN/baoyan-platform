"""Metadata-only companion with conservative WeChatAppEx UIA tab ownership.
Real UI driver follows an observed AX contract; dedicated device validation is
still required. Default invocation defers without touching any window.
"""
from __future__ import annotations
import argparse
import base64
from contextlib import contextmanager, closing
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
import importlib
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
import tempfile
import sqlite3
from typing import Protocol
from urllib.parse import urlsplit, parse_qs, urlencode, unquote
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

CHINA = timezone(timedelta(hours=8))
KEYS = ('__biz', 'mid', 'idx', 'sn')

class Deferred(Exception): pass

@dataclass(frozen=True)
class Profile:
    process: str
    automation_id: str
    control_type: str
    value: str
    account_name: str

@dataclass(frozen=True)
class Card:
    handle: str
    title: str
    pinned: bool = False

@dataclass(frozen=True)
class Article:
    token: str  # opaque handle to ONLY the newly opened article window/tab
    url: str
    title: str  # header activity-name only, never document/body text
    publisher: str  # header js_name only
    published_at: int | None = None  # explicit header time only, never discovery time

class UIDriver(Protocol):
    def busy(self) -> bool: ...
    def profile(self) -> Profile | None: ...
    def cards(self, limit: int) -> list[Card]: ...
    def open_article(self, card: Card) -> Article: ...
    def close_article(self, token: str) -> bool: ...

class UnvalidatedDriver:
    """Intentionally does not import pywinauto or inspect a machine."""
    def busy(self): return True

def uia_controls(root, method, *, control_type=None, auto_id=None):
    """pywinauto 0.6.9 children/descendants do not accept auto_id conditions."""
    filters = {'control_type':control_type} if control_type else {}
    values = getattr(root, method)(**filters)
    if auto_id is None: return values
    return [value for value in values if value.element_info.automation_id == auto_id]


def header_published_at(value):
    """Parse an explicit China-time header; relative/date-only labels stay unknown.

    A minute-only timestamp is its lower bound, so it cannot prove publication
    after a baseline inside that same minute. Never substitute the current time.
    """
    if not isinstance(value, str) or len(value) > 64:
        return None
    match = None
    for date in (r'(\d{4})年(\d{1,2})月(\d{1,2})日', r'(\d{4})-(\d{1,2})-(\d{1,2})'):
        match = re.fullmatch(r'\s*' + date + r'\s+(\d{1,2}):(\d{2})(?::(\d{2}))?\s*', value)
        if match:
            break
    if not match:
        return None
    try:
        year, month, day, hour, minute, second = (int(v or 0) for v in match.groups())
        return int(datetime(year, month, day, hour, minute, second, tzinfo=CHINA).timestamp())
    except ValueError:
        return None

def document_published_at(doc):
    """Read the named publication header, including its UIA text children."""
    headers = [node for node in uia_controls(doc, 'descendants', auto_id='publish_time')
               if node.is_visible()]
    if len(headers) != 1:
        return None
    header = headers[0]
    names = [header.element_info.name]
    if header.element_info.control_type != 'Text':
        names.extend(child.element_info.name for child in
                     uia_controls(header, 'children', control_type='Text') if child.is_visible())
    times = {value for name in names if (value := header_published_at(name)) is not None}
    return times.pop() if len(times) == 1 else None


def client_screen_bounds(window):
    """True client area via WinAPI; UIAWrapper has no client_rect method."""
    import ctypes
    from ctypes import wintypes
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user.GetClientRect.restype = wintypes.BOOL
    user.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user.ClientToScreen.restype = wintypes.BOOL
    rectangle = wintypes.RECT()
    if not user.GetClientRect(window.handle, ctypes.byref(rectangle)): raise Deferred('client_area_unknown')
    first = wintypes.POINT(rectangle.left, rectangle.top)
    last = wintypes.POINT(rectangle.right, rectangle.bottom)
    if not user.ClientToScreen(window.handle, ctypes.byref(first)) or not user.ClientToScreen(window.handle, ctypes.byref(last)):
        raise Deferred('client_area_unknown')
    return first.x, first.y, last.x, last.y

def legacy_document_value(doc):
    # UIAWrapper exposes no iface_legacy_iaccessible property in 0.6.9.
    # Request only CurrentValue, never legacy_properties()'s full property dump.
    from pywinauto.uia_defines import get_elem_interface
    return get_elem_interface(doc.element_info.element, 'LegacyIAccessible').CurrentValue

class PywinautoDriver:
    """Read only bound profile/card headers and article URL/header fields."""
    def __init__(self, config):
        self.config = config
        self.document = None
        self.window = None
        self.card_controls = {}
        self._desktop = None
        self._owned = {}
        self._own_input = None
    def desktop(self):
        if self._desktop is None:
            if sys.platform != 'win32': raise Deferred('windows_required')
            from pywinauto import Desktop  # optional, lazy
            self._desktop = Desktop(backend='uia')
        return self._desktop
    @staticmethod
    def process_name(pid):
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle: return ''
        try:
            size = wintypes.DWORD(32768); buffer = ctypes.create_unicode_buffer(size.value)
            if not kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)): return ''
            return Path(buffer.value).name
        finally: kernel.CloseHandle(handle)
    def input_clock(self):
        import ctypes
        from ctypes import wintypes
        class LastInput(ctypes.Structure):
            _fields_ = [('cbSize', wintypes.UINT), ('dwTime', wintypes.DWORD)]
        last = LastInput(); last.cbSize = ctypes.sizeof(last)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last)): raise Deferred('input_unknown')
        idle = (ctypes.windll.kernel32.GetTickCount() - last.dwTime) & 0xffffffff
        return last.dwTime, idle
    def busy(self):
        tick, idle = self.input_clock()
        return idle < 10000 and tick != self._own_input
    def foreground(self):
        import ctypes
        from ctypes import wintypes
        function = ctypes.windll.user32.GetForegroundWindow
        function.restype = wintypes.HWND
        return function()
    @staticmethod
    def document_value(doc):
        try: value = doc.iface_value.CurrentValue
        except Exception:
            try: value = legacy_document_value(doc)
            except Exception: raise Deferred('document_value_unavailable') from None
        if not isinstance(value,str) or len(value)>32768: raise Deferred('document_value_invalid')
        return value
    def click_scope(self, control, *, card=False):
        try:
            if not control.is_visible() or not control.is_enabled(): return False
            rect = control.rectangle()
            if rect.right <= rect.left or rect.bottom <= rect.top: return False
            x, y = (rect.left+rect.right)//2, (rect.top+rect.bottom)//2
            left, top, right, bottom = client_screen_bounds(self.window)
            if not (left <= x < right and top <= y < bottom): return False
            if card:
                content = self.document.rectangle()
                if not (content.left <= x < content.right and content.top <= y < content.bottom): return False
            return True
        except Exception: return False
    def click(self, control):
        if not self.click_scope(control): raise Deferred('click_out_of_scope')
        if self.busy() or self.foreground() != self.window.handle: raise Deferred('user_busy')
        control.click_input()
        self._own_input = self.input_clock()[0]
    def profile(self):
        handle = self.foreground()
        if not handle: raise Deferred('foreground_missing')
        try: window = self.desktop().window(handle=handle).wrapper_object()
        except Exception: raise Deferred('foreground_window_unavailable') from None
        # Do not enumerate other windows or inspect any non-WeChat document.
        if self.process_name(window.element_info.process_id) != 'WeChatAppEx.exe':
            raise Deferred('foreground_process_mismatch')
        if not window.is_visible(): raise Deferred('foreground_window_hidden')
        matches = []
        for doc in uia_controls(window, 'descendants', control_type='Document', auto_id='RootWebArea'):
            if not doc.is_visible(): continue
            try: value = self.document_value(doc)
            except Deferred: continue
            parsed = urlsplit(value)
            if (parsed.scheme == 'weixin' and parsed.netloc == 'resourceid'
                and parsed.path == '/SubscriptionProfile/profile.html'
                and parse_qs(parsed.query).get('userName') == [self.config['profile_username']]
                and doc.element_info.name == self.config['account_name']):
                matches.append((window, doc, value))
        if len(matches) != 1: return None
        window, doc, value = matches[0]
        if self.foreground() != window.handle: raise Deferred('foreground_mismatch')
        tabs = [item for item in doc.descendants(control_type='Hyperlink')
                if item.element_info.name == '文章' and item.is_visible()]
        selected = None
        if len(tabs) == 1:
            try: selected = bool(tabs[0].is_selected())
            except Exception: pass  # SelectionItemPattern may not be exposed.
        if selected is False: raise Deferred('article_tab_not_selected')
        if selected is None:
            # The operator explicitly confirms this bound profile's article tab;
            # no guessed click into an unverified mixed “全部” view.
            try:
                confirmed = datetime.fromisoformat(self.config['article_tab_confirmed_at'])
                if confirmed.tzinfo is None: raise ValueError
            except (KeyError, TypeError, ValueError): raise Deferred('article_tab_unconfirmed') from None
        self.window, self.document = window, doc
        return Profile('WeChatAppEx.exe', 'RootWebArea', 'Document', value, doc.element_info.name)
    def cards(self, limit=10):
        if self.document is None: raise Deferred('profile_missing')
        apps = uia_controls(self.document, 'descendants', control_type='Group', auto_id='app')
        if len(apps) != 1: raise Deferred('card_container_unknown')
        result = []; ordinary = False; self.card_controls = {}
        for child in apps[0].children():
            if child.element_info.control_type == 'Text':
                label = child.element_info.name
                if label == '置顶': ordinary = False
                elif re.fullmatch(r'今天|昨天|星期[一二三四五六日天]|周[一二三四五六日天]|\d{1,2}月\d{1,2}日|\d{4}年\d{1,2}月\d{1,2}日', label): ordinary = True
                continue
            if not ordinary or child.element_info.control_type != 'Group': continue
            if not self.click_scope(child, card=True): continue
            # Immediate text header only; do not traverse body descendants.
            texts = child.children(control_type='Text')
            if not texts: continue
            title = texts[0].element_info.name.strip()
            if not title or title.startswith('阅读'): continue
            key = str(len(result)); self.card_controls[key] = child
            result.append(Card(key, title))
            if len(result) >= min(limit, 10): break
        return result
    @staticmethod
    def runtime(control):
        value = control.element_info.runtime_id
        if not value: raise Deferred('runtime_missing')
        return tuple(value)
    @staticmethod
    def active_close(container):
        buttons = container.children(control_type='Button')
        more = [b for b in buttons if b.element_info.name == '更多']
        close = [b for b in buttons if b.element_info.name == '关闭']
        return close[0] if len(more) == len(close) == 1 else None
    def tabs(self):
        views = uia_controls(self.window, 'descendants', control_type='Pane', auto_id='view_22')
        if len(views) != 1: raise Deferred('tabs_unknown')
        candidates = []
        for parent in views[0].children(control_type='Pane'):
            children = parent.children(control_type='Pane')
            if children and sum(self.active_close(item) is not None for item in children) == 1:
                mapping = {self.runtime(item): item for item in children}
                if len(mapping) != len(children): raise Deferred('runtime_duplicate')
                candidates.append(mapping)
        if len(candidates) != 1: raise Deferred('tabs_unknown')
        return candidates[0]
    def article_header(self, title):
        matches = []
        for doc in uia_controls(self.window, 'descendants', control_type='Document', auto_id='RootWebArea'):
            if not doc.is_visible(): continue
            try: value = self.document_value(doc)
            except Deferred: continue
            parsed = urlsplit(value)
            if parsed.scheme != 'https' or parsed.netloc != 'mp.weixin.qq.com' or parsed.path != '/s': continue
            headings = uia_controls(doc, 'descendants', control_type='Text', auto_id='activity-name')
            publishers = uia_controls(doc, 'descendants', control_type='Button', auto_id='js_name')
            if len(headings) != 1 or len(publishers) != 1: continue
            if headings[0].element_info.name.strip() != title.strip(): continue
            published = document_published_at(doc)
            article = Article('', value, headings[0].element_info.name, publishers[0].element_info.name, published)
            canonical_metadata(article, self.config['expected_biz'])
            if article.publisher.strip() == self.config['account_name']: matches.append(article)
        if len(matches) != 1: raise Deferred('article_document_unknown')
        return matches[0]
    def open_article(self, card):
        exact_profile(self, self.config)
        if card.handle not in self.card_controls: raise Deferred('card_stale')
        before = self.tabs()
        control = self.card_controls[card.handle]
        # Immediate title reread avoids clicking a recycled card control.
        texts = control.children(control_type='Text')
        if not texts or texts[0].element_info.name.strip() != card.title.strip(): raise Deferred('card_stale')
        if not self.click_scope(control, card=True): raise Deferred('card_not_visible')
        self.click(control)
        deadline = time.monotonic() + 8
        while True:
            after = self.tabs()
            added = set(after) - set(before)
            if len(added) == 1 and set(before) < set(after):
                identity = next(iter(added)); close = self.active_close(after[identity])
                if close is None: raise Deferred('new_tab_inactive')
                try: article = self.article_header(card.title)
                except Deferred:
                    if time.monotonic() >= deadline: raise
                else:
                    token = str(identity)
                    self._owned[token] = (identity, set(before))
                    return Article(token, article.url, article.title, article.publisher, article.published_at)
            elif set(after) != set(before): raise Deferred('new_tab_ambiguous')
            if time.monotonic() >= deadline: raise Deferred('new_tab_unknown')
            time.sleep(.2)
    def close_article(self, token):
        if token not in self._owned: return False
        identity, before = self._owned[token]
        current = self.tabs()
        if set(current) != before | {identity}: return False
        close = self.active_close(current[identity])
        if close is None: return False
        self.click(close)  # exact newly created tab child, never global Window close
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if set(self.tabs()) == before:
                try: exact_profile(self, self.config)
                except Deferred: pass
                else:
                    del self._owned[token]
                    return True
            time.sleep(.2)
        return False

def pywinauto_driver(config): return PywinautoDriver(config)

def canonical_metadata(article: Article, expected_biz: str):
    p = urlsplit(article.url)
    if p.scheme != 'https' or p.netloc != 'mp.weixin.qq.com' or p.path != '/s':
        raise Deferred('article_scope')
    fields = {}
    for pair in p.query.split('&'):
        key, separator, value = pair.partition('=')
        key, value = unquote(key), unquote(value)
        if key not in KEYS: continue
        if not separator or key in fields: raise Deferred('article_identity')
        fields[key] = value
    if set(fields) != set(KEYS): raise Deferred('article_identity')
    if fields['__biz'] != expected_biz: raise Deferred('publisher_mismatch')
    if not re.fullmatch(r'\d{1,20}', fields['mid']) or not re.fullmatch(r'\d{1,4}', fields['idx']) or not re.fullmatch(r'[a-fA-F0-9]{32}', fields['sn']):
        raise Deferred('article_identity')
    title = article.title.strip()
    if not title or len(title) > 500: raise Deferred('article_header')
    url = 'https://mp.weixin.qq.com/s?' + urlencode(fields)
    # Keep identity compatible with backend; title and sn are not identities.
    identity = json.dumps([fields['__biz'], fields['mid'], fields['idx']])
    metadata = {'title': title, 'url': url}
    if article.published_at is not None:
        if type(article.published_at) is not int or article.published_at < 0:
            raise Deferred('article_time_invalid')
        metadata['published_at'] = article.published_at
    return identity, metadata

def canonical_origin(value):
    p = urlsplit(value)
    if p.scheme != 'http' or p.hostname not in ('127.0.0.1', 'localhost', '::1') or p.username or p.password or p.path not in ('', '/') or p.query or p.fragment:
        raise Deferred('origin_invalid')
    try: port = p.port if p.port is not None else 80
    except ValueError: raise Deferred('origin_invalid') from None
    host = '['+p.hostname+']' if p.hostname == '::1' else p.hostname
    return f'{p.scheme}://{host}:{port}'

def validate_config(config, *, register=False):
    canonical_origin(config['workbench_origin'])
    if not (register and not config.get('boundfollow_id')) and not re.fullmatch(r'[a-f0-9]{32}', config.get('boundfollow_id','')): raise Deferred('follow_invalid')
    if not re.fullmatch(r'gh_[0-9a-f]{12}', config['profile_username']): raise Deferred('profile_invalid')
    if not config.get('expected_biz') or not config.get('owner_id') or not config.get('account_name'):
        raise Deferred('binding_missing')
    try:
        if not re.fullmatch(r'\d{1,32}', base64.b64decode(config['expected_biz'], validate=True).decode('ascii')):
            raise ValueError
    except (ValueError, UnicodeError): raise Deferred('biz_invalid') from None
    return config

def exact_profile(driver, config):
    if driver.busy(): raise Deferred('user_busy')
    p = driver.profile()
    if p is None: raise Deferred('window_missing')
    value = urlsplit(p.value)
    users = parse_qs(value.query).get('userName', [])
    if (p.process != 'WeChatAppEx.exe' or p.automation_id != 'RootWebArea'
        or p.control_type != 'Document' or p.account_name != config['account_name']
        or value.scheme != 'weixin' or value.netloc != 'resourceid'
        or value.path != '/SubscriptionProfile/profile.html'
        or users != [config['profile_username']]):
        raise Deferred('profile_mismatch')

def capture(driver, config):
    exact_profile(driver, config)
    batch = {}; count = 0
    for card in driver.cards(limit=10):
        if card.pinned: continue
        if count >= 10: break
        exact_profile(driver, config)
        article = driver.open_article(card)
        if not article.token: raise Deferred('new_window_unknown')
        try:
            if article.title.strip() != card.title.strip() or article.publisher.strip() != config['account_name']:
                raise Deferred('article_header_mismatch')
            key, metadata = canonical_metadata(article, config['expected_biz'])
            batch[key] = metadata
        finally:
            if not driver.close_article(article.token): raise Deferred('restore_failed')
        exact_profile(driver, config)
        count += 1
    if not batch: raise Deferred('no_articles')
    return batch

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs): raise Deferred('http_redirect')

class Workbench:
    def __init__(self, config):
        self.config = config
        # Private file schema is {owner_id, cookie}; never a password, never logged.
        auth = json.loads(Path(config['login_file']).read_text(encoding='utf-8'))
        if auth.get('owner_id') != config['owner_id']: raise Deferred('owner_mismatch')
        self.cookie = auth['cookie']
    def request(self, path, payload=None):
        c = self.config
        encoded = json.dumps(payload).encode() if payload is not None else None
        request = Request(c['workbench_origin'].rstrip('/')+'/web-api'+path, data=encoded,
            headers={'Content-Type':'application/json', 'Cookie':self.cookie, 'Origin':c['workbench_origin'].rstrip('/'),
                'X-Workspace-Client':'web', 'X-Workspace-User':c['owner_id']})
        opener = build_opener(ProxyHandler({}), NoRedirect())
        with opener.open(request, timeout=20) as response: return json.load(response)
    def verify_owner(self):
        if self.request('/auth/me').get('id') != self.config['owner_id']: raise Deferred('owner_mismatch')
    def submit(self, articles):
        receipt = self.request('/information-search/wechat-desktop-links', {'follow_id': self.config['boundfollow_id'], 'articles': articles})
        if not isinstance(receipt.get('baseline_established'), bool): raise Deferred('receipt_invalid')
        return receipt
    def register(self, articles):
        receipt = self.request('/information-search/wechat-desktop-sources', {
            'profile_id':self.config['profile_username'], 'publisher_name':self.config['account_name'],
            'enable':True, 'articles':articles})
        if not re.fullmatch(r'[a-f0-9]{32}',receipt.get('id','')) or not isinstance(receipt.get('baseline_established'),bool): raise Deferred('receipt_invalid')
        return receipt

def load_ledger(path, config):
    origin = canonical_origin(config['workbench_origin'])
    binding = [config.get(k) for k in ('owner_id','boundfollow_id','profile_username','expected_biz')]
    if path.exists():
        ledger = json.loads(path.read_text(encoding='utf-8'))
        # An identical owner/follow may exist in a copied database on another
        # loopback port. Do not transfer baseline or completed-day assumptions.
        if ledger.get('origin') != origin:
            raise Deferred('ledger_origin_mismatch')
        if ledger['binding'] != binding:
            # Registration may commit remotely/config locally before a crash
            # writes its ledger. Only promote an empty, not-yet-bound ledger.
            previous = ledger['binding']
            if (previous[1] is None and binding[1] and not ledger['baseline'] and not ledger['seen']
                and [previous[i] for i in (0,2,3)] == [binding[i] for i in (0,2,3)]):
                ledger['binding'] = binding
            else: raise Deferred('ledger_binding_mismatch')
        return ledger
    return {'origin':origin, 'binding':binding, 'completed_day':None, 'seen':[], 'baseline':False}

def atomic_migration_write(path, data):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name+'.migration-', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data); stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists(): temporary.unlink()

def atomic_migration_backup(path, data):
    """Publish only complete bytes, without replacing any existing backup."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name+'.migration-backup-', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data); stream.flush(); os.fsync(stream.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            if path.read_bytes() != data:
                raise Deferred('migration_backup_conflict') from None
    finally:
        if temporary is not None and temporary.exists(): temporary.unlink()


def snapshot_evidence(path, expected_hash, binding):
    """Read an explicit hash-bound SQLite backup without writing to it."""
    def verify_clean():
        if any(Path(str(path)+suffix).exists() for suffix in ('-wal','-shm','-journal')):
            raise Deferred('migration_snapshot_dirty')
        data = path.read_bytes()
        # A standalone backup must use rollback-journal format; accepting a WAL
        # header could silently omit uncheckpointed history copied separately.
        if data[:16] != b'SQLite format 3\x00' or data[18:20] != b'\x01\x01':
            raise Deferred('migration_snapshot_dirty')
        if hashlib.sha256(data).hexdigest() != expected_hash:
            raise Deferred('migration_snapshot_mismatch')
    verify_clean()
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1', uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA query_only=ON')
        owner, follow, profile, biz = binding
        account = db.execute('SELECT 1 FROM follows WHERE id=? AND owner=? AND platform=? AND target=?',
                             (follow,owner,'wechat','biz:'+biz)).fetchone()
        native = db.execute('SELECT 1 FROM wechat_desktop_profiles WHERE owner=? AND profile_id=? AND biz=?',
                            (owner,profile,biz)).fetchone()
        baseline = db.execute('SELECT 1 FROM wechat_desktop_baselines WHERE owner=? AND follow_id=?',
                              (owner,follow)).fetchone()
        if account is None or native is None or baseline is None:
            raise Deferred('migration_snapshot_binding_mismatch')
        evidence = [dict(row) for row in db.execute('SELECT title,url FROM follow_evidence WHERE follow_id=?',(follow,))]
    verify_clean()
    return evidence


def migrate_legacy_ledger(config, path, proof_path, backup, transport=None, snapshot=None):
    """Explicit read-only-server migration; receipt must predate this operation.

    Caller must supply a trusted, previously retained receipt; matching fields
    alone do not authenticate its origin. Current owner/publisher are rechecked.
    A hash-bound read-only snapshot supplies history beyond the API preview.
    """
    validate_config(config)
    origin = canonical_origin(config['workbench_origin'])
    binding = [config[k] for k in ('owner_id','boundfollow_id','profile_username','expected_biz')]
    if path.resolve() in (backup.resolve(), proof_path.resolve()) or backup.resolve()==proof_path.resolve():
        raise Deferred('migration_path_conflict')
    if snapshot is not None and snapshot.resolve() in (path.resolve(), backup.resolve(), proof_path.resolve()):
        raise Deferred('migration_path_conflict')
    with exclusive(path):
        original = path.read_bytes(); ledger = json.loads(original)
        proof_bytes = proof_path.read_bytes(); proof = json.loads(proof_bytes)
        if ledger.get('binding') != binding: raise Deferred('ledger_binding_mismatch')
        request, response = proof.get('request',{}), proof.get('response',{})
        if (canonical_origin(request.get('origin','')) != origin
            or [request.get(k) for k in ('owner_id','follow_id','profile_id','biz')] != binding
            or response.get('id') != binding[1] or response.get('baseline_established') is not True
            or response.get('provenance') != 'desktop_user_metadata' or response.get('inbox_added') != 0):
            raise Deferred('migration_proof_mismatch')
        seen = ledger.get('seen')
        if ledger.get('baseline') is not True or not isinstance(seen,list) or not len(seen) or len(set(seen)) != len(seen):
            raise Deferred('migration_evidence_unverifiable')
        client = transport if transport is not None else Workbench(config)
        client.verify_owner()
        follows = client.request('/information-search/follows').get('follows',[])
        matched = [row for row in follows if row.get('id')==binding[1] and row.get('platform')=='wechat']
        accounts = [row for row in client.request('/information-search/wechat-accounts') if row.get('id')==binding[1]]
        if len(matched)!=1 or len(accounts)!=1 or accounts[0].get('target') != 'biz:'+binding[3]:
            raise Deferred('migration_follow_mismatch')
        evidence = (snapshot_evidence(snapshot,proof.get('snapshot_sha256'),binding)
                    if snapshot is not None else matched[0].get('evidence',[]))
        keys=set()
        for row in evidence:
            key,_=canonical_metadata(Article('',row['url'],row['title'],''),binding[3])
            keys.add(key)
        if not set(seen).issubset(keys) or (snapshot is None and keys != set(seen)):
            raise Deferred('migration_evidence_mismatch')
        digest = hashlib.sha256(original).hexdigest()
        proof_digest = hashlib.sha256(proof_bytes).hexdigest()
        if 'origin' in ledger:
            audit=ledger.get('origin_migration',{})
            if (ledger['origin'] != origin or audit.get('proof_sha256') != proof_digest
                or not backup.is_file() or hashlib.sha256(backup.read_bytes()).hexdigest() != audit.get('original_sha256')):
                raise Deferred('migration_existing_conflict')
            return False
        if 'origin_migration' in ledger: raise Deferred('migration_audit_conflict')
        if backup.exists():
            if backup.read_bytes()!=original: raise Deferred('migration_backup_conflict')
        else:
            atomic_migration_backup(backup, original)
        ledger['origin']=origin
        ledger['origin_migration']={'original_sha256':digest,'proof_sha256':proof_digest,
                                    'verified_evidence_count':len(keys),'method':'explicit-read-only-receipt-v1'}
        atomic_migration_write(path,json.dumps(ledger,ensure_ascii=False).encode('utf-8'))
        return True

def save_ledger(path, ledger):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(ledger, ensure_ascii=False), encoding='utf-8')
    os.replace(temporary, path)

@contextmanager
def exclusive(path):
    lock = path.with_suffix('.lock')
    path.parent.mkdir(parents=True, exist_ok=True)
    # OS file lock releases automatically on process termination; no stale PID lock.
    with lock.open('a+b') as stream:
        if stream.tell() == 0: stream.write(b'0'); stream.flush()
        stream.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError: raise Deferred('companion_busy') from None
        try: yield
        finally:
            stream.seek(0)
            if os.name == 'nt': msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else: fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

def due(now, ledger):
    local = now.astimezone(CHINA)
    return local.hour >= 12 and ledger['completed_day'] != local.date().isoformat()

def run_once(config, ledger_path, driver, transport=None, *, send=False, now=None, scheduled=False, register=False, config_path=None):
    validate_config(config, register=register)
    now = now or datetime.now(timezone.utc)
    with exclusive(ledger_path):
        ledger = load_ledger(ledger_path, config)
        if send and now.timestamp() < ledger.get('retry_after', 0): return 'cooldown', 0
        if scheduled and not due(now, ledger): return 'not_due', 0
        client = None
        if send:
            client = transport if transport is not None else Workbench(config)
            client.verify_owner()  # verify expected login before UI or registration
        batch = capture(driver, config)
        if not send: return 'dry_run', len(batch)
        # First captured batch is submitted atomically in full to establish baseline.
        # Subsequent batches also include already-seen items for server idempotence.
        try:
            if register and not config.get('boundfollow_id'):
                receipt = client.register(list(batch.values()))
                updated_config = {**config, 'boundfollow_id':receipt['id']}
                if config_path is not None: save_ledger(config_path,updated_config)
                config.update(updated_config)
                ledger['binding'][1] = receipt['id']
            else: client.submit(list(batch.values()))
        except Exception:
            ledger['retry_after'] = now.timestamp() + 300
            save_ledger(ledger_path, ledger)
            raise
        ledger['baseline'] = True
        ledger['seen'] = sorted(set(ledger['seen']) | set(batch))
        ledger['completed_day'] = now.astimezone(CHINA).date().isoformat()
        ledger['retry_after'] = 0
        save_ledger(ledger_path, ledger)
        return 'submitted', len(batch)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--ledger', type=Path, required=True)
    parser.add_argument('--driver', help='Trusted local module:factory; no validated real UI driver bundled')
    modes = parser.add_mutually_exclusive_group(); modes.add_argument('--once', action='store_true'); modes.add_argument('--watch', action='store_true')
    parser.add_argument('--send', action='store_true', help='Explicitly submit to loopback workbench; default dry-run')
    parser.add_argument('--register-source', action='store_true', help='Register captured initial batch and persist returned follow id; never resumes paused follows')
    parser.add_argument('--migrate-legacy-ledger', action='store_true', help='Explicit migration; GET proofs only, no UI or delivery')
    parser.add_argument('--migration-proof',type=Path)
    parser.add_argument('--ledger-backup',type=Path)
    parser.add_argument('--migration-snapshot',type=Path, help='Read-only SQLite backup, hash bound in proof')
    args = parser.parse_args()
    if args.send and not (args.once or args.watch): parser.error('--send requires --once or --watch')
    if args.migrate_legacy_ledger and (not args.migration_proof or not args.ledger_backup or args.send or args.watch or args.driver or args.register_source):
        parser.error('migration requires proof/backup and excludes delivery, driver and watch')
    try:
        config = validate_config(json.loads(args.config.read_text(encoding='utf-8')), register=args.register_source)
        if args.migrate_legacy_ledger:
            changed=migrate_legacy_ledger(config,args.ledger,args.migration_proof,args.ledger_backup,snapshot=args.migration_snapshot)
            print(f'migrated count={int(changed)}',flush=True)
            return 0
        if args.driver:
            module, factory = args.driver.split(':', 1)
            driver = getattr(importlib.import_module(module), factory)(config)
        else: driver = UnvalidatedDriver()
        while True:
            try:
                status, count = run_once(config, args.ledger, driver, send=args.send, scheduled=args.watch, register=args.register_source, config_path=args.config)
                print(f'{status} count={count} coverage=visible_subset newness=unverified', flush=True)
            except Exception as error:
                print(f'deferred error={type(error).__name__} count=0', flush=True)
                if not args.watch: return 1
            if not args.watch: break
            time.sleep(30)
    except Exception as error:
        print(f'deferred error={type(error).__name__} count=0', flush=True)
        return 1
    return 0

if __name__ == '__main__': sys.exit(main())
