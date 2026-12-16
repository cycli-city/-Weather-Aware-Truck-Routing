"""The cache interface services depend on (satisfied by Django's cache backends)."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Protocol


class Cache(Protocol):
    def get(self, key: str, default: Any = None) -> Any: ...

    def set(self, key: str, value: Any, timeout: float | None = ...) -> None: ...

    def get_many(self, keys: Iterable[str]) -> dict[str, Any]: ...

    def set_many(self, data: dict[str, Any], timeout: float | None = ...) -> list[Any]: ...
