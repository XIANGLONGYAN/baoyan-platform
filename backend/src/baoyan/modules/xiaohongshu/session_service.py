"""Local unprivileged supervisor for the pinned Linux collector."""
import asyncio
import base64
from dataclasses import dataclass, field
import hashlib
import json
import logging
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import time

from .store import MAX_ACTIVE_TOTAL
from .connector.client import ConnectorError, XiaohongshuClient

logger = logging.getLogger(__name__)


class SessionDiagnostics:
    """Service-local correlation only; never serialize request or exception data."""
    def __init__(self):
        self.request_id = secrets.token_hex(8)
        self.started = time.monotonic()
        self.phase = 'request'

    def stage(self, phase):
        self.phase = phase
        self.report('started')

    def report(self, outcome, error=None):
        event = {'event': 'xhs_session', 'request_id': self.request_id,
                 'phase': self.phase, 'outcome': outcome,
                 'elapsed_ms': int((time.monotonic() - self.started) * 1000)}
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
    status_only: bool = False

    async def get_qr(self, replace_qr=None, *, diagnostic=None):
        if diagnostic:
            diagnostic.stage('qr_lock')
        async with self.qr_lock:
            if self.qr.get("expires_at", 0) > time.time() and self.qr["qr_id"] != replace_qr:
                if diagnostic:
                    diagnostic.stage('qr_cache')
                return self.qr
            # Issuing a replacement can invalidate the previous challenge even if the reply is lost.
            self.qr = {}
            async with asyncio.timeout(25):
                if diagnostic:
                    diagnostic.stage('mcp_connect')
                async with XiaohongshuClient(f"http://127.0.0.1:{self.port}/mcp", token=self.token) as client:
                    if diagnostic:
                        diagnostic.stage('qr_fetch')
                    image = await client.login_qr_image()
            if diagnostic:
                diagnostic.stage('qr_encode')
            self.qr = {"qr_id": secrets.token_hex(16), "image": base64.b64encode(image).decode(), "expires_at": int(time.time()) + 230} if image else {}
            return self.qr


class Pool:
    def __init__(self, root, binary, limit):
        self.root = root
        self.binary = binary
        self.limit = limit
        self.instances = {}

    def reap(self):
        for owner, item in list(self.instances.items()):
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
            env = dict(os.environ, AUTH_TOKEN=token, COOKIES_PATH=str(state / "cookies.json"),
                       HOME=str(state))
            process = subprocess.Popen([self.binary, "-port", f"127.0.0.1:{port}"],
                cwd=state, env=env, start_new_session=True, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            item = self.instances[owner] = Instance(process, port, token, state)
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
                    binding = await item.get_qr(request.get("replace_qr"), diagnostic=diagnostic)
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
                await asyncio.sleep(30)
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
