"""Diagnostics for synthetic Desktop self-tests, outside the test data tree."""
from __future__ import annotations
import os
import time
from pathlib import Path


def record(message: str) -> None:
    # Only the explicit test entry points call this function. Do not log client data.
    output = os.environ.get('RK_SELFTEST_LOG')
    if output:
        path = Path(output)
    else:
        root = Path(os.getenv('LOCALAPPDATA') or os.getenv('APPDATA') or str(Path.home()))
        path = root / 'RK_KANCELARIA' / 'Testy' / f'selftest-{os.getpid()}.log'
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf-8') as stream:
            stream.write(f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {message}\n')
            stream.flush()
    except OSError:
        # Never replace the underlying test failure by a logging failure.
        pass
