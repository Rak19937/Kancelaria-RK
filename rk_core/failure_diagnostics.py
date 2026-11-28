"""Best-effort local diagnostics; never include exception messages or client data."""
from __future__ import annotations
import os
import sys
import time
from pathlib import Path


def report_failure(operation, error):
    line=f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {operation}: {type(error).__name__}\n'
    try:
        # Prefer the same data directory as the application, also in frozen builds.
        from rk_paths import resolve_runtime_paths
        data=resolve_runtime_paths(Path(__file__).resolve().parents[1]/'app.py').data_dir
        data.mkdir(parents=True,exist_ok=True)
        path=data/'rk_failure_diagnostics.log'
        with path.open('a',encoding='utf-8') as stream:
            stream.write(line);stream.flush()
        return True
    except Exception:
        # Diagnostic failure cannot replace the original exception.
        try:
            if sys.stderr is not None: sys.stderr.write(line);sys.stderr.flush()
        except (OSError,ValueError,AttributeError):
            return False
        return False
