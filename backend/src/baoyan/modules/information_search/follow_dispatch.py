"""Keep slow publisher requests off the single shared Huey worker."""

from concurrent.futures import ThreadPoolExecutor
import logging
from threading import BoundedSemaphore, Event

from . import follow_runner
from .follows import MAX_WECHAT_CHECKS


# Bound the work per dispatch, independent of how many accounts are followed.
CHECKS_PER_WORKER = 5


class WechatDispatch:
    def __init__(self):
        self._stopped = Event()
        self._slots = BoundedSemaphore(MAX_WECHAT_CHECKS)
        self._pool = ThreadPoolExecutor(max_workers=MAX_WECHAT_CHECKS, thread_name_prefix='wechat-follow')

    def close(self):
        self._stopped.set()
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _drain(self, store, verification):
        # Claim each item just before use. An interrupted worker leaves the rest
        # due in SQLite; an in-flight claim becomes available after lease expiry.
        for _ in range(1 if verification else CHECKS_PER_WORKER):
            if self._stopped.is_set() or not follow_runner.run_due(
                store, task_store=None, xhs_enabled=False, verification=verification, wechat_only=True,
            ):
                break

    def _done(self, future):
        self._slots.release()
        if not future.cancelled() and (error := future.exception()) is not None:
            logging.getLogger(__name__).error('Publisher check failed (%s)', type(error).__name__)

    def dispatch(self, store, verification=None):
        futures = []
        for _ in range(1 if verification else MAX_WECHAT_CHECKS):
            if self._stopped.is_set() or not self._slots.acquire(blocking=False):
                break
            try:
                future = self._pool.submit(self._drain, store, verification)
            except RuntimeError:
                self._slots.release()
                if self._stopped.is_set():
                    break
                raise
            future.add_done_callback(self._done)
            futures.append(future)
        return tuple(futures)
