"""Local unprivileged supervisor for the pinned Linux collector."""
import asyncio
import base64
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import os
import re
import stat
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import time

from .store import MAX_ACTIVE_TOTAL
from .connector.client import ConnectorError, XiaohongshuClient

logger = logging.getLogger(__name__)

MIN_QR_SCAN_SECONDS = 15

SCAN_CODES = {
    'waiting': {'wait_started'}, 'detected': {'login_observed'}, 'saving': {'save_started'}, 'saved': {'save_succeeded'},
    'save_failed': {'save_failed'}, 'detection_failed': {'detection_failed'},
    'timed_out': {'wait_timeout'}, 'replaced': {'replaced'},
    'checked': {'logged_in', 'not_logged_in', 'unknown', 'error'},
}


def read_scan_events(state, instance_id):
    """Only the bounded private schema crosses into the service journal."""
    directory = state / '.xhs-scan-events'
    path = directory / 'events.json'
    if directory.is_symlink() or path.is_symlink():
        raise ValueError('Unsafe diagnostic file')
    if os.name == 'posix' and stat.S_IMODE(directory.stat().st_mode) != 0o700:
        raise ValueError('Unsafe diagnostic directory')
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
    try:
        metadata = os.fstat(fd)
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_size > 32768
                or os.name == 'posix' and stat.S_IMODE(metadata.st_mode) != 0o600):
            raise ValueError('Invalid diagnostic size')
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            raw = stream.read(32769)
        if len(raw) > 32768:
            raise ValueError('Invalid diagnostic size')
        data = json.loads(raw)
    finally:
        os.close(fd)
    if (not isinstance(data, dict) or set(data) != {'version', 'events'} or type(data['version']) is not int
            or data['version'] != 1 or not isinstance(data['events'], list) or len(data['events']) > 32):
        raise ValueError('Invalid diagnostic schema')
    for event in data['events']:
        if not isinstance(event, dict) or set(event) != {'instance_id', 'scan_id', 'stage', 'timestamp', 'code'}:
            raise ValueError('Invalid diagnostic fields')
        if not all(isinstance(value, str) for value in event.values()):
            raise ValueError('Invalid diagnostic values')
        if (not re.fullmatch('[0-9a-f]{32}', event['instance_id'])
                or not re.fullmatch('[0-9a-f]{32}', event['scan_id'])
                or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z', event['timestamp'])
                or event['code'] not in SCAN_CODES.get(event['stage'], set())):
            raise ValueError('Invalid diagnostic enum')
    return [event for event in data['events'] if event['instance_id'] == instance_id]


class SessionDiagnostics:
    """Service-local correlation only; never serialize request or exception data."""
    def __init__(self):
        self.request_id = secrets.token_hex(8)
        self.started = time.monotonic()
        self.phase = 'request'
        self.correlation = {}

    def stage(self, phase):
        self.phase = phase
        self.report('started')

    def report(self, outcome, error=None):
        event = {'event': 'xhs_session', 'request_id': self.request_id,
                 'phase': self.phase, 'outcome': outcome,
                 'elapsed_ms': int((time.monotonic() - self.started) * 1000)}
        event.update(self.correlation)
        if error is not None:
            event['error_type'] = next((kind.__name__ for kind in (
                ConnectorError, TimeoutError, OSError, KeyError, ValueError, TypeError
            ) if isinstance(error, kind)), 'OtherError')
        # No exc_info: upstream errors can contain tokens, URLs and article bodies.
        logger.log(logging.WARNING if outcome == 'failed' else logging.INFO, json.dumps(event))


@dataclass
class Instance:
    process: subprocess.Popen
    port: int
    token: str
    state: Path
    leases: int = 0
    idle_since: float = 0
    qr_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    qr: dict = field(default_factory=dict)
    last_qr_digest: bytes | None = None
    status_only: bool = False
    instance_id: str = field(default_factory=lambda: secrets.token_hex(16))
    scan_id: str = ''
    seen_events: set = field(default_factory=set)
    known_scans: list = field(default_factory=list)
    diagnostic_failed: bool = False
    qr_issued_during: tuple[datetime, datetime] | None = None

    def discard_finished_qr(self, events):
        # A terminal scan closes the challenge. It never establishes login.
        if not self.qr or not self.qr_issued_during:
            return
        start, end = self.qr_issued_during
        waiting = next((event for event in reversed(events) if event['stage'] == 'waiting'), None)
        if not waiting:
            return
        try:
            observed = datetime.fromisoformat(waiting['timestamp'])
        except ValueError:
            return
        # The collector writes 'waiting' synchronously before returning the image.
        # Late results from previous scans must not retire a new image.
        if not start <= observed <= end:
            return
        if any(event['scan_id'] == waiting['scan_id'] and event['stage'] in {
            'replaced', 'timed_out', 'saved', 'save_failed', 'detection_failed'
        } for event in events):
            self.qr = {}
            self.qr_issued_during = None

    async def get_qr(self, replace_qr=None, *, diagnostic=None):
        if diagnostic:
            diagnostic.stage('qr_lock')
        async with self.qr_lock:
            if (self.qr.get("expires_at", 0) - time.time() >= MIN_QR_SCAN_SECONDS
                    and self.qr["qr_id"] != replace_qr):
                if diagnostic:
                    diagnostic.stage('qr_cache')
                return self.qr
            # Issuing a replacement can invalidate the previous challenge even if the reply is lost.
            self.qr = {}
            issued_at = datetime.now(timezone.utc)
            started = int(time.time())
            async with asyncio.timeout(25):
                if diagnostic:
                    diagnostic.stage('mcp_connect')
                async with XiaohongshuClient(f"http://127.0.0.1:{self.port}/mcp", token=self.token) as client:
                    if diagnostic:
                        diagnostic.stage('qr_fetch')
                    image, deadline = await client.local_login_qr_challenge()
            if diagnostic:
                diagnostic.stage('qr_encode')
            if image:
                digest = hashlib.sha256(image).digest()
                now = time.time()
                expires_at = min(deadline, int(now) + 230) if deadline is not None else started + 60
                if expires_at - now < MIN_QR_SCAN_SECONDS or digest == self.last_qr_digest:
                    raise ConnectorError("LOGIN_QR_STALE", "采集器未返回新的有效二维码。")
                self.last_qr_digest = digest
                self.qr_issued_during = (issued_at, datetime.now(timezone.utc))
                self.qr = {"qr_id": secrets.token_hex(16), "image": base64.b64encode(image).decode(), "expires_at": expires_at}
            return self.qr


class Pool:
    def __init__(self, root, binary, limit):
        self.root = root
        self.binary = binary
        self.limit = limit
        self.instances = {}
        self.diagnostic_key = secrets.token_bytes(32)

    def collect_events(self, owner, item):
        owner_ref = hmac.new(self.diagnostic_key, owner.encode(), hashlib.sha256).hexdigest()[:32]
        try:
            events = read_scan_events(item.state, item.instance_id)
        except FileNotFoundError:
            return
        except (OSError, ValueError, TypeError):
            if not item.diagnostic_failed:
                logger.warning(json.dumps({'event': 'xhs_scan_diagnostics', 'outcome': 'diagnostics_unavailable',
                    'owner_ref': owner_ref, 'instance_id': item.instance_id}))
            item.diagnostic_failed = True
            return
        item.diagnostic_failed = False
        item.discard_finished_qr(events)
        fresh = [(json.dumps(event, sort_keys=True), event) for event in events]
        fresh = [(key, event) for key, event in fresh if key not in item.seen_events]
        waiting = [event for _, event in fresh if event['stage'] == 'waiting']
        if waiting:
            item.scan_id = waiting[-1]['scan_id']
        for event in waiting:
            if event['scan_id'] not in item.known_scans:
                item.known_scans.append(event['scan_id'])
        item.known_scans = item.known_scans[-32:]
        item.seen_events = {json.dumps(event, sort_keys=True) for event in events}
        for key, event in fresh:
            current = event['scan_id'] == item.scan_id
            historical_terminal = event['scan_id'] in item.known_scans and event['stage'] in {
                'replaced', 'timed_out', 'saved', 'save_failed', 'detection_failed'}
            if not current and not historical_terminal and not (
                    not item.scan_id and event['stage'] == 'checked' and event['scan_id'] == '0'*32):
                continue
            logger.info(json.dumps({'event': 'xhs_scan', 'owner_ref': owner_ref, 'current': current, **event}))

    def reap(self):
        for owner, item in list(self.instances.items()):
            self.collect_events(owner, item)
            if item.process.poll() is not None or (
                not item.leases and time.monotonic() - item.idle_since > 250
            ):
                self.stop(owner)

    def stop(self, owner):
        item = self.instances.pop(owner)
        try:
            os.killpg(item.process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        item.process.wait()

    def reclaim_idle_probe(self):
        now = time.time()
        for owner, item in list(self.instances.items()):
            if item.leases or not item.status_only:
                continue
            if item.qr.get("expires_at", 0) > now:
                continue
            self.stop(owner)
            return True
        return False

    def acquire(self, owner, purpose="lease"):
        self.reap()
        item = self.instances.get(owner)
        if item is None:
            if len(self.instances) >= self.limit:
                self.reclaim_idle_probe()
            if len(self.instances) >= self.limit:
                return None
            state = self.root / hashlib.sha256(owner.encode()).hexdigest()
            state.mkdir(mode=0o700, parents=True, exist_ok=True)
            with socket.socket() as reservation:
                reservation.bind(("127.0.0.1", 0))
                port = reservation.getsockname()[1]
            token = secrets.token_urlsafe(48)
            instance_id = secrets.token_hex(16)
            env = dict(os.environ, AUTH_TOKEN=token, COOKIES_PATH=str(state / "cookies.json"),
                       HOME=str(state), XHS_SCAN_INSTANCE_ID=instance_id)
            process = subprocess.Popen([self.binary, "-port", f"127.0.0.1:{port}"],
                cwd=state, env=env, start_new_session=True, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            item = self.instances[owner] = Instance(process, port, token, state)
            item.instance_id = instance_id
            item.status_only = purpose == "probe"
        elif purpose != "probe":
            item.status_only = False
        item.leases += 1
        return item

    async def handle(self, reader, writer):
        item = None
        diagnostic = SessionDiagnostics()
        try:
            request = json.loads(await asyncio.wait_for(reader.readline(), 3))
            owner = request["owner"]
            if not isinstance(owner, str) or not 1 <= len(owner) <= 128:
                return
            action = request.get("action")
            if action not in {"lease", "recovered_lease", "qr", "probe"}:
                return
            diagnostic.stage('acquire')
            item = self.acquire(owner, purpose=action)
            if item:
                diagnostic.correlation = {'instance_id': item.instance_id,
                    'owner_ref': hmac.new(self.diagnostic_key, owner.encode(), hashlib.sha256).hexdigest()[:32]}
                diagnostic.stage('collector_ready')
                async with asyncio.timeout(8):
                    while item.process.poll() is None:
                        try:
                            _, probe = await asyncio.open_connection("127.0.0.1", item.port)
                        except OSError:
                            await asyncio.sleep(.08)
                            continue
                        probe.close()
                        break
                    else:
                        diagnostic.report('collector_exited')
                        return
                if action == "qr":
                    try:
                        binding = await item.get_qr(request.get("replace_qr"), diagnostic=diagnostic)
                        self.collect_events(owner, item)
                        if binding and not item.qr:
                            raise ConnectorError("LOGIN_QR_STALE", "扫码已结束，请重新获取二维码。")
                    except ConnectorError as error:
                        if error.code != "LOGIN_QR_STALE" or request.get("qr_error_details") is not True:
                            raise
                        diagnostic.report('failed', error)
                        writer.write(b'{"qr_unavailable":"stale"}\n')
                        await writer.drain()
                        return
                    if item.scan_id:
                        diagnostic.correlation['scan_id'] = item.scan_id
                else:
                    diagnostic.stage('lease_binding')
                    if action == "recovered_lease":
                        async with item.qr_lock:
                            item.qr = {}
                            (item.state / "confirmed-login").touch(mode=0o600, exist_ok=True)
                    binding = {"port": item.port, "token": item.token,
                               "prior_login": (item.state / "confirmed-login").exists()}
            else:
                diagnostic.report('busy')
                binding = {"busy": True}
            diagnostic.stage('response')
            writer.write(json.dumps(binding).encode() + b"\n")
            await writer.drain()
            diagnostic.report('succeeded')
            if item:
                diagnostic.stage('lease_release')
                await reader.read(1)
        except (ConnectorError, OSError, TimeoutError, KeyError, ValueError, TypeError) as error:
            diagnostic.report('failed', error)
        finally:
            if item:
                self.collect_events(owner, item)
                item.leases -= 1
                item.idle_since = time.monotonic()
                if owner == "deployment-health-check" and not item.leases and self.instances.get(owner) is item:
                    self.stop(owner)
            writer.close()


async def main():
    os.umask(0o077)
    path = Path(os.environ["XHS_SESSION_SOCKET"])
    root = Path(os.environ["XHS_SESSION_ROOT"]).resolve()
    limit = int(os.environ.get("XHS_SESSION_LIMIT", MAX_ACTIVE_TOTAL))
    if not 1 <= limit <= MAX_ACTIVE_TOTAL:
        raise ValueError("XHS_SESSION_LIMIT outside task capacity")
    pool = Pool(root, os.environ["XHS_SESSION_BINARY"], limit)
    path.unlink(missing_ok=True)  # systemd owns this private runtime directory.
    server = await asyncio.start_unix_server(pool.handle, path, limit=2048)
    notify = os.environ.get("NOTIFY_SOCKET")
    if notify:
        address = "\0" + notify[1:] if notify.startswith("@") else notify
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as notifier:
            notifier.sendto(b"READY=1", address)
    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    loop.add_signal_handler(signal.SIGTERM, task.cancel)
    async with server:
        try:
            while True:
                await asyncio.sleep(1)
                pool.reap()
        finally:
            for owner in list(pool.instances):
                pool.stop(owner)


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format='%(message)s')
    logger.setLevel(logging.INFO)
    try:
        asyncio.run(main())
    except asyncio.CancelledError:
        pass
