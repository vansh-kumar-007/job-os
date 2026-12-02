"""Lightweight bounded local execution queue backed by ThreadPoolExecutor and SQLite status."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import threading
from typing import Callable


class LocalTaskQueue:
    """Bounded concurrency executor with cooperative cancellation and timeout control."""

    def __init__(self, max_workers: int = 2) -> None:
        self._max_workers = max(1, max_workers)
        self._executor = ThreadPoolExecutor(max_workers=self._max_workers, thread_name_prefix="jobos-agent")
        self._lock = threading.Lock()
        self._futures: dict[int, Future[None]] = {}
        self._cancel_flags: dict[int, threading.Event] = {}

    def submit_async(self, run_id: int, fn: Callable[[threading.Event], None]) -> Future[None]:
        cancel_ev = threading.Event()
        with self._lock:
            self._cancel_flags[run_id] = cancel_ev
            fut = self._executor.submit(self._run_wrapper, run_id, cancel_ev, fn)
            self._futures[run_id] = fut
        return fut

    def _run_wrapper(
        self,
        run_id: int,
        cancel_ev: threading.Event,
        fn: Callable[[threading.Event], None],
    ) -> None:
        try:
            fn(cancel_ev)
        finally:
            with self._lock:
                self._futures.pop(run_id, None)
                self._cancel_flags.pop(run_id, None)

    def run_with_timeout(
        self,
        fn: Callable[[threading.Event], None],
        *,
        timeout_seconds: int,
    ) -> None:
        """Execute synchronously under bounded worker pool & hard timeout."""
        cancel_ev = threading.Event()
        fut = self._executor.submit(fn, cancel_ev)
        try:
            fut.result(timeout=max(1, timeout_seconds))
        except FuturesTimeoutError as exc:
            cancel_ev.set()
            fut.cancel()
            raise TimeoutError(f"Task exceeded max execution timeout of {timeout_seconds}s.") from exc

    def request_cancel(self, run_id: int) -> bool:
        """Signal cooperative cancellation and attempt future cancellation if still queued."""
        with self._lock:
            ev = self._cancel_flags.get(run_id)
            fut = self._futures.get(run_id)
            if ev is not None:
                ev.set()
            cancelled = bool(fut.cancel()) if fut is not None else False
            return ev is not None or cancelled

    def active_count(self) -> int:
        with self._lock:
            return len(self._futures)

    def shutdown(self, *, wait: bool = True) -> None:
        with self._lock:
            for ev in self._cancel_flags.values():
                ev.set()
        self._executor.shutdown(wait=wait, cancel_futures=not wait)
