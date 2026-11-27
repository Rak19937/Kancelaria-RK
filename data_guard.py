"""Serialize managed data mutations and snapshots inside one RK process.

The desktop/CLI instance lock must be respected by other RK processes and
sync utilities. External editors touching files directly cannot be locked here.
"""
from functools import wraps
from threading import RLock

_DATA_LOCK = RLock()


def data_guard():
    return _DATA_LOCK


def guarded(fn):
    @wraps(fn)
    def call(*args, **kwargs):
        with data_guard():
            return fn(*args, **kwargs)
    return call
