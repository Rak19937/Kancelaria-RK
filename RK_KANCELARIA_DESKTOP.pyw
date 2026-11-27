# -*- coding: utf-8 -*-

"""Launcher RK KANCELARIA 0.2.0-dev3.

Po spakowaniu PyInstallerem jest jedynym punktem wejścia:
- zwykły start -> Desktop,
- --sync-gui -> synchronizacja Installed/Portable,
- --self-test -> test backendu i Qt.
"""
from __future__ import annotations

import sys

if "--sync-gui" in sys.argv:
    from rk_sync import main as sync_main
    raise SystemExit(sync_main(["--gui"]))

if '--self-test' in sys.argv or '--self-test-recovery' in sys.argv:
    from rk_core.selftest_diagnostics import record
    import traceback
    record('launcher entered')
    try:
        from desktop import main
        result=main()
        record(f'launcher exit code: {result}')
    except Exception:
        record('LAUNCHER FAIL\n'+traceback.format_exc())
        result=1
    raise SystemExit(result)

from desktop import main
raise SystemExit(main())
