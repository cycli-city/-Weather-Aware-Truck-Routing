"""Small, context-preserving fan-out for independent upstream calls."""

from __future__ import annotations

import contextvars
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor


def map_concurrently[T, R](
    fn: Callable[[T], R], items: Sequence[T], *, max_workers: int
) -> list[R]:
    """Apply ``fn`` to every item in a small thread pool, preserving input order.

    Each call runs in a copy of the caller's context, so log records emitted in
    worker threads keep the request id. The first exception propagates.
    """
    if len(items) <= 1 or max_workers <= 1:
        return [fn(item) for item in items]
    with ThreadPoolExecutor(max_workers=min(max_workers, len(items))) as pool:
        futures = [pool.submit(contextvars.copy_context().run, fn, item) for item in items]
        return [future.result() for future in futures]
