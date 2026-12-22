"""Lightweight single-user local context compatible with textremove.py."""
from __future__ import annotations

import contextlib
import threading

_local = threading.local()
_lock = threading.Lock()
_version = 1


def uid() -> str:
    return getattr(_local, "uid", "local")


@contextlib.contextmanager
def as_user(user_id: str = "local"):
    prev = getattr(_local, "uid", "local")
    _local.uid = user_id or "local"
    try:
        yield
    finally:
        _local.uid = prev


def bump(_user_id: str | None = None) -> int:
    global _version
    with _lock:
        _version += 1
        return _version


def version() -> int:
    with _lock:
        return _version
