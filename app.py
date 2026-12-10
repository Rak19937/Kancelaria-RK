#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RK KANCELARIA 0.5.0-dev2.4 — Recovery and Integrity Hardening.

Czytelny widok sprawy dla laika, globalna linia czasu, kalendarz i alerty,
relacje „co z czego wynika”, generowane podsumowania oraz lokalna biblioteka prawa.
Dane i funkcje DEV9 pozostają zgodne w widoku zaawansowanym.
"""
from __future__ import annotations
from rk_domains.http_registry import DOMAIN_MIXINS
from rk_domains.case_billing import ensure_billing_schema
from rk_domains.client_billing import ensure_client_billing_schema
from rk_core.helpers import (_easter_sunday, _is_non_working_endpoint, calculate_deadline, esc, find_pdf_font, fmt_date, fmt_money, money_input, money_to_cents, open_containing_folder, open_in_default_app, parse_tags, polish_statutory_holidays, safe_filename, sha256_bytes)
from rk_core.runtime import RuntimeServices, validate_mixins
from rk_core.data_guard import data_guard, guarded
from rk_core.files import durable_replace
from rk_core.recovery23 import marker_hash, stage_snapshot
from rk_core.snapshot_consistency import capture_snapshot, verify_restorable_database, verify_data_tree, inventory_hashes
from rk_domains.ocr.worker import queue_document, stop_worker

import base64
import calendar as pycalendar
import contextlib
import hmac
import html
import hashlib
import secrets
import io
import json
import mimetypes
import queue
import os
import re
import shutil
import sqlite3
import subprocess
import socket
import struct
import sys
import threading
import time
import webbrowser
import zipfile
import tempfile
import uuid
import ctypes
from ctypes import wintypes
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from email.parser import BytesParser
from email.policy import default as email_policy
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse
from http.cookies import SimpleCookie

from rk_unified_preview import render_preview, serve_local_file, serve_pdf_page, serve_tiff_as_png
from rk_action_center import ActionCenterMixin, ensure_action_center_schema
from rk_correspondence import CorrespondenceMixin, ensure_correspondence_schema
from rk_record_navigation import case_deadline_rows, linked_records_panel, safe_back
from rk_workspace_plus import WorkspacePlusMixin, ensure_workspace_plus_schema, appointments_table, assignee_html, selected_ids, set_task_assignees, nav_strip, linked_sidecases, archived_appointments_html, task_assignees_map, upcoming_alerts_multi as upcoming_alerts
from rk_case_categories import CaseCategoryMixin, ensure_case_categories_schema, category_form, save_categories, category_map, category_chips
from rk_caseflow import CaseflowMixin, ensure_caseflow_schema, quick_nav_html, dependency_rows, unresolved_dependencies, dependency_blocking_counts
from rk_document_hub import DocumentHubMixin, case_document_rows, ensure_document_hub_schema
from rk_ux import doc_workspace_panel
from rk_navigation import render_sidebar_navigation
from rk_dashboard_data import dashboard_snapshot
from rk_routes import dispatch_static_get, dispatch_static_post
from rk_inbox import InboxMixin, ensure_inbox_schema
from rk_dev3 import Dev3Mixin
from rk_dev4 import Dev4Mixin
from rk_dev5_acl import Dev5AccessMixin, ensure_dev5_acl_schema
from rk_dev5_vault import ensure_dev5_vault_schema, recover_vault_journal
from rk_dev4_core import ensure_dev4_schema, action_log, vault_file_path
from rk_dev3_core import ensure_dev3_schema, encrypt_vault, decrypt_vault, MAGIC as VAULT_MAGIC
from rk_paths import resolve_runtime_paths, installed_data_dir
from rk_core.schema import initialize_database
from rk_core.failure_diagnostics import report_failure
from rk_core.backup_policy import (backup_ok, require_backup_result, read_bounded,
    checked_write, write_encrypted_database, MAX_ENCRYPTED_DATABASE_BYTES)
from rk_core.memory_backup import sqlite_snapshot_bytes, MAX_DATABASE_BYTES
from rk_core.http_lifecycle import DrainableHTTPServer
from rk_core.schema_version import SCHEMA_VERSION as CURRENT_SCHEMA_VERSION
from rk_core.sync_atomic import pending_sync_journal
from rk_core.request_security import csrf_for_session, csrf_valid, csrf_html, same_origin_request
from rk_core.cloud_security import validate_cloud_url, CloudCryptoError, encrypt_cloud_snapshot, decrypt_cloud_snapshot
from rk_domains.inbox.worker import start_worker
from rk_core.database import db_connection, migration_connection
from rk_core.http import parse_multipart
from rk_core.files import atomic_write_bytes
from rk_dev5_snapshot import sha256_path, verify_snapshot_manifest, validate_snapshot_members
from rk_core.diagnostics import write_exception, write_slow_request
from rk_domains.documents.ocr import extract_document_text as _extract_document_text
from rk_domains.cases.repository import load_external_signature_map
from rk_smart import (
    ACTIONABLE_ALERT_TYPES, ALERT_PRIORITIES, ALERT_TYPES, LAW_REGISTRY, RELATION_TYPES as SMART_RELATION_TYPES,
    add_custom_eli_act, auto_create_structural_links, build_unified_timeline,
    derive_case_auto_tags, ensure_smart_schema, extract_explicit_deadline_suggestions,
    generate_case_summary, reconcile_task_alerts, search_law, sync_alert_task, sync_task_alert,
    update_law_from_eli, upcoming_alerts,
)

from rk_ux6 import Ux6Mixin, ensure_ux6_schema, delete_case_dependencies, choice_exists as ux6_choice_exists
from rk_dev7_stability import (check_case_form, preflight_case_delete, verify_backup_snapshot,
                               assert_deleted_case_integrity)

APP_NAME = "RK KANCELARIA"
DESKTOP_MODE = os.getenv("RK_KANCELARIA_DESKTOP", "0").strip().lower() in {"1", "true", "yes", "tak"}
APP_AUTHOR = "ROBERT KŁOSOWSKI"
VERSION = "0.5.0-dev2.4"
RK_UX6_20261108 = True
RK_DEV7_STABILITY_20261110 = True
RK_040_DEV5_STABILIZATION_20261108 = True
RK_040_DEV5_FULL_REPAIR_20261108 = True
RK_040_DEV4_REPAIR_20261108 = True
RK_DEV3_LEGALTECH_NAV_20261107 = True
RK_040_DEV2_AUDIT_PATCH_20261106_R1 = True
INBOX_ASYNC_MODE = True
SCHEMA_VERSION = CURRENT_SCHEMA_VERSION
BASE_DIR = Path(__file__).resolve().parent
RUNTIME_PATHS = resolve_runtime_paths(__file__)
APP_MODE = RUNTIME_PATHS.mode

# Konfiguracja sieciowa nadal może pochodzić ze zmiennych środowiskowych.
HOST = os.getenv("SPRAWNIK_HOST", "127.0.0.1").strip() or "127.0.0.1"
try:
    PORT = int(os.getenv("SPRAWNIK_PORT", "8765"))
except ValueError:
    PORT = 8765

DATA_DIR = RUNTIME_PATHS.data_dir
DB_PATH = RUNTIME_PATHS.db_path
FILES_DIR = RUNTIME_PATHS.files_dir
MIGRATION_LOG = RUNTIME_PATHS.migration_log
VERSION_MARKER = RUNTIME_PATHS.version_marker
BACKUPS_DIR = RUNTIME_PATHS.backups_dir
DAILY_BACKUPS_DIR = RUNTIME_PATHS.daily_backups_dir
CLOSE_BACKUPS_DIR = RUNTIME_PATHS.close_backups_dir
RECOVERY_DIR = RUNTIME_PATHS.recovery_dir
PENDING_RESTORE_DIR = RUNTIME_PATHS.pending_restore_dir
PENDING_RESTORE_DB = PENDING_RESTORE_DIR / "sprawnik_restore.sqlite3"
PENDING_RESTORE_MARKER = PENDING_RESTORE_DIR / "restore.json"
PENDING_IMPORT_DOCS = PENDING_RESTORE_DIR / "import_dokumenty"
PENDING_IMPORT_DRAFTS = PENDING_RESTORE_DIR / "import_projekty_pism"
PRE_IMPORT_BACKUPS_DIR = DATA_DIR / "backup_przed_importem"
BACKUP_KEY_FILE = RUNTIME_PATHS.backup_key_file
TRASH_RETENTION_DAYS = 30
# Ochrona przed przypadkowym wczytaniem wieluset MB/GB do pamięci przez pojedynczy formularz.
MAX_POST_BYTES = 64 * 1024 * 1024
ERROR_LOG = RUNTIME_PATHS.error_log
PERF_LOG = RUNTIME_PATHS.perf_log
DRAFTS_DIR = RUNTIME_PATHS.drafts_dir
OCR_DIR = RUNTIME_PATHS.ocr_dir
OCR_TESSDATA_DIR = OCR_DIR / "tessdata"
OCR_SETUP_SCRIPT = BASE_DIR / "ocr_setup.py"
DESKTOP_EXIT_FLAG = RUNTIME_PATHS.desktop_exit_flag

_ASSET_CACHE: dict[str, tuple[int, int, bytes, str, str]] = {}
_ASSET_CACHE_LOCK = threading.Lock()


def _looks_like_sqlite(path: Path) -> bool:
    try:
        if not path.is_file() or path.stat().st_size < 100:
            return False
        with path.open("rb") as f:
            return f.read(16) == b"SQLite format 3\x00"
    except OSError:
        return False


def _legacy_candidates() -> list[Path]:
    """Znajdź stare bazy z wcześniejszych wersji, bez skanowania całego dysku."""
    candidates: list[Path] = []
    seen: set[str] = set()

    def add(path: Path):
        try:
            from rk_core.safe_paths import checked_chain
            checked_chain(path.expanduser(),missing=True)
            rp = path.expanduser().resolve()
        except (OSError,RuntimeError):
            return
        key = str(rp).lower() if os.name == "nt" else str(rp)
        if key in seen or rp == DB_PATH:
            return
        seen.add(key)
        if _looks_like_sqlite(rp):
            candidates.append(rp)

    # Najważniejszy przypadek: aktualizacja przez podmianę app.py w starym folderze.
    add(RUNTIME_PATHS.app_dir / "sprawnik.sqlite3")

    # Stara wersja Installed -> %LOCALAPPDATA%\RK_KANCELARIA\Dane\sprawnik.sqlite3.
    # W trybie Installed będzie to DB_PATH i zostanie automatycznie pominięta przez add().
    try:
        add(installed_data_dir() / "sprawnik.sqlite3")
    except Exception as exc:
        report_failure("legacy.installed_candidate",exc)

    # Poprzednie paczki rozpakowane obok bieżącej wersji.
    parents = {RUNTIME_PATHS.app_dir.parent}
    for root in (Path.home() / "Downloads", Path.home() / "Desktop", Path.home() / "Documents"):
        if root.exists():
            parents.add(root)
    patterns = ("RK_KANCELARIA_v*", "RK KANCELARIA*", "sprawnik_v*", "Sprawnik*")
    for parent in parents:
        try:
            for pat in patterns:
                for folder in parent.glob(pat):
                    if folder.is_dir():
                        add(folder / "sprawnik.sqlite3")
        except OSError:
            pass
    return candidates


def _db_score(path: Path) -> tuple[int, float]:
    """Preferuj rzeczywiście używaną bazę, a następnie najnowszą modyfikację."""
    score = 0
    try:
        uri = f"file:{path.as_posix()}?mode=ro"
        con = sqlite3.connect(uri, uri=True, timeout=2)
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            weights = {
                "users": 1000,
                "documents": 120,
                "case_notes": 30,
                "case_relations": 20,
                "cases": 10,
                "tasks": 4,
                "events": 4,
                "parties": 2,
            }
            for table, weight in weights.items():
                if table in tables:
                    try:
                        score += int(con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]) * weight
                    except sqlite3.DatabaseError:
                        pass
        finally:
            con.close()
    except sqlite3.DatabaseError:
        return (-1, 0.0)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = 0.0
    return (score, mtime)



def _database_summary(path: Path) -> dict:
    """Lekki opis bazy używany do bezpiecznego porównania przed importem."""
    out = {"ok": False, "reason": "", "core_records": 0, "latest_activity": "", "counts": {}, "version": ""}
    ok, reason = sqlite_integrity(path)
    out["ok"], out["reason"] = ok, reason
    if not ok:
        return out
    try:
        uri = f"file:{path.as_posix()}?mode=ro"
        con = sqlite3.connect(uri, uri=True, timeout=5)
        con.row_factory = sqlite3.Row
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            core_tables = ("cases", "tasks", "documents", "events", "case_notes", "writing_projects")
            for table in core_tables:
                if table in tables:
                    try:
                        out["counts"][table] = int(con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                    except sqlite3.DatabaseError:
                        out["counts"][table] = 0
            out["core_records"] = sum(out["counts"].values())
            latest = []
            candidates = (
                ("audit_log", "created_at"),
                ("immutable_audit", "created_at"),
                ("cases", "updated_at"),
                ("documents", "created_at"),
                ("tasks", "created_at"),
                ("events", "created_at"),
                ("case_notes", "created_at"),
                ("writing_projects", "updated_at"),
            )
            for table, col in candidates:
                if table not in tables:
                    continue
                try:
                    cols = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
                    if col in cols:
                        val = con.execute(f"SELECT MAX({col}) FROM {table}").fetchone()[0]
                        if val:
                            latest.append(str(val))
                except sqlite3.DatabaseError:
                    pass
            out["latest_activity"] = max(latest) if latest else ""
        finally:
            con.close()
    except Exception as exc:
        out["ok"] = False
        out["reason"] = str(exc)
        return out
    try:
        marker = path.parent / ".wersja_programu"
        out["version"] = marker.read_text(encoding="utf-8").strip() if marker.exists() else ""
    except OSError:
        pass
    return out


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _tree_size(path: Path) -> int:
    total = 0
    if not path.exists():
        return 0
    try:
        for item in path.rglob("*"):
            if item.is_file():
                try:
                    total += item.stat().st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


def installed_import_source() -> tuple[Path, Path] | None:
    """Zwróć katalog i bazę starego Installed, jeśli jest to inne źródło niż bieżące Data."""
    try:
        src_dir = installed_data_dir()
        src_db = src_dir / "sprawnik.sqlite3"
        if src_dir.resolve() == DATA_DIR.resolve():
            return None
        if _looks_like_sqlite(src_db):
            return src_dir, src_db
    except Exception as exc:
        report_failure("installed.source_probe",exc)
        return None
    return None


def _backup_current_data_before_import() -> Path | None:
    """Pełna lokalna siatka bezpieczeństwa: baza + dokumenty + projekty pism."""
    if not DB_PATH.exists() and not FILES_DIR.exists() and not DRAFTS_DIR.exists():
        return None
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    from rk_core.safe_paths import copy_tree, tree, checked
    for folder in (FILES_DIR,DRAFTS_DIR):list(tree(folder))
    checked(PRE_IMPORT_BACKUPS_DIR,missing=True)
    root = PRE_IMPORT_BACKUPS_DIR / f"import_{stamp}_{uuid.uuid4().hex[:8]}"
    root.mkdir(parents=True, exist_ok=False)
    if DB_PATH.exists() and _looks_like_sqlite(DB_PATH):
        _sqlite_backup(DB_PATH, root / "sprawnik.sqlite3")
    if FILES_DIR.exists():
        copy_tree(FILES_DIR, root / "dokumenty")
    if DRAFTS_DIR.exists():
        copy_tree(DRAFTS_DIR, root / "projekty_pism")
    if VERSION_MARKER.exists():
        try:
            shutil.copy2(VERSION_MARKER, root / ".wersja_programu")
        except OSError:
            pass
    # Nie pozwalaj, aby jednorazowe kopie po importach rosły bez końca.
    try:
        old = sorted([x for x in PRE_IMPORT_BACKUPS_DIR.glob("import_*") if x.is_dir()], key=lambda x: x.stat().st_mtime, reverse=True)
        for folder in old[3:]:
            shutil.rmtree(folder, ignore_errors=True)
    except OSError:
        pass
    return root


def _check_pending_storage():
    from rk_core.safe_paths import checked_chain, check_db_path, tree
    checked_chain(PENDING_RESTORE_MARKER,missing=True)
    for folder in (PENDING_RESTORE_DIR,PENDING_IMPORT_DOCS,PENDING_IMPORT_DRAFTS):
        checked_chain(folder,missing=True);list(tree(folder))
    check_db_path(PENDING_RESTORE_DB)
    checked_chain(PENDING_RESTORE_DB.with_suffix('.sqlite3.tmp'),missing=True)


def _require_empty_pending():
    _check_pending_storage()
    if PENDING_RESTORE_MARKER.exists():raise RuntimeError('Przywrócenie już zaplanowano.')
    candidates=(PENDING_RESTORE_DB,PENDING_RESTORE_DB.with_suffix('.sqlite3.tmp'))
    for p in candidates:
        if p.exists() or any(Path(str(p)+suffix).exists() for suffix in ('-wal','-shm','-journal','.migracja_tmp')):
            raise RuntimeError('Zachowano pliki poprzedniego przygotowania. Wymagana ręczna weryfikacja.')
    for p in (PENDING_IMPORT_DOCS,PENDING_IMPORT_DRAFTS):
        if p.exists() and (not p.is_dir() or any(p.iterdir())):
            raise RuntimeError('Zachowano pliki poprzedniego przygotowania. Wymagana ręczna weryfikacja.')
    if PENDING_RESTORE_DIR.exists():
        allowed={PENDING_IMPORT_DOCS.name,PENDING_IMPORT_DRAFTS.name}
        if any(p.name not in allowed for p in PENDING_RESTORE_DIR.iterdir()):
            raise RuntimeError('Nieznane pozostałości przygotowania. Zachowano je do weryfikacji.')


@guarded
def schedule_installed_import() -> tuple[bool, str]:
    """Przygotuj bezpieczny import Installed -> bieżący Portable. Podmiana bazy następuje po restarcie."""
    if PENDING_RESTORE_MARKER.exists(): return False,'Przywrócenie już zaplanowano.'
    try:_require_empty_pending()
    except Exception as exc:return False,str(exc)
    src = installed_import_source()
    if not src:
        return False, "Nie znaleziono osobnej bazy wersji Installed."
    src_dir, src_db = src
    import rk_sync
    try: rk_sync.acquire_app_lock(src_dir,'installed_import')
    except rk_sync.SyncError as exc: return False,str(exc)
    try: return _schedule_installed_import_locked(src_dir,src_db)
    finally: rk_sync.release_app_lock(src_dir)


def _schedule_installed_import_locked(src_dir,src_db):
    try: verify_data_tree(src_db,src_dir/'dokumenty',src_dir/'projekty_pism',max_schema=SCHEMA_VERSION)
    except Exception as exc:return False,str(exc)
    src_summary = _database_summary(src_db)
    if not src_summary["ok"]:
        return False, f"Baza źródłowa nie przeszła kontroli SQLite: {src_summary['reason']}"
    dst_summary = _database_summary(DB_PATH) if DB_PATH.exists() else {"ok": False, "core_records": 0, "latest_activity": "", "counts": {}, "version": ""}

    # Jeżeli pliki są identyczne, nie planuj bezsensownej podmiany.
    try:
        if DB_PATH.exists() and DB_PATH.stat().st_size == src_db.stat().st_size and _file_sha256(DB_PATH) == _file_sha256(src_db):
            return False, "Bieżąca baza i baza Installed są identyczne — import nie jest potrzebny."
    except OSError:
        pass

    # Twarda ochrona przed nadpisaniem aktywniejszej/nowszej bazy starszym źródłem.
    if dst_summary.get("ok") and int(dst_summary.get("core_records") or 0) > 0:
        src_latest = str(src_summary.get("latest_activity") or "")
        dst_latest = str(dst_summary.get("latest_activity") or "")
        src_core = int(src_summary.get("core_records") or 0)
        dst_core = int(dst_summary.get("core_records") or 0)
        if dst_latest and src_latest and dst_latest > src_latest:
            return False, ("Import zablokowany: bieżąca baza zawiera nowszą aktywność niż baza Installed "
                           f"({dst_latest} > {src_latest}). Najpierw wykonaj ręczne porównanie/synchronizację.")
        if dst_core > src_core and (not src_latest or not dst_latest or dst_latest >= src_latest):
            return False, ("Import zablokowany: bieżąca baza zawiera więcej danych roboczych niż źródło Installed "
                           f"({dst_core} > {src_core}). Program nie nadpisze jej automatycznie starszą/mniejszą bazą.")

    # Oszacuj miejsce na kopię bezpieczeństwa + staging importu.
    current_payload = (DB_PATH.stat().st_size if DB_PATH.exists() else 0) + _tree_size(FILES_DIR) + _tree_size(DRAFTS_DIR)
    source_payload = src_db.stat().st_size + _tree_size(src_dir / "dokumenty") + _tree_size(src_dir / "projekty_pism")
    try:
        free = shutil.disk_usage(DATA_DIR).free
        needed = int((current_payload + source_payload) * 1.15) + 50 * 1024 * 1024
        if free < needed:
            return False, f"Za mało wolnego miejsca na bezpieczny import. Potrzeba ok. {needed/1024/1024:.0f} MB wolnego miejsca."
    except OSError:
        pass

    try:
        backup_dir = _backup_current_data_before_import()
        PENDING_RESTORE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = PENDING_RESTORE_DB.with_suffix(".sqlite3.tmp")
        _sqlite_backup(src_db, tmp)
        ok, why = sqlite_integrity(tmp)
        if not ok:
            tmp.unlink(missing_ok=True)
            return False, f"Migawka importu nie przeszła kontroli SQLite: {why}"
        durable_replace(tmp, PENDING_RESTORE_DB)

        for staging in (PENDING_IMPORT_DOCS, PENDING_IMPORT_DRAFTS):
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
        from rk_core.safe_paths import copy_tree
        copy_tree(src_dir / "dokumenty", PENDING_IMPORT_DOCS)
        copy_tree(src_dir / "projekty_pism", PENDING_IMPORT_DRAFTS)

        PENDING_IMPORT_DOCS.mkdir(parents=True,exist_ok=True); PENDING_IMPORT_DRAFTS.mkdir(parents=True,exist_ok=True)
        hashes=verify_data_tree(PENDING_RESTORE_DB,PENDING_IMPORT_DOCS,PENDING_IMPORT_DRAFTS,max_schema=SCHEMA_VERSION)
        meta = {
            "staged_hashes": hashes,
            "kind": "installed_import",
            "source": str(src_dir),
            "source_version": src_summary.get("version", ""),
            "source_core_records": src_summary.get("core_records", 0),
            "source_latest_activity": src_summary.get("latest_activity", ""),
            "backup_dir": str(backup_dir) if backup_dir else "",
            "scheduled_at": datetime.now().isoformat(timespec="seconds"),
        }
        atomic_write_bytes(PENDING_RESTORE_MARKER,json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8"))
        return True, ("Import został zweryfikowany i przygotowany. Zamknij RK KANCELARIA i uruchom ponownie. "
                      "Przy starcie baza Installed zostanie zaimportowana, schemat zaktualizowany, a dokumenty przełączone na importowany zestaw.")
    except Exception as exc:
        log_event(f"Planowanie importu Installed: {exc}", "ERROR")
        return False, f"Nie udało się przygotować importu: {exc}"


def _sqlite_backup(src: Path, dst: Path) -> None:
    """Kopia SQLite przez API backup, aby uwzględnić również dane z WAL."""
    from rk_core.safe_paths import check_db_path
    check_db_path(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".migracja_tmp")
    if tmp.exists():
        tmp.unlink()
    src_con = sqlite3.connect(str(src), timeout=10)
    dst_con = sqlite3.connect(str(tmp), timeout=10)
    try:
        src_con.backup(dst_con)
    finally:
        dst_con.close()
        src_con.close()
    durable_replace(tmp, dst)


def migrate_legacy_data_if_needed() -> str:
    """Jednorazowo przenieś starą bazę i dokumenty do stałego katalogu danych."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        return ""
    # Jeżeli istnieją kopie bezpieczeństwa w stałym katalogu danych, nie wybieraj
    # automatycznie starszej bazy z Downloads/Desktop. Recovery po imporcie modułu
    # ma pierwszeństwo i odtworzy najnowszą zweryfikowaną kopię.
    for bdir in (DATA_DIR / "backup_przy_zamykaniu", DATA_DIR / "backup_codzienny", DATA_DIR / "backup_przed_aktualizacja"):
        try:
            if bdir.exists() and any(bdir.glob('*.sqlite3*')):
                return ""
        except OSError:
            pass

    candidates = _legacy_candidates()
    if not candidates:
        return ""
    candidates.sort(key=_db_score, reverse=True)
    source = candidates[0]
    try:
        # Destination lease is held by startup. Source gets its own lease.
        import rk_sync
        from rk_core.safe_paths import checked_chain
        checked_chain(source)
        rk_sync.acquire_app_lock(source.parent,'legacy_import')
        try:rk_sync._copy_full_state_locked(source.parent,DATA_DIR,'legacy_import',local_from_source=True)
        finally:rk_sync.release_app_lock(source.parent)
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        msg = f"{stamp} | automatyczna migracja z: {source} -> {DB_PATH}"
        MIGRATION_LOG.write_text(msg + "\n", encoding="utf-8")
        return msg
    except Exception as exc:
        try:
            MIGRATION_LOG.write_text(f"BŁĄD migracji z {source}: {exc}\n", encoding="utf-8")
        except OSError:
            pass
        return f"BŁĄD migracji danych: {exc}"


MIGRATION_MESSAGE = ""


def backup_before_version_upgrade() -> str:
    """Przed pierwszym uruchomieniem nowej wersji zachowaj kopię bazy."""
    if not DB_PATH.exists() or not _looks_like_sqlite(DB_PATH):
        return ""
    try:
        previous = VERSION_MARKER.read_text(encoding="utf-8").strip() if VERSION_MARKER.exists() else ""
    except OSError:
        previous = ""
    # A failed upgrade may retain the current marker; also check schema.
    with contextlib.closing(sqlite3.connect(DB_PATH.resolve().as_uri()+'?mode=ro', uri=True)) as pre:
        previous_schema = int(pre.execute('PRAGMA user_version').fetchone()[0])
    if previous == VERSION and previous_schema == SCHEMA_VERSION:
        return ""
    try:
        BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        from_ver = previous.replace("/", "_").replace("\\", "_") or "starsza_wersja"
        dest = BACKUPS_DIR / f"baza_przed_v{VERSION}_z_{from_ver}_{stamp}.sqlite3"
        _sqlite_backup(DB_PATH, dest)
        return f"Backup przed aktualizacją: {dest}"
    except Exception as exc:
        return f"UWAGA: nie udało się utworzyć backupu przed aktualizacją: {exc}"


PRE_UPGRADE_BACKUP_MESSAGE = ""

def prepare_runtime():
    """Explicit, controlled startup; importing app never migrates or creates data."""
    global MIGRATION_MESSAGE, PRE_UPGRADE_BACKUP_MESSAGE
    with data_guard():
        if pending_sync_journal(DATA_DIR):
            raise RuntimeError('Przerwana synchronizacja. Najpierw odzyskaj dane.')
        validate_mixins(DOMAIN_MIXINS, Handler.rk_runtime)
        for folder in (DATA_DIR, FILES_DIR, DRAFTS_DIR, OCR_TESSDATA_DIR):
            folder.mkdir(parents=True, exist_ok=True)
        # An explicitly supplied test/server data directory must not import real legacy data.
        if not PENDING_RESTORE_MARKER.exists():recover_database_if_needed()
        if APP_MODE != 'custom' and not PENDING_RESTORE_MARKER.exists():
            MIGRATION_MESSAGE = migrate_legacy_data_if_needed()
            if MIGRATION_MESSAGE.startswith('BŁĄD'):
                raise RuntimeError(MIGRATION_MESSAGE)
        if PENDING_RESTORE_MARKER.exists():
            return # verified restore is handled before migration/upgrade backup
        if DB_PATH.exists():
            from rk_core.schema import reject_newer_database
            reject_newer_database(DB_PATH, SCHEMA_VERSION)
        PRE_UPGRADE_BACKUP_MESSAGE = backup_before_version_upgrade()
        if PRE_UPGRADE_BACKUP_MESSAGE.startswith('UWAGA'):
            raise RuntimeError(PRE_UPGRADE_BACKUP_MESSAGE)
OPEN_BROWSER = os.getenv("SPRAWNIK_OPEN_BROWSER", "1").strip().lower() not in {"0", "false", "no", "nie"}
# Logowanie jest realizowane przez konta zapisane w bazie programu.
# Zmienne SPRAWNIK_USER / SPRAWNIK_PASSWORD z poprzednich wersji nie są już używane.
SESSION_COOKIE = "rk_kancelaria_session"
PASSWORD_ITERATIONS = 260_000
SESSION_HOURS = max(1, int(os.getenv("RK_SESSION_HOURS", "12")))
_REQUEST_CONTEXT = threading.local()
_SESSION_CACHE: dict[str, tuple[float, dict]] = {}
_SESSION_TOUCH: dict[str, float] = {}
_SESSION_CACHE_LOCK = threading.Lock()
SESSION_CACHE_SECONDS = 0.0  # Bezpiecznie: natychmiast sprawdzaj rolę i aktywność w SQLite
SESSION_TOUCH_SECONDS = 180.0

LOCAL_MODE = HOST in {"127.0.0.1", "localhost", "::1"}
if not LOCAL_MODE and os.getenv('RK_HTTPS_PROXY','0').strip().lower() not in {'1','true','yes'}:
    raise RuntimeError('Dostęp sieciowy do RK KANCELARIA wymaga HTTPS i RK_HTTPS_PROXY=1; uruchom lokalnie lub skonfiguruj TLS.')
_auto_env = os.getenv("SPRAWNIK_AUTO_SHUTDOWN")
if _auto_env is None:
    AUTO_SHUTDOWN = LOCAL_MODE
else:
    AUTO_SHUTDOWN = _auto_env.strip().lower() not in {"0", "false", "no", "nie"}
try:
    AUTO_SHUTDOWN_GRACE = max(0.25, float(os.getenv("SPRAWNIK_AUTO_SHUTDOWN_GRACE", "0.7")))
except ValueError:
    AUTO_SHUTDOWN_GRACE = 0.7
try:
    CLIENT_STALE_SECONDS = max(10, int(os.getenv("SPRAWNIK_CLIENT_STALE_SECONDS", "25")))
except ValueError:
    CLIENT_STALE_SECONDS = 25
_CLIENT_LOCK = threading.Lock()
_CLIENT_TABS: dict[str, float] = {}
_CLIENT_SEEN = False
_CLIENT_EMPTY_SINCE: float | None = None

def client_heartbeat(tab_id: str) -> None:
    global _CLIENT_SEEN, _CLIENT_EMPTY_SINCE
    if not tab_id:
        return
    now = time.monotonic()
    with _CLIENT_LOCK:
        _CLIENT_SEEN = True
        _CLIENT_TABS[tab_id[:120]] = now
        _CLIENT_EMPTY_SINCE = None

def client_closing(tab_id: str) -> None:
    global _CLIENT_EMPTY_SINCE
    if not tab_id:
        return
    now = time.monotonic()
    with _CLIENT_LOCK:
        _CLIENT_TABS.pop(tab_id[:120], None)
        if not _CLIENT_TABS:
            _CLIENT_EMPTY_SINCE = now

class AppServer(DrainableHTTPServer):
    """All HTTP handlers must exit before backup/sync/lease release."""
    def server_close(self):
        global _HTTP_DRAIN_FAILED
        _HTTP_DRAIN_FAILED=True
        super().server_close()
        _HTTP_DRAIN_FAILED=False


_HTTP_DRAIN_FAILED=False


def auto_shutdown_monitor(server: ThreadingHTTPServer) -> None:
    global _CLIENT_EMPTY_SINCE
    if not AUTO_SHUTDOWN:
        return
    while True:
        time.sleep(0.5)
        now = time.monotonic()
        with _CLIENT_LOCK:
            stale = [k for k, v in _CLIENT_TABS.items() if now - v > CLIENT_STALE_SECONDS]
            for k in stale:
                _CLIENT_TABS.pop(k, None)
            if _CLIENT_SEEN and not _CLIENT_TABS and _CLIENT_EMPTY_SINCE is None:
                _CLIENT_EMPTY_SINCE = now
            empty_since = _CLIENT_EMPTY_SINCE
        if _CLIENT_SEEN and empty_since is not None and now - empty_since >= AUTO_SHUTDOWN_GRACE:
            print("\nBrak otwartych kart RK KANCELARIA — automatyczne zamknięcie programu.")
            threading.Thread(target=server.shutdown, daemon=True).start()
            return

STATUS_LABELS = {
    "active": "W toku",
    "waiting": "Oczekiwanie",
    "todo": "Do wykonania",
    "suspended": "W zawieszeniu",
    "closed": "Zakończona",
}
STATUS_BADGES = {
    "active": "blue",
    "waiting": "amber",
    "todo": "red",
    "suspended": "gray",
    "closed": "green",
}
DOC_TYPES = ["Pismo procesowe", "Wniosek", "Apelacja", "Zażalenie", "Odpowiedź", "Postanowienie", "Wyrok", "Uzasadnienie", "Opinia biegłego", "Dowód", "Korespondencja", "Pełnomocnictwo", "Załącznik", "Inne"]
PLEADING_DOC_TYPES = {"Pismo procesowe", "Wniosek", "Apelacja", "Zażalenie", "Odpowiedź"}
DOC_STATUSES = ["Aktywny", "Roboczy", "Draft", "Do podpisu", "Podpisany", "Wysłany", "Złożone", "Złożony", "Doręczone", "Doręczony", "Oczekiwanie na odpowiedź", "Archiwalne", "Archiwalny"]
EVENT_TYPES = ["Czynność", "Rozprawa", "Posiedzenie", "Mediacja", "Orzeczenie", "Wpływ pisma", "Wysłanie pisma", "Doręczenie", "Telefon", "Notatka"]

RELATION_TYPES = {
    "appeal": ("II instancja", "I instancja"),
    "appeal_reverse": ("I instancja", "II instancja"),
    "complaint": ("Postępowanie zażaleniowe", "Sprawa, z której wniesiono zażalenie"),
    "complaint_reverse": ("Sprawa, z której wniesiono zażalenie", "Postępowanie zażaleniowe"),
    "main_related": ("Sprawa podrzędna / powiązana", "Sprawa główna / nadrzędna"),
    "evidence": ("Powiązana dowodowo", "Powiązana dowodowo"),
    "execution": ("Egzekucja", "Sprawa będąca podstawą egzekucji"),
    "related": ("Sprawa powiązana", "Sprawa powiązana"),
    "other": ("Inne powiązanie", "Inne powiązanie"),
}


@contextlib.contextmanager
def db():
    """Zachowane API: połączenie z bazą na kontekst żądania."""
    with db_connection(DB_PATH, DATA_DIR) as con:
        yield con


def row_get(row, key: str, default=''):
    """Bezpieczny odczyt rekordów ze starszych schematów bazy."""
    if row is None:
        return default
    try:
        return row[key]
    except (KeyError, IndexError):
        return default


def log_app_exception(path: str, exc: Exception) -> None:
    return write_exception(ERROR_LOG, path, exc)

def log_slow_request(path: str, elapsed: float) -> None:
    return write_slow_request(PERF_LOG, path, elapsed)



def log_event(message: str, level: str = "INFO") -> None:
    """Lekki dziennik techniczny bez treści dokumentów i formularzy."""
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if ERROR_LOG.exists() and ERROR_LOG.stat().st_size > 5 * 1024 * 1024:
            old = ERROR_LOG.with_suffix('.log.1')
            try: old.unlink(missing_ok=True)
            except OSError: pass
            try: durable_replace(ERROR_LOG, old)
            except OSError: pass
        with ERROR_LOG.open('a', encoding='utf-8') as f:
            f.write(f"[{datetime.now().isoformat(timespec='seconds')}] {level}: {message}\n")
    except Exception as exc:
        report_failure('app.event_log', exc)


def sqlite_integrity(path: Path) -> tuple[bool, str]:
    from rk_core.safe_paths import check_db_path
    check_db_path(path)
    if not path.exists(): return False, 'brak pliku'
    if not _looks_like_sqlite(path): return False, 'nieprawidłowy nagłówek SQLite'
    try:
        con=sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=5)
        try:
            row=con.execute('PRAGMA quick_check').fetchone(); msg=str(row[0] if row else '')
            return msg.lower()=='ok', (msg or 'brak wyniku quick_check')
        finally: con.close()
    except Exception as exc:
        return False,str(exc)


def _backup_candidates_plain() -> list[Path]:
    out=[]
    for folder in (CLOSE_BACKUPS_DIR, DAILY_BACKUPS_DIR, BACKUPS_DIR):
        if folder.exists():
            try: out.extend(list(folder.glob('*.sqlite3'))+list(folder.glob('*.sqlite3.rkenc')))
            except OSError: pass
    return sorted(out,key=lambda x:x.stat().st_mtime if x.exists() else 0,reverse=True)


def recover_database_if_needed() -> str:
    """Never roll back to a database-only backup without explicit operator consent."""
    from rk_core.safe_paths import check_db_path, checked_chain, tree
    check_db_path(DB_PATH)
    if DB_PATH.exists():
        ok,reason=sqlite_integrity(DB_PATH)
        if ok:return ''
        raise RuntimeError('Uszkodzona baza: '+str(reason)+'. Użyj ODZYSKAJ_DANE.bat i pełnego snapshotu. Dane nietknięte.')
    used=VERSION_MARKER.exists() or bool(_backup_candidates_plain())
    for root in (FILES_DIR,DRAFTS_DIR):
        used=used or any(p.is_file() for p,_ in tree(root))
    if used:raise RuntimeError('Brak aktywnej bazy wcześniej używanej kancelarii. Użyj ODZYSKAJ_DANE.bat. Nie utworzono pustej bazy.')
    return ''

def _prune_encrypted_backups(folder,pattern,retention):
    # Never erase historical plaintext/failed staging automatically. Retention
    # of completed encrypted copies occurs only after a new verified write.
    # Pending restore (including uncertain staging) takes precedence over retention.
    try:
        if PENDING_RESTORE_MARKER.exists():return
        _require_empty_pending()
        from rk_core.safe_paths import checked_chain
        files=[]
        for path in folder.glob(pattern):
            checked_chain(path);files.append(path)
        for path in sorted(files,key=lambda x:x.stat().st_mtime_ns,reverse=True)[retention:]:
            try:path.unlink()
            except OSError as exc:report_failure('backup.retention_unlink',exc)
    except (OSError,RuntimeError) as exc:report_failure('backup.retention',exc)


@guarded
def create_shutdown_backup(retention: int = 30, *, prune=True) -> tuple[str,str]:
    try:
        if not DB_PATH.exists(): return '—','Brak bazy źródłowej.'
        with db() as con: secret=backup_secret_for_write(con)
        stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        dest=CLOSE_BACKUPS_DIR/f'rk_kancelaria_close_{stamp}.sqlite3.rkenc'
        result=write_encrypted_database(DB_PATH,dest,secret,encrypted_blob,decrypted_blob)
        if prune:_prune_encrypted_backups(CLOSE_BACKUPS_DIR,'rk_kancelaria_close_*.sqlite3.rkenc',max(2,int(retention)))
        return result
    except Exception as exc:
        report_failure('backup.shutdown',exc)
        return 'błąd','Nie potwierdzono zaszyfrowanej kopii przy zamknięciu. Sprawdź klucz, miejsce i dziennik.'

def _allowed_backup_by_token(token: str) -> Path | None:
    name=Path(unquote(token or '')).name
    if not name: return None
    for folder in (CLOSE_BACKUPS_DIR,DAILY_BACKUPS_DIR,BACKUPS_DIR):
        p=folder/name
        try:
            if p.is_file() and p.resolve().parent==folder.resolve(): return p
        except OSError: pass
    return None


@guarded
def schedule_backup_restore(backup_path: Path, passphrase='') -> tuple[bool,str]:
    try:
        _require_empty_pending()
        raw=read_bounded(backup_path,MAX_ENCRYPTED_DATABASE_BYTES)
        if backup_path.name.endswith('.rkenc'):
            with db() as con: raw=backup_decrypt_database(raw,con,passphrase)
        if len(raw)>MAX_DATABASE_BYTES or not raw.startswith(b'SQLite format 3\x00'):
            return False,'Nieprawidłowy lub zbyt duży obraz bazy SQLite.'
        PENDING_RESTORE_DIR.mkdir(parents=True,exist_ok=True)
        tmp=PENDING_RESTORE_DB.with_suffix('.sqlite3.tmp')
        atomic_write_bytes(tmp,raw)
        ok,why=sqlite_integrity(tmp)
        if not ok: tmp.unlink(missing_ok=True); return False,f'Wybrana kopia nie przeszła kontroli SQLite: {why}'
        hashes=verify_data_tree(tmp,FILES_DIR,DRAFTS_DIR,max_schema=SCHEMA_VERSION)
        durable_replace(tmp,PENDING_RESTORE_DB)
        atomic_write_bytes(PENDING_RESTORE_MARKER,json.dumps({'source':backup_path.name,'scheduled_at':datetime.now().isoformat(timespec='seconds'),'staged_hashes':hashes},ensure_ascii=False).encode('utf-8'))
        return True,'Kopia została zweryfikowana. Zostanie przywrócona przy następnym uruchomieniu RK KANCELARIA.'
    except Exception as exc:
        report_failure('backup.schedule_restore',exc)
        # Preserve evidence on uncertain write. No automatic deletion or overwrite.
        if PENDING_RESTORE_MARKER.exists():return False,'Stan planowania niepewny. Zachowano przygotowane pliki; sprawdź odzyskiwanie przed restartem.'
        return False,'Nie zaplanowano przywrócenia. Sprawdź hasło, integralność i pozostałości przygotowania.'


def full_snapshot_format(header: bytes) -> str:
    """Recognize the two authenticated RK containers and a nonempty ZIP.

    Classification is not authentication. Never downgrade an encrypted file
    to plaintext after a password or integrity failure.
    """
    if header.startswith(VAULT_MAGIC):return 'RKVAULT1'
    if header.startswith(b'RKENC1'):return 'RKENC1'
    if header.startswith(b'PK\x03\x04'):return 'ZIP'
    raise ValueError('Nieznany format pełnej kopii RK KANCELARIA.')


def decode_full_snapshot(raw: bytes, secret: str, *, allow_plaintext=False) -> bytes:
    kind=full_snapshot_format(raw[:8])
    if kind=='ZIP':
        if not allow_plaintext:
            raise RuntimeError('Niezaszyfrowana kopia: wymagane osobne potwierdzenie zaufanego pochodzenia.')
        return raw
    if not secret:raise RuntimeError('Podaj hasło do zaszyfrowanej kopii.')
    if kind=='RKVAULT1':
        decoded=decrypt_vault(raw,secret)
    else:
        from cryptography.fernet import InvalidToken
        try:decoded=decrypted_blob(raw,secret)
        except (InvalidToken,ValueError) as exc:
            raise ValueError('Niepoprawne hasło lub naruszona integralność kopii RKENC1.') from exc
    if full_snapshot_format(decoded[:8])!='ZIP':
        raise ValueError('Zaszyfrowany plik nie zawiera pełnego snapshotu ZIP.')
    return decoded


def offline_restore_snapshot(snapshot_path: Path, secret: str, *, allow_plaintext=False, supersede=False) -> str:
    """Explicit local restore without starting HTTP/OCR or opening the damaged DB.
    Caller must obtain user confirmation; encrypted snapshots are authenticated
    by AES-GCM (RKVAULT1) or Fernet (RKENC1). A raw ZIP requires an explicit
    opt-in (hashes are not signatures).
    """
    import rk_sync
    from rk_core.safe_paths import open_regular, checked
    snapshot_path=Path(snapshot_path)
    if snapshot_path.stat().st_size>720*1024*1024:raise RuntimeError('Kopia przekracza limit rozmiaru.')
    with open_regular(snapshot_path) as f:
        raw=f.read(720*1024*1024+1)
    if len(raw)>720*1024*1024:raise RuntimeError('Kopia przekracza limit rozmiaru.')
    raw=decode_full_snapshot(raw,secret,allow_plaintext=allow_plaintext)
    rk_sync.acquire_app_lock(DATA_DIR,'offline_rescue')
    try:
        if supersede:
            # Explicit alternate recovery; never overwrite pending staging in place.
            from rk_core.sync_atomic import rescue_full_state
            from rk_core.safe_paths import checked_chain
            checked_chain(DATA_DIR)
            if DB_PATH.exists() and sqlite_integrity(DB_PATH)[0]:
                from rk_core.db_identity import APPLICATION_ID
                with contextlib.closing(sqlite3.connect(DB_PATH.resolve().as_uri()+'?mode=ro',uri=True)) as c:
                    version=c.execute('PRAGMA user_version').fetchone()[0]; ident=c.execute('PRAGMA application_id').fetchone()[0]
                if version>SCHEMA_VERSION or ident not in (0,APPLICATION_ID):raise RuntimeError('Odmowa zastąpienia nowszej lub obcej bazy.')
            if not (pending_sync_journal(DATA_DIR) or PENDING_RESTORE_MARKER.exists()):
                raise RuntimeError('Brak wcześniejszej operacji do zastąpienia.')
            with tempfile.TemporaryDirectory(prefix='.rk_emergency_',dir=DATA_DIR) as td:
                stage=Path(td);stage_snapshot(raw,stage,SCHEMA_VERSION)
                run=rescue_full_state(DATA_DIR,stage,supersede=True)
            return 'Przywrócono pełny snapshot; poprzedni dziennik i dane w kwarantannie: '+str(run)
        if pending_sync_journal(DATA_DIR):raise RuntimeError('Najpierw dokończ poprzednią operację recovery.')
        for folder in (DATA_DIR,FILES_DIR,DRAFTS_DIR,PENDING_RESTORE_DIR):
            checked(folder,missing=True);folder.mkdir(parents=True,exist_ok=True)
        if PENDING_RESTORE_MARKER.exists():raise RuntimeError('Inne przywracanie jest już przygotowane. Nie nadpisano jego staging.')
        ok,msg=schedule_data_snapshot_restore(raw,snapshot_path.name)
        if not ok:raise RuntimeError(msg)
        return apply_pending_restore_if_any()
    finally:rk_sync.release_app_lock(DATA_DIR)



def apply_pending_restore_if_any() -> str:
    """Switch DB and attachments as one recoverable operation.

    SQLite and directories cannot be swapped in one filesystem syscall.
    Prepare everything on the same volume, back up both, then journal the
    replacement; on exception the original state is restored. Power loss
    leaves a recovery journal that prevents unsafe startup.
    """
    from rk_core.safe_paths import checked_chain, check_db_path
    checked_chain(PENDING_RESTORE_MARKER,missing=True)
    if not PENDING_RESTORE_MARKER.exists():
        return ''
    check_db_path(PENDING_RESTORE_DB)
    for folder in (PENDING_IMPORT_DOCS,PENDING_IMPORT_DRAFTS):
        checked_chain(folder,missing=True)
    if not PENDING_RESTORE_DB.exists():
        raise RuntimeError("Brak przygotowanej bazy. Dane pozostawiono bez zmian.")
    if pending_sync_journal(DATA_DIR):
        raise RuntimeError('Wykryto niedokończoną synchronizację. Przywróć jej kopię przed uruchomieniem RK KANCELARIA.')
    try:
        from rk_core.safe_paths import open_regular
        with open_regular(PENDING_RESTORE_MARKER) as f:raw_marker=f.read(32*1024*1024+1)
        if len(raw_marker)>32*1024*1024:raise RuntimeError('Znacznik przekracza limit')
        meta=json.loads(raw_marker)
        if not isinstance(meta,dict):raise ValueError('Nieprawidłowy znacznik przywracania.')
    except Exception as exc:
        raise RuntimeError('Nie można odczytać znacznika przywracania. Dane pozostawiono bez zmian.') from exc
    ok,why=sqlite_integrity(PENDING_RESTORE_DB)
    if not ok:
        raise RuntimeError('Nie przywrócono bazy: uszkodzony przygotowany snapshot: '+str(why))
    kind=meta.get('kind','backup_restore')
    if kind not in {'backup_restore','installed_import','cloud_snapshot','data_snapshot'}: raise RuntimeError('Nieznany rodzaj przywracania')
    full=kind in {'installed_import','cloud_snapshot','data_snapshot'}
    if full and (not PENDING_IMPORT_DOCS.is_dir() or not PENDING_IMPORT_DRAFTS.is_dir()):
        raise RuntimeError('Niekompletny snapshot: brak przygotowanych dokumentów lub projektów. Dane nietknięte.')
    from rk_core.sync_atomic import commit_staged, rescue_full_state
    from rk_core.recovery23 import check_pending
    pending_digest=hashlib.sha256(raw_marker).hexdigest()
    check_pending(DATA_DIR,pending_digest)
    from rk_core.file_transactions import recover_file_transactions
    from rk_core.safe_paths import copy_tree, check_db_path
    check_db_path(DB_PATH)
    if not isinstance(meta.get('staged_hashes'),dict): raise RuntimeError('Brak manifestu przygotowanego przywracania; zaplanuj je ponownie.')
    verify_data_tree(PENDING_RESTORE_DB, PENDING_IMPORT_DOCS if full else FILES_DIR, PENDING_IMPORT_DRAFTS if full else DRAFTS_DIR, max_schema=SCHEMA_VERSION, expected=meta.get('staged_hashes'))
    import rk_sync
    DATA_DIR.mkdir(parents=True,exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix='.rk_pending_stage_',dir=str(DATA_DIR)))
    try:
        staged_db=stage/'sprawnik.sqlite3'
        _sqlite_backup(PENDING_RESTORE_DB,staged_db)
        if kind=='cloud_snapshot':
            # Set Cloud state IN THE STAGED DB, before committing any files.
            with contextlib.closing(sqlite3.connect(staged_db,timeout=10)) as rawcon:
                with rawcon:
                    rawcon.execute("CREATE TABLE IF NOT EXISTS app_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL DEFAULT '',updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
                    for key,value in {
                        'cloud_last_version':str(meta.get('cloud_version') or 0),
                        'cloud_last_sync':datetime.now().isoformat(timespec='seconds'),
                    }.items():
                        rawcon.execute("INSERT INTO app_settings(key,value,updated_at) VALUES(?,?,CURRENT_TIMESTAMP) ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=CURRENT_TIMESTAMP",(key,value))
        managed=('dokumenty','projekty_pism') if full else ()
        if full:
            copy_tree(PENDING_IMPORT_DOCS,stage/'dokumenty')
            copy_tree(PENDING_IMPORT_DRAFTS,stage/'projekty_pism')
        verify_data_tree(staged_db, stage/'dokumenty' if full else FILES_DIR, stage/'projekty_pism' if full else DRAFTS_DIR,max_schema=SCHEMA_VERSION)
        # Detect damage before backup creation; do not treat permission/disk errors
        # during backup or commit as a reason to bypass normal rollback.
        damage=None
        if DB_PATH.exists():
            good,reason=sqlite_integrity(DB_PATH)
            if good:
                from rk_core.db_identity import verify_identity
                verify_identity(DB_PATH,SCHEMA_VERSION) # never overwrite an unknown/newer DB automatically
                try:
                    verify_data_tree(DB_PATH,FILES_DIR,DRAFTS_DIR,max_schema=SCHEMA_VERSION)
                    # Do not resolve old file intents before preserving the raw state.
                    from rk_core.safe_paths import tree
                    import stat
                    check_pending(DATA_DIR,pending_digest)
                    for name in ('.rk_file_transactions','.rk_draft_transactions'):
                        if any(stat.S_ISREG(st.st_mode) for _,st in tree(DATA_DIR/name)):
                            raise RuntimeError('Niedokończona transakcja plików; wymagane zachowanie kwarantanny.')
                except RuntimeError as exc:damage=exc
            else:damage=RuntimeError(reason)
        elif any(p.is_file() for root in (FILES_DIR,DRAFTS_DIR) for p in root.rglob('*')):
            damage=RuntimeError('Brak aktywnej bazy z istniejącymi plikami.')
        if damage is not None:
            if kind!='data_snapshot' or not full:
                raise RuntimeError('Uszkodzone dane: wymagany jawnie wybrany pełny snapshot lokalny.') from damage
            rescue_path=rescue_full_state(DATA_DIR,stage,pending_marker=pending_digest)
            log_event('Recovery ratunkowe: zachowano kwarantannę '+str(rescue_path),'WARNING')
        else:
            backup=rk_sync.backup_destination(DATA_DIR,'przed_pending_restore')
            commit_staged(DATA_DIR,backup,staged_db,stage,managed,rk_sync._replace_dir,sqlite_integrity,pending_marker=pending_digest)
    except Exception as exc:
        log_event('Bezpieczne przywracanie snapshotu: '+str(exc),'ERROR')
        raise RuntimeError('Nie udało się przywrócić pełnego stanu. Sprawdź dziennik synchronizacji i kopię danych: '+str(exc)) from exc
    finally:
        shutil.rmtree(stage,ignore_errors=True)
    # Only after successful DB+directory commit may the pending data be discarded.
    if PENDING_RESTORE_MARKER.exists():raise RuntimeError("Znacznik nie został skonsumowany przez recovery")
    PENDING_RESTORE_DB.unlink(missing_ok=True)
    shutil.rmtree(PENDING_IMPORT_DOCS,ignore_errors=True)
    shutil.rmtree(PENDING_IMPORT_DRAFTS,ignore_errors=True)
    if kind=='cloud_snapshot':
        message=f"Pobrano stan Cloud v{meta.get('cloud_version','?')}: {meta.get('source','serwer Cloud')}"
    elif kind=='data_snapshot':
        message=f"Przywrócono pełny snapshot: {meta.get('source','wybrany plik')}"
    elif kind=='installed_import':
        message=f"Zaimportowano dane z Installed: {meta.get('source','stara instalacja')}"
    else:
        message=f"Przywrócono backup: {meta.get('source','wybrana kopia')}"
    log_event(message,'WARNING')
    return message




def init_db() -> None:
    """Cienka fasada migracji i uruchomienia kolejki OCR."""
    if pending_sync_journal(DATA_DIR):
        raise RuntimeError('Przerwana synchronizacja! Nie otwieraj RK KANCELARIA przed odzyskaniem z kopii Data. Użyj ODZYSKAJ_DANE.bat.')
    from rk_core.draft_integrity import migrate_hashes
    from rk_core.file_transactions import recover_file_transactions
    from rk_core.safe_paths import check_db_path, tree
    check_db_path(DB_PATH)
    for root in (FILES_DIR,DRAFTS_DIR):list(tree(root))
    if DB_PATH.is_file() and DB_PATH.stat().st_size:
        with contextlib.closing(sqlite3.connect(DB_PATH)) as pre:
            objects=pre.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone()
        if objects:
            from rk_core.db_identity import verify_identity
            verify_identity(DB_PATH,SCHEMA_VERSION)
            for root in (FILES_DIR,DRAFTS_DIR): recover_file_transactions(db,root)
            with db() as c:
                vault_journal=c.execute("SELECT 1 FROM sqlite_master WHERE name='dev5_vault_journal' AND type='table'").fetchone()
            if vault_journal: recover_vault_journal(db,FILES_DIR)
            verify_data_tree(DB_PATH,FILES_DIR,DRAFTS_DIR,max_schema=SCHEMA_VERSION)
    initialize_database(lambda: migration_connection(DB_PATH, DATA_DIR, SCHEMA_VERSION), schema_version=SCHEMA_VERSION,
        ensure_smart_schema=ensure_smart_schema,
        ensure_inbox_schema=ensure_inbox_schema,
        ensure_document_hub_schema=ensure_document_hub_schema,
        ensure_action_center_schema=ensure_action_center_schema,
        ensure_correspondence_schema=ensure_correspondence_schema,
        ensure_workspace_plus_schema=ensure_workspace_plus_schema,
        ensure_case_categories_schema=ensure_case_categories_schema,
        ensure_caseflow_schema=ensure_caseflow_schema,
        reconcile_task_alerts=reconcile_task_alerts, seed_demo=seed_demo,
        extra_schema=(ensure_dev3_schema, ensure_dev4_schema, ensure_dev5_acl_schema,
                      ensure_dev5_vault_schema, ensure_ux6_schema, ensure_billing_schema, ensure_client_billing_schema, lambda con: migrate_hashes(con,DRAFTS_DIR)))
    recover_vault_journal(db,FILES_DIR)
    from rk_core.file_transactions import recover_file_transactions
    recover_file_transactions(db, FILES_DIR)
    recover_file_transactions(db, DRAFTS_DIR)
    verify_data_tree(DB_PATH,FILES_DIR,DRAFTS_DIR,max_schema=SCHEMA_VERSION)
    start_worker(Handler.rk_runtime)


def password_hash(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    if salt_hex:
        salt = bytes.fromhex(salt_hex)
    else:
        salt = secrets.token_bytes(16)
        salt_hex = salt.hex()
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS)
    return digest.hex(), salt_hex


def verify_password(password: str, expected_hash: str, salt_hex: str) -> bool:
    try:
        actual, _ = password_hash(password, salt_hex)
        return hmac.compare_digest(actual, expected_hash)
    except Exception:
        return False


def user_count() -> int:
    with db() as con:
        return con.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def normalize_username(value: str) -> str:
    """Pozwala na spacje w loginie, ale usuwa spacje skrajne i normalizuje wielokrotne odstępy."""
    value = (value or '').strip()
    value = re.sub(r"\s+", " ", value)
    return value[:80]


def valid_username(value: str) -> bool:
    value = normalize_username(value)
    if not (3 <= len(value) <= 80):
        return False
    if not any(ch.isalnum() for ch in value):
        return False
    return all(ch.isalnum() or ch in " ._@-" for ch in value)


def make_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires = datetime.fromtimestamp(time.time() + SESSION_HOURS * 3600).strftime("%Y-%m-%d %H:%M:%S")
    with db() as con:
        con.execute("DELETE FROM user_sessions WHERE expires_at < datetime('now','localtime')")
        con.execute("INSERT INTO user_sessions(token_hash,user_id,expires_at) VALUES(?,?,?)", (token_hash, user_id, expires))
    with _SESSION_CACHE_LOCK:
        _SESSION_CACHE.pop(token_hash, None)
        _SESSION_TOUCH[token_hash] = time.monotonic()
    return token


def session_user(token: str):
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = time.monotonic()
    with _SESSION_CACHE_LOCK:
        cached = _SESSION_CACHE.get(token_hash)
        if cached and now - cached[0] < SESSION_CACHE_SECONDS:
            return cached[1]
    with db() as con:
        row = con.execute("""SELECT u.* FROM user_sessions s JOIN users u ON u.id=s.user_id
            WHERE s.token_hash=? AND s.expires_at >= datetime('now','localtime') AND u.is_active=1""", (token_hash,)).fetchone()
        if row:
            user = dict(row)
            do_touch = False
            with _SESSION_CACHE_LOCK:
                last_touch = _SESSION_TOUCH.get(token_hash, 0.0)
                if now - last_touch >= SESSION_TOUCH_SECONDS:
                    _SESSION_TOUCH[token_hash] = now
                    do_touch = True
            if do_touch:
                con.execute("UPDATE user_sessions SET last_seen=CURRENT_TIMESTAMP WHERE token_hash=?", (token_hash,))
        else:
            user = None
            con.execute("DELETE FROM user_sessions WHERE token_hash=?", (token_hash,))
    with _SESSION_CACHE_LOCK:
        if user:
            _SESSION_CACHE[token_hash] = (now, user)
        else:
            _SESSION_CACHE.pop(token_hash, None)
            _SESSION_TOUCH.pop(token_hash, None)
    return user


def destroy_session(token: str) -> None:
    if not token:
        return
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with db() as con:
        con.execute("DELETE FROM user_sessions WHERE token_hash=?", (token_hash,))
    with _SESSION_CACHE_LOCK:
        _SESSION_CACHE.pop(token_hash, None)
        _SESSION_TOUCH.pop(token_hash, None)


def current_request_user():
    return getattr(_REQUEST_CONTEXT, "user", None)


def client_presence_script() -> str:
    """Skrypt obecności karty oparty o WebSocket.

    Zamknięcie karty automatycznie zrywa WebSocket, co serwer wykrywa natychmiast.
    pagehide pozostaje szybką ścieżką i miejscem końcowego autosave formularzy.
    """
    if not AUTO_SHUTDOWN:
        return ""
    return r"""
(function(){
  let tabId=sessionStorage.getItem('sprawnik_tab_id');
  if(!tabId){tabId=(crypto.randomUUID?crypto.randomUUID():String(Date.now())+'-'+Math.random());sessionStorage.setItem('sprawnik_tab_id',tabId);}
  let ws=null;
  try{
    const proto=(location.protocol==='https:'?'wss://':'ws://');
    ws=new WebSocket(proto+location.host+'/system/ws?tab='+encodeURIComponent(tabId));
  }catch(e){}
  function heartbeat(){fetch('/system/heartbeat?tab='+encodeURIComponent(tabId),{method:'GET',cache:'no-store',credentials:'same-origin'}).catch(()=>{});}
  heartbeat();
  const hb=setInterval(heartbeat,8000);
  window.addEventListener('pagehide',()=>{
    clearInterval(hb);
    try{navigator.sendBeacon('/system/closing?tab='+encodeURIComponent(tabId),'');}catch(e){}
    try{if(ws && ws.readyState<2) ws.close(1000,'karta zamknieta');}catch(e){}
  });
})();
"""


def auth_layout(title: str, body: str) -> str:
    return f"""<!doctype html><html lang='pl'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>
    <title>{esc(title)} – {APP_NAME}</title><link rel='icon' type='image/x-icon' href='/assets/rk_kancelaria.ico'>
    <style>body{{margin:0;font-family:Inter,system-ui,-apple-system,'Segoe UI',sans-serif;background:linear-gradient(145deg,#061a2b,#0a3932);min-height:100vh;display:grid;place-items:center;color:#142720}}.box{{width:min(440px,calc(100% - 32px));background:#fff;border-radius:16px;padding:28px;box-shadow:0 20px 60px rgba(0,0,0,.32);border:1px solid #d6b46a}}.brand{{text-align:center;margin-bottom:22px}}.brand img{{width:86px;height:86px;border-radius:18px;border:1px solid #d6b46a}}h1{{margin:12px 0 4px;color:#0a3932;font-family:Georgia,serif}}.sub{{color:#677b75;font-size:14px;margin-bottom:20px}}label{{display:block;font-size:12px;font-weight:700;margin:12px 0 5px;color:#405b54}}input{{width:100%;box-sizing:border-box;padding:11px;border:1px solid #cad8d2;border-radius:8px;font:inherit}}button{{width:100%;margin-top:18px;padding:11px;border:0;border-radius:8px;background:linear-gradient(135deg,#0d5b4b,#083d35);color:white;font-weight:750;cursor:pointer}}.error{{padding:10px 12px;border-radius:8px;background:#fee2e2;color:#991b1b;margin-bottom:12px}}.note{{padding:10px 12px;border-radius:8px;background:#f7edcf;color:#76591f;margin-bottom:12px;font-size:13px}}.author{{text-align:center;color:#8b7a50;font-size:11px;margin-top:20px;letter-spacing:.04em}}</style></head><body><div class='box'><div class='brand'><img src='/assets/rk_kancelaria_logo.png' alt='RK'><h1>{APP_NAME}</h1><div class='sub'>Baza spraw · v{VERSION}</div></div>{body}<div class='author'>AUTOR PROGRAMU · {APP_AUTHOR}</div></div><script>{client_presence_script()}</script></body></html>"""

def seed_demo(con: sqlite3.Connection) -> None:
    """Fikcyjne dane demonstracyjne, wyłącznie po świadomym włączeniu demo."""
    cases = [
        ("I C 123/26", "Przykładowa sprawa o zapłatę", "Sąd Rejonowy", "cywilna", "Zapłata wynikająca z umowy", "active", "Sprawdzić dokumenty", "Wyłącznie fikcyjny przykład."),
        ("III RC 456/26", "Przykładowa sprawa rodzinna", "Sąd Rejonowy", "rodzinna", "Świadczenia alimentacyjne", "waiting", "Oczekiwać na korespondencję", "Wyłącznie fikcyjny przykład."),
    ]
    con.executemany(
        "INSERT INTO cases(signature,title,court,category,subject,status,next_step,notes) VALUES(?,?,?,?,?,?,?,?)",
        cases,
    )

























def set_case_tags(con: sqlite3.Connection, case_id: int, raw: str) -> None:
    con.execute("DELETE FROM case_tags WHERE case_id=?", (case_id,))
    for name in parse_tags(raw):
        row=con.execute("SELECT id FROM tags WHERE name=? COLLATE NOCASE", (name,)).fetchone()
        tag_id=row[0] if row else con.execute("INSERT INTO tags(name) VALUES(?)", (name,)).lastrowid
        con.execute("INSERT OR IGNORE INTO case_tags(case_id,tag_id) VALUES(?,?)", (case_id,tag_id))
    con.execute("DELETE FROM tags WHERE id NOT IN (SELECT DISTINCT tag_id FROM case_tags)")




def _change_value(value, limit: int = 140) -> str:
    if value is None or str(value) == '':
        return '—'
    text = str(value).replace('\r', ' ').replace('\n', ' ↵ ').strip()
    if len(text) > limit:
        text = text[:limit-1] + '…'
    return f'„{text}”'


def describe_changes(old, new_values: dict, labels: dict[str, str], *, compact_fields: set[str] | None = None) -> str:
    """Czytelny diff do historii zmian. Jedna linia = jedno pole, co ułatwia scalanie autosave."""
    if not old:
        return ''
    compact_fields = compact_fields or set()
    lines = []
    for field, label in labels.items():
        try:
            before = row_get(old, field, '')
        except Exception:
            before = ''
        after = new_values.get(field, '')
        if str(before or '') == str(after or ''):
            continue
        if field in compact_fields:
            btxt = str(before or '')
            atxt = str(after or '')
            lines.append(f"• {label}: zmieniono ({len(btxt)} → {len(atxt)} znaków)")
        else:
            lines.append(f"• {label}: {_change_value(before)} → {_change_value(after)}")
    return '\n'.join(lines)


def _merge_audit_descriptions(previous: str, current: str) -> str:
    """Scal autosave: zachowaj pierwotne 'przed' i najnowsze 'po' dla każdego pola."""
    previous = (previous or '').strip()
    current = (current or '').strip()
    if not previous:
        return current
    if not current or current == previous:
        return previous
    lines = []
    by_label: dict[str, int] = {}
    change_re = re.compile(r'^• ([^:]+): (.+?) → (.+)$')

    def add(line: str):
        line = line.strip()
        if not line:
            return
        m = change_re.match(line)
        if not m:
            if line not in lines:
                lines.append(line)
            return
        label, before, after = m.groups()
        if label in by_label:
            idx = by_label[label]
            old_match = change_re.match(lines[idx])
            original_before = old_match.group(2) if old_match else before
            lines[idx] = f"• {label}: {original_before} → {after}"
        else:
            by_label[label] = len(lines)
            lines.append(line)

    for line in previous.splitlines():
        add(line)
    for line in current.splitlines():
        add(line)
    return '\n'.join(lines)


def audit_target_html(row) -> str:
    """Odnośnik z historii bezpośrednio do zmienionego elementu, gdy ma sens."""
    et = str(row_get(row, 'entity_type', '') or '')
    try:
        eid = int(row_get(row, 'entity_id', 0) or 0)
    except Exception:
        eid = 0
    try:
        cid = int(row_get(row, 'case_id', 0) or 0)
    except Exception:
        cid = 0
    action = str(row_get(row, 'action', '') or '')
    if not eid or 'Usunięto' in action:
        return ''
    if et == 'document':
        return f"<a class='btn small' href='/document/{eid}/open'>Otwórz dokument</a>"
    if et == 'writing_project':
        return f"<a class='btn small' href='/draft/{eid}'>Otwórz projekt pisma</a>"
    if et == 'task':
        return f"<a class='btn small' href='/task/{eid}/edit'>Otwórz zadanie</a>"
    if et == 'process_event' and cid:
        return f"<a class='btn small' href='/case/{cid}/history#process'>Otwórz historię procesu</a>"
    if et == 'case' and cid:
        return f"<a class='btn small' href='/case/{cid}'>Otwórz sprawę</a>"
    if cid:
        return f"<a class='btn small' href='/case/{cid}'>Otwórz sprawę</a>"
    return ''


def audit_description_html(value: str) -> str:
    return esc(value or '').replace('\n', '<br>')


def full_sqlite_integrity(path: Path) -> tuple[bool, str]:
    """Pełniejsza kontrola niż quick_check; używana ręcznie z ekranu Recovery."""
    if not path.exists():
        return False, 'brak pliku'
    if not _looks_like_sqlite(path):
        return False, 'nieprawidłowy nagłówek SQLite'
    try:
        con=sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=30)
        try:
            rows=con.execute('PRAGMA integrity_check').fetchall()
            messages=[str(r[0]) for r in rows]
            ok=(len(messages)==1 and messages[0].lower()=='ok')
            return ok, ('ok' if ok else '; '.join(messages[:25]))
        finally:
            con.close()
    except Exception as exc:
        return False, str(exc)


def draft_template_context(con: sqlite3.Connection, case_id: int | None, author: str='') -> dict[str,str]:
    ctx={
        'DATA': date.today().strftime('%d.%m.%Y'),
        'PEŁNOMOCNIK': author or APP_AUTHOR,
        'SĄD':'', 'SYGNATURA':'', 'SYGNATURA_WEWNĘTRZNA':'', 'KLIENT':'',
        'TYTUŁ_SPRAWY':'', 'PRZEDMIOT':'', 'STRONY':'', 'UCZESTNICY':''
    }
    if not case_id:
        return ctx
    c=con.execute('SELECT * FROM cases WHERE id=?',(case_id,)).fetchone()
    if not c:
        return ctx
    parties=con.execute('SELECT name,role FROM parties WHERE case_id=? ORDER BY id',(case_id,)).fetchall()
    party_text='; '.join((f"{x['name']} ({x['role']})" if x['role'] else x['name']) for x in parties)
    ctx.update({
        'SĄD': (c['court'] or '') + ((' · '+c['department']) if c['department'] else ''),
        'SYGNATURA': primary_signature_text(case_id,c['signature'],c['internal_signature']),
        'SYGNATURA_WEWNĘTRZNA': c['internal_signature'] or '',
        'KLIENT': c['client'] or '',
        'TYTUŁ_SPRAWY': c['title'] or '',
        'PRZEDMIOT': c['subject'] or '',
        'STRONY': party_text,
        'UCZESTNICY': party_text,
    })
    return ctx


def fill_draft_template(content: str, context: dict[str,str]) -> str:
    text=content or ''
    for key,value in context.items():
        text=text.replace('{{'+key+'}}', value or '')
    return text


def save_draft_version(con: sqlite3.Connection, project_id: int, author: str, change_note: str='', *, tx=None) -> int | None:
    d=con.execute('SELECT * FROM writing_projects WHERE id=?',(project_id,)).fetchone()
    if not d:
        return None
    n=int(con.execute('SELECT COALESCE(MAX(version_no),0)+1 FROM draft_versions WHERE project_id=?',(project_id,)).fetchone()[0])
    from rk_core.draft_integrity import verify_attachment
    version_hash=verify_attachment(DRAFTS_DIR,d['stored_name'],d['file_hash'])
    version_stored=''
    if d['stored_name']:
        src=DRAFTS_DIR/d['stored_name']
        if not src.is_file(): raise RuntimeError('Brak pliku projektu; nie zapisano wersji.')
        if tx is None: raise RuntimeError('Wersjonowanie pliku wymaga transakcji.')
        vdir=DRAFTS_DIR/f'wersje_{project_id}'
        vname=f"v{n:03d}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{safe_filename(d['original_name'] or src.name)}"
        tx.copy(src,vdir/vname); version_stored=f'wersje_{project_id}/{vname}'
        verify_attachment(DRAFTS_DIR,version_stored,version_hash)
    cur=con.execute("INSERT INTO draft_versions(project_id,version_no,title,doc_type,status,due_date,content,notes,stored_name,original_name,change_note,created_by,file_hash) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (project_id,n,d['title'],d['doc_type'],d['status'],d['due_date'],d['content'],d['notes'],version_stored,d['original_name'],change_note,author,version_hash))
    return cur.lastrowid


def save_document_file_version(con: sqlite3.Connection, document_id: int, author: str, *, tx=None) -> int | None:
    """Zachowaj poprzedni plik przed podmianą; metadane nie wskazują na usunięty plik."""
    d=con.execute('SELECT * FROM documents WHERE id=?',(document_id,)).fetchone()
    if not d or not d['stored_name']:
        return None
    src=FILES_DIR/f"sprawa_{d['case_id']}"/d['stored_name']
    if not src.is_file():
        return None
    n=int(con.execute('SELECT COALESCE(MAX(version_no),0)+1 FROM document_versions WHERE document_id=?',(document_id,)).fetchone()[0])
    version_dir=FILES_DIR/f"sprawa_{d['case_id']}"/f"wersje_dokumentu_{document_id}"
    version_dir.mkdir(parents=True,exist_ok=True)
    original=safe_filename(d['original_name'] or src.name)
    vname=f"v{n:03d}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{original}"
    dst=version_dir/vname
    if tx is None: shutil.copy2(src,dst)
    else: tx.copy(src,dst)
    stored=f"wersje_dokumentu_{document_id}/{vname}"
    cur=con.execute("""INSERT INTO document_versions(document_id,version_no,stored_name,original_name,file_hash,title,description,created_by)
                       VALUES(?,?,?,?,?,?,?,?)""",(document_id,n,stored,d['original_name'],d['file_hash'],d['title'],d['description'],author))
    return cur.lastrowid


def create_data_snapshot_zip() -> tuple[bytes,str]:
    stamp=datetime.now().strftime('%Y%m%d_%H%M%S')
    raw=capture_snapshot(db_path=DB_PATH,data_dir=DATA_DIR,files_dir=FILES_DIR,drafts_dir=DRAFTS_DIR,
        sqlite_backup=None,version=VERSION,schema_version=SCHEMA_VERSION,
        stamp=datetime.now().isoformat(timespec='seconds'),temporary_name=f'.snapshot_{uuid.uuid4().hex}.sqlite3')
    return raw,f'RK_KANCELARIA_snapshot_{stamp}.zip'


def ensure_full_daily_backup(refresh=False):
    """Authenticated full backup; verify before replacing a recovery point."""
    with data_guard():
        try:
            with db() as con: secret=backup_secret_for_write(con)
            folder=DATA_DIR/'backup_pelny'
            day=date.today().isoformat()
            dest=folder/f'rk_full_{day}.zip.rkenc'
            existing=sorted(folder.glob(f'rk_full_{day}*.zip.rkenc'),key=lambda p:p.stat().st_mtime_ns,reverse=True)
            if existing and not refresh:
                try:
                    candidate=existing[0]
                    raw=decrypt_vault(read_bounded(candidate,720*1024*1024),secret)
                    with zipfile.ZipFile(io.BytesIO(raw)) as z:
                        validate_snapshot_members(z)
                        verify_snapshot_manifest(z,json.loads(z.read('snapshot.json')),allow_legacy=False)
                    return 'OK',str(candidate)
                except Exception as exc:report_failure('backup.full_reuse',exc)
            if dest.exists():dest=folder/f'rk_full_{day}_{datetime.now().strftime("%H%M%S_%f")}.zip.rkenc'
            raw,_=create_data_snapshot_zip()
            encrypted=encrypt_vault(raw,secret)
            if decrypt_vault(encrypted,secret)!=raw:raise RuntimeError('Weryfikacja szyfrowania pełnej kopii nie powiodła się')
            checked_write(dest,encrypted)
            _prune_encrypted_backups(folder,'rk_full_*.zip.rkenc',7)
            return 'OK',str(dest)
        except Exception as exc:
            report_failure('backup.full',exc)
            return 'błąd','Nie potwierdzono pełnej zaszyfrowanej kopii. Sprawdź klucz, miejsce i dziennik.'


def cloud_config(con: sqlite3.Connection) -> dict[str,str]:
    return {
        'url':(os.getenv('RK_CLOUD_URL','').strip() or settings_get(con,'cloud_url','')),
        'office_id':(os.getenv('RK_CLOUD_OFFICE_ID','').strip() or settings_get(con,'cloud_office_id','default')),
        'token':(os.getenv('RK_CLOUD_TOKEN','').strip() or settings_get(con,'cloud_token','')),
        'last_sync':settings_get(con,'cloud_last_sync',''),
        'last_version':settings_get(con,'cloud_last_version','0'),
    }



@guarded
def schedule_data_snapshot_restore(raw: bytes, source: str='snapshot', cloud_version: int=0) -> tuple[bool,str]:
    """Zweryfikuj pełny snapshot i przygotuj bezpieczne przełączenie po restarcie."""
    try:_require_empty_pending()
    except Exception as exc:return False,str(exc)
    if PENDING_RESTORE_MARKER.exists():
        return False,'Przywrócenie jest już zaplanowane. Uruchom program ponownie.'
    staging_started=False
    try:
        if len(raw)>512*1024*1024: return False,'Archiwum snapshotu przekracza limit 512 MB.'
        z=zipfile.ZipFile(io.BytesIO(raw),'r')
        validate_snapshot_members(z)
        if z.getinfo('sprawnik.sqlite3').file_size>1024*1024*1024:
            return False,'Baza w snapshot przekracza limit 1 GB.'
        names=set(z.namelist())
        if 'snapshot.json' not in names or 'sprawnik.sqlite3' not in names:
            return False,'Snapshot nie zawiera snapshot.json i sprawnik.sqlite3.'
        meta=json.loads(z.read('snapshot.json').decode('utf-8'))
        if meta.get('format')!='RK-KANCELARIA-DATA-SNAPSHOT':
            return False,'Nieprawidłowy format snapshotu RK KANCELARIA.'
        verify_snapshot_manifest(z,meta,allow_legacy=False)
        try: source_schema=int(meta.get('schema_version') or 0)
        except Exception: source_schema=0
        if source_schema>SCHEMA_VERSION:
            return False,f'Snapshot korzysta z nowszego schematu ({source_schema}) niż ta aplikacja ({SCHEMA_VERSION}). Najpierw zaktualizuj RK KANCELARIA.'
        PENDING_RESTORE_DIR.mkdir(parents=True,exist_ok=True)
        tmp=PENDING_RESTORE_DB.with_suffix('.sqlite3.tmp')
        if PENDING_RESTORE_DB.exists() or tmp.exists() or any(folder.exists() and (not folder.is_dir() or any(folder.iterdir())) for folder in (PENDING_IMPORT_DOCS,PENDING_IMPORT_DRAFTS)):
            return False,'Pozostały pliki wcześniejszego przygotowania. Zachowano je do ręcznej weryfikacji.'
        staging_started=True
        atomic_write_bytes(tmp,z.read('sprawnik.sqlite3'))
        ok,why=sqlite_integrity(tmp)
        if not ok:
            tmp.unlink(missing_ok=True); return False,f'Baza ze snapshotu nie przeszła quick_check: {why}'
        verify_restorable_database(tmp,names,meta.get('file_sha256'),max_schema=SCHEMA_VERSION)
        durable_replace(tmp,PENDING_RESTORE_DB)
        shutil.rmtree(PENDING_IMPORT_DOCS,ignore_errors=True); shutil.rmtree(PENDING_IMPORT_DRAFTS,ignore_errors=True)
        PENDING_IMPORT_DOCS.mkdir(parents=True,exist_ok=True); PENDING_IMPORT_DRAFTS.mkdir(parents=True,exist_ok=True)
        total_unpacked=0
        max_unpacked=2*1024*1024*1024
        for info in z.infolist():
            name=info.filename.replace('\\','/')
            if info.is_dir(): continue
            if name.startswith('dokumenty/'):
                rel=name[len('dokumenty/'):]
                root=PENDING_IMPORT_DOCS
            elif name.startswith('projekty_pism/'):
                rel=name[len('projekty_pism/'):]
                root=PENDING_IMPORT_DRAFTS
            else:
                continue
            if not rel or ':' in rel or rel.startswith('/') or any(x in ('..','.', '') for x in rel.split('/')):
                raise ValueError('Niedozwolona ścieżka w snapshot.')
            if info.file_size>256*1024*1024:
                raise ValueError('Za duży pojedynczy załącznik w snapshot.')
            parts=[x for x in Path(rel).parts if x not in {'','.','..'}]
            if not parts or any('/' in x or '\\' in x for x in parts): continue
            total_unpacked += int(info.file_size or 0)
            if total_unpacked>max_unpacked:
                raise ValueError('Snapshot po rozpakowaniu przekracza limit bezpieczeństwa 2 GB.')
            dest=root.joinpath(*parts)
            dest.parent.mkdir(parents=True,exist_ok=True)
            atomic_write_bytes(dest,z.read(info))
        staged_hashes=verify_data_tree(PENDING_RESTORE_DB,PENDING_IMPORT_DOCS,PENDING_IMPORT_DRAFTS,max_schema=SCHEMA_VERSION,expected=meta['file_sha256'])
        marker={
            'staged_hashes':staged_hashes,
            'kind':'cloud_snapshot' if cloud_version else 'data_snapshot',
            'source':source,'scheduled_at':datetime.now().isoformat(timespec='seconds'),
            'cloud_version':int(cloud_version or 0), 'schema_version':source_schema,
        }
        atomic_write_bytes(PENDING_RESTORE_MARKER,json.dumps(marker,ensure_ascii=False).encode('utf-8'))
        return True,'Snapshot został zweryfikowany. Przełączenie bazy, dokumentów i projektów nastąpi po ponownym uruchomieniu RK KANCELARIA.'
    except Exception as exc:
        log_event(f'Planowanie snapshot restore: {exc}','ERROR')
        # A published marker is evidence of a scheduled operation. Never delete its data.
        if PENDING_RESTORE_MARKER.exists():
            report_failure('snapshot.marker_published', exc)
            return False,'Stan planowania niepewny. Zachowano znacznik i pliki; sprawdź odzyskiwanie przed restartem.'
        if not staging_started: return False,str(exc)
        failed=False
        for candidate in (PENDING_RESTORE_DB,PENDING_RESTORE_DB.with_suffix('.sqlite3.tmp'),PENDING_IMPORT_DOCS,PENDING_IMPORT_DRAFTS):
            try:
                if candidate.is_dir() and not candidate.is_symlink(): shutil.rmtree(candidate)
                else: candidate.unlink(missing_ok=True)
            except OSError as cleanup_error:
                failed=True; report_failure('snapshot.cleanup',cleanup_error)
        return False,str(exc)+(' — nie udało się usunąć wszystkich plików przygotowania; wymagane sprawdzenie.' if failed else '')

def immutable_audit(con: sqlite3.Connection, case_id: int | None, entity_type: str, entity_id: int | None,
                    action: str, description: str, author: str) -> None:
    """Append-only technical log. Application code has no delete/update path for this table."""
    u=current_request_user()
    username=(u['username'] if u else '') if u is not None else ''
    uid=(u['id'] if u else None) if u is not None else None
    remote=getattr(_REQUEST_CONTEXT,'remote_addr','') or ''
    con.execute("INSERT INTO immutable_audit(case_id,entity_type,entity_id,action,description,author,username,user_id,remote_addr) VALUES(?,?,?,?,?,?,?,?,?)",
                (case_id,entity_type[:80],entity_id,action[:120],description[:2000],(author or '')[:120],str(username)[:120],uid,str(remote)[:120]))


def audit(con: sqlite3.Connection, case_id: int | None, entity_type: str, entity_id: int | None,
          action: str, description: str, author: str) -> None:
    """Readable activity history + immutable technical audit.

    Ordinary history coalesces repeated autosave entries. Technical audit is always append-only.
    """
    author=(author or '').strip()
    immutable_audit(con,case_id,entity_type,entity_id,action,description,author)
    now=datetime.now()
    last=con.execute("SELECT id,created_at,description FROM audit_log WHERE case_id IS ? AND entity_type=? AND entity_id IS ? AND action=? AND author=? ORDER BY id DESC LIMIT 1",
                     (case_id,entity_type,entity_id,action,author)).fetchone()
    if last:
        try:
            last_dt=datetime.strptime(last['created_at'][:19],'%Y-%m-%d %H:%M:%S')
            if (now-last_dt).total_seconds() <= 45:
                merged=_merge_audit_descriptions(last['description'] or '',description)
                con.execute("UPDATE audit_log SET description=?,created_at=CURRENT_TIMESTAMP WHERE id=?",(merged[:1800],last['id']))
                return
        except Exception as exc:
            report_failure("audit.merge",exc)
    con.execute("INSERT INTO audit_log(case_id,entity_type,entity_id,action,description,author) VALUES(?,?,?,?,?,?)",
                (case_id,entity_type,entity_id,action[:80],description[:1800],author[:120]))


def case_read_only(con: sqlite3.Connection, case_id: int) -> bool:
    # „Zakończona” jest statusem organizacyjnym i przenosi sprawę do archiwum.
    # Nie może jednak blokować poprawiania danych, dokumentów ani załączników.
    return False


def entity_display(row) -> str:
    if not row: return ''
    return (row['display_name'] or row['company_name'] or ((row['first_name'] or '')+' '+(row['last_name'] or '')).strip()).strip()


def conflict_rows(con: sqlite3.Connection, entity_id: int, intended_role: str, exclude_case_id: int|None=None):
    intended=(intended_role or '').casefold()
    opposite_terms=('przeciwn','pozw','oskarż','uczestnik przeciwny','zobowiąz') if ('klient' in intended or 'wnioskod' in intended or 'powód' in intended) else ('klient','powód','wnioskod','reprezent')
    rows=con.execute("""SELECT ce.*,c.title,c.signature,c.internal_signature,c.status
        FROM case_entities ce JOIN cases c ON c.id=ce.case_id
        WHERE ce.entity_id=? AND (? IS NULL OR ce.case_id<>?) ORDER BY c.status='closed',c.id DESC""",
        (entity_id,exclude_case_id,exclude_case_id)).fetchall()
    conflicts=[]
    for r in rows:
        role=(r['role'] or '').casefold()
        if any(term in role for term in opposite_terms): conflicts.append(r)
    return conflicts




def find_tesseract() -> str:
    """Znajdź lokalny silnik Tesseract. Można wymusić ścieżkę przez RK_TESSERACT_CMD."""
    env=(os.getenv('RK_TESSERACT_CMD','') or '').strip()
    candidates=[]
    if env: candidates.append(env)
    found=shutil.which('tesseract')
    if found: candidates.append(found)
    if os.name=='nt':
        pf=os.getenv('PROGRAMFILES','C:/Program Files')
        pfx86=os.getenv('PROGRAMFILES(X86)','C:/Program Files (x86)')
        local=os.getenv('LOCALAPPDATA','')
        candidates += [
            str(OCR_DIR/'Tesseract-OCR'/'tesseract.exe'),
            str(OCR_DIR/'tesseract.exe'),
            str(Path(pf)/'Tesseract-OCR'/'tesseract.exe'),
            str(Path(pfx86)/'Tesseract-OCR'/'tesseract.exe'),
            str(Path(local)/'Programs'/'Tesseract-OCR'/'tesseract.exe') if local else '',
        ]
    for c in candidates:
        if c and Path(c).is_file(): return str(Path(c))
    return ''


def tesseract_languages(cmd: str) -> set[str]:
    if not cmd: return set()
    try:
        args=[cmd,'--list-langs']
        if OCR_TESSDATA_DIR.is_dir() and any(OCR_TESSDATA_DIR.glob('*.traineddata')):
            args += ['--tessdata-dir', str(OCR_TESSDATA_DIR)]
        cp=subprocess.run(args,capture_output=True,text=True,timeout=8,creationflags=(subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0))
        return {x.strip() for x in (cp.stdout or '').splitlines() if x.strip() and not x.lower().startswith('list of available')}
    except Exception:
        return set()


def ocr_language_for(cmd: str) -> str:
    requested=(os.getenv('RK_OCR_LANG','pol+eng') or 'pol+eng').strip()
    available=tesseract_languages(cmd)
    if not available: return requested
    wanted=[x for x in requested.split('+') if x in available]
    if wanted: return '+'.join(wanted)
    if 'pol' in available: return 'pol'
    if 'eng' in available: return 'eng'
    return sorted(available)[0] if available else requested


def _run_tesseract_on_file(cmd: str, image_path: Path, lang: str) -> str:
    args=[cmd,str(image_path),'stdout','-l',lang,'--psm','6']
    if OCR_TESSDATA_DIR.is_dir() and any(OCR_TESSDATA_DIR.glob('*.traineddata')):
        args += ['--tessdata-dir', str(OCR_TESSDATA_DIR)]
    try:
        cp=subprocess.run(args,capture_output=True,text=True,encoding='utf-8',errors='ignore',timeout=30,creationflags=(subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0))
        return cp.stdout or '' if cp.returncode==0 else ''
    except Exception:
        return ''


def extract_document_text(filename: str, data: bytes, force_ocr: bool=False) -> tuple[str,int,str,str]:
    """Kompatybilność interfejsu; obsługę formatów realizuje moduł dokumentów."""
    return _extract_document_text(filename, data, force_ocr,
        find_tesseract=find_tesseract, ocr_language_for=ocr_language_for,
        run_tesseract=_run_tesseract_on_file)


def update_document_index(con: sqlite3.Connection, document_id: int, data: bytes|None=None, force_ocr: bool=False) -> None:
    """Compatibility entry point: persist a job, never run OCR in the request."""
    queue_document(con, document_id, force_ocr)


def enqueue_document_index(document_id: int, force_ocr: bool=False) -> None:
    with data_guard(), db() as con:
        queue_document(con, document_id, force_ocr)
    start_worker(Handler.rk_runtime)


def index_pending_documents(limit: int=500) -> tuple[int,int]:
    """Return number queued and failed, not completed OCR operations."""
    with data_guard(), db() as con:
        rows=con.execute("SELECT id FROM documents WHERE stored_name<>'' AND (indexed_at='' OR indexed_at IS NULL OR file_hash='') ORDER BY id LIMIT ?",(limit,)).fetchall()
        for r in rows: queue_document(con,r['id'])
    if rows:start_worker(Handler.rk_runtime)
    return len(rows),0



def fulltext_document_search(con: sqlite3.Connection, query: str, limit: int=100):
    q=(query or '').strip()
    if not q: return []
    try:
        # Quote individual terms to keep user input safe for FTS syntax.
        terms=[x for x in re.findall(r'[\wąćęłńóśźżĄĆĘŁŃÓŚŹŻ.-]+',q) if x]
        fts=' AND '.join('"'+x.replace('"','')+'"' for x in terms) or '"'+q.replace('"','')+'"'
        return con.execute("""SELECT d.*,c.title case_title,c.signature,c.internal_signature,
               snippet(document_fts,4,'⟦','⟧',' … ',18) hit_snippet
               FROM document_fts JOIN documents d ON d.id=document_fts.document_id JOIN cases c ON c.id=d.case_id
               WHERE document_fts MATCH ? ORDER BY rank LIMIT ?""",(fts,limit)).fetchall()
    except sqlite3.DatabaseError:
        like=f"%{q}%"
        return con.execute("""SELECT d.*,c.title case_title,c.signature,c.internal_signature,
               substr(d.extracted_text,max(1,instr(lower(d.extracted_text),lower(?))-120),360) hit_snippet
               FROM documents d JOIN cases c ON c.id=d.case_id WHERE d.extracted_text LIKE ? OR d.title LIKE ? OR d.original_name LIKE ? LIMIT ?""",(q,like,like,like,limit)).fetchall()


def settings_get(con: sqlite3.Connection,key: str,default: str='') -> str:
    r=con.execute("SELECT value FROM app_settings WHERE key=?",(key,)).fetchone()
    return r['value'] if r else default


def settings_set(con: sqlite3.Connection,key: str,value: str) -> None:
    con.execute("INSERT INTO app_settings(key,value,updated_at) VALUES(?,?,CURRENT_TIMESTAMP) ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=CURRENT_TIMESTAMP",(key,value))


def _dpapi_protect(data: bytes) -> bytes:
    if os.name!='nt': return b''
    class DATA_BLOB(ctypes.Structure): _fields_=[('cbData',wintypes.DWORD),('pbData',ctypes.POINTER(ctypes.c_byte))]
    buf=ctypes.create_string_buffer(data); inb=DATA_BLOB(len(data),ctypes.cast(buf,ctypes.POINTER(ctypes.c_byte))); outb=DATA_BLOB()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(inb),'RK KANCELARIA',None,None,None,0,ctypes.byref(outb)): return b''
    try: return ctypes.string_at(outb.pbData,outb.cbData)
    finally: ctypes.windll.kernel32.LocalFree(outb.pbData)


def _dpapi_unprotect(data: bytes) -> bytes:
    if os.name!='nt': return b''
    class DATA_BLOB(ctypes.Structure): _fields_=[('cbData',wintypes.DWORD),('pbData',ctypes.POINTER(ctypes.c_byte))]
    buf=ctypes.create_string_buffer(data); inb=DATA_BLOB(len(data),ctypes.cast(buf,ctypes.POINTER(ctypes.c_byte))); outb=DATA_BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(inb),None,None,None,None,0,ctypes.byref(outb)): return b''
    try: return ctypes.string_at(outb.pbData,outb.cbData)
    finally: ctypes.windll.kernel32.LocalFree(outb.pbData)


def _new_backup_verifier(secret):
    salt=secrets.token_bytes(16)
    value=hashlib.pbkdf2_hmac('sha256',secret.encode('utf-8'),salt,600000)
    return 'pbkdf2-sha256$600000$'+salt.hex()+'$'+value.hex()


def _backup_verifier_matches(verifier,secret):
    if not verifier:return True
    if re.fullmatch(r'[0-9a-f]{64}',verifier):
        return hmac.compare_digest(verifier,hashlib.sha256(('RK-KANCELARIA:'+secret).encode()).hexdigest())
    parts=verifier.split('$')
    if len(parts)!=4 or parts[:2]!=['pbkdf2-sha256','600000'] or not re.fullmatch(r'[0-9a-f]{32}',parts[2]) or not re.fullmatch(r'[0-9a-f]{64}',parts[3]):return False
    value=hashlib.pbkdf2_hmac('sha256',secret.encode('utf-8'),bytes.fromhex(parts[2]),600000)
    return hmac.compare_digest(value,bytes.fromhex(parts[3]))


def _dpapi_file_bytes(path, *, missing=False):
    from rk_core.safe_paths import checked_chain
    state=checked_chain(path,missing=missing)
    if state is None:return b''
    return read_bounded(path,1024*1024)


def _write_dpapi_file(path,protected):
    from rk_core.safe_paths import checked_chain
    checked_chain(path,missing=True)
    if not protected or len(protected)>1024*1024:raise ValueError('Nieprawidłowy chroniony klucz DPAPI')
    atomic_write_bytes(path,protected)
    if _dpapi_file_bytes(path)!=protected:raise OSError('Nie potwierdzono chronionego klucza DPAPI')


def _archive_dpapi_key(protected):
    if not protected:return
    path=BACKUP_KEY_FILE.with_name(BACKUP_KEY_FILE.name+'.history.'+hashlib.sha256(protected).hexdigest())
    prior=_dpapi_file_bytes(path,missing=True)
    if prior and prior!=protected:raise RuntimeError('Niezgodna historia DPAPI')
    if not prior:_write_dpapi_file(path,protected)


def backup_secret_for_write(con, *, upgrade=True):
    secret=backup_secret(con)
    if len(secret)<12:raise RuntimeError('Nie ma dostępnego klucza backupu (minimum 12 znaków). Nie utworzono jawnej kopii.')
    verifier=settings_get(con,'backup_key_verifier','')
    if not _backup_verifier_matches(verifier,secret):
        raise RuntimeError('Klucz środowiskowy nie zgadza się z zapisanym weryfikatorem. Potwierdź zmianę w Bezpieczeństwie.')
    if upgrade and not verifier.startswith('pbkdf2-sha256$'):settings_set(con,'backup_key_verifier',_new_backup_verifier(secret))
    return secret


def backup_decrypt_database(raw,con,passphrase=''):
    from cryptography.fernet import InvalidToken
    if passphrase:
        return decrypted_blob(raw,passphrase)
    candidates=[]
    current=backup_secret(con)
    if current:candidates.append(current)
    if os.name=='nt':
        paths=[BACKUP_KEY_FILE.with_name(BACKUP_KEY_FILE.name+'.previous')]
        # Bounded automatic attempts. Explicit historical password remains available.
        paths.extend(sorted(BACKUP_KEY_FILE.parent.glob(BACKUP_KEY_FILE.name+'.history.*'))[-8:])
        for path in paths:
            try:
                protected=_dpapi_file_bytes(path,missing=True)
                if protected:
                    secret=_dpapi_unprotect(protected).decode('utf-8')
                    if secret and secret not in candidates:candidates.append(secret)
            except Exception as exc:report_failure('backup.history_read',exc)
    for secret in candidates:
        try:return decrypted_blob(raw,secret)
        except (InvalidToken,ValueError):continue
    raise ValueError('Nie uwierzytelniono kopii. Podaj hasło właściwe dla tej kopii.')


def backup_secret_standalone() -> str:
    env=os.getenv('RK_BACKUP_KEY','').strip()
    if env: return env
    if os.name=='nt' and BACKUP_KEY_FILE.is_file():
        try: return _dpapi_unprotect(_dpapi_file_bytes(BACKUP_KEY_FILE)).decode('utf-8')
        except Exception as exc:
            report_failure('backup.standalone_key',exc)
            return ''
    return ''


def backup_secret(con: sqlite3.Connection) -> str:
    env=os.getenv('RK_BACKUP_KEY','').strip()
    if env: return env
    blob=settings_get(con,'backup_key_dpapi','')
    if blob and os.name=='nt':
        try:
            protected=base64.b64decode(blob,validate=True)
            secret=_dpapi_unprotect(protected).decode('utf-8')
            if not secret: raise ValueError('DPAPI zwróciło pusty klucz')
            verifier=settings_get(con,'backup_key_verifier','')
            if verifier and not _backup_verifier_matches(verifier,secret):
                raise ValueError('Niezgodny weryfikator klucza')
            # The database is authoritative when readable. Repair missing OR stale sidecar.
            if _dpapi_file_bytes(BACKUP_KEY_FILE,missing=True)!=protected:
                old=_dpapi_file_bytes(BACKUP_KEY_FILE,missing=True)
                if old:_archive_dpapi_key(old)
                _write_dpapi_file(BACKUP_KEY_FILE,protected)
            if _dpapi_file_bytes(BACKUP_KEY_FILE)!=protected:
                raise OSError('Nie potwierdzono kopii DPAPI')
            return secret
        except Exception as exc:
            report_failure('backup.key_read_or_repair',exc)
            log_event('Klucz backupu lub jego kopia DPAPI nie są dostępne/spójne.','ERROR')
            return ''
    secret=backup_secret_standalone()
    verifier=settings_get(con,'backup_key_verifier','')
    if secret and verifier and not _backup_verifier_matches(verifier,secret):
        report_failure('backup.standalone_mismatch',ValueError())
        return ''
    return secret


def save_backup_secret(con: sqlite3.Connection, secret: str) -> bool:
    secret=(secret or '').strip()
    if len(secret)<12: return False
    env=os.getenv('RK_BACKUP_KEY','').strip()
    if env:
        if not hmac.compare_digest(env.encode('utf-8'),secret.encode('utf-8')): return False
        settings_set(con,'backup_key_verifier',_new_backup_verifier(secret))
        return True
    if os.name!='nt': return False
    protected=_dpapi_protect(secret.encode('utf-8'))
    if not protected or _dpapi_unprotect(protected)!=secret.encode('utf-8'): return False
    # Preserve one prior DPAPI-protected recovery key before replacement. The
    # previous DB blob, if present, is authoritative; never write a plaintext key.
    old_blob=settings_get(con,'backup_key_dpapi','')
    previous=base64.b64decode(old_blob,validate=True) if old_blob else _dpapi_file_bytes(BACKUP_KEY_FILE,missing=True)
    if previous and previous!=protected:
        previous_path=BACKUP_KEY_FILE.with_name(BACKUP_KEY_FILE.name+'.previous')
        _archive_dpapi_key(_dpapi_file_bytes(previous_path,missing=True))
        _archive_dpapi_key(previous)
        _write_dpapi_file(previous_path,previous)
    # Verify the durable file before changing settings; a failed write cannot report success.
    old_sidecar=_dpapi_file_bytes(BACKUP_KEY_FILE,missing=True)
    if old_sidecar and old_sidecar!=protected:_archive_dpapi_key(old_sidecar)
    _write_dpapi_file(BACKUP_KEY_FILE,protected)
    settings_set(con,'backup_key_dpapi',base64.b64encode(protected).decode())
    settings_set(con,'backup_key_verifier',_new_backup_verifier(secret))
    return True


def encrypted_blob(data: bytes, secret: str) -> bytes:
    try:
        from cryptography.fernet import Fernet
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    except Exception as exc:
        raise RuntimeError('Brak biblioteki cryptography. Uruchom: pip install cryptography') from exc
    salt=secrets.token_bytes(16)
    kdf=PBKDF2HMAC(algorithm=hashes.SHA256(),length=32,salt=salt,iterations=390000)
    key=base64.urlsafe_b64encode(kdf.derive(secret.encode('utf-8')))
    return b'RKENC1'+salt+Fernet(key).encrypt(data)


def decrypted_blob(data: bytes, secret: str) -> bytes:
    if not data.startswith(b'RKENC1') or len(data)<23: raise ValueError('Nieprawidłowy zaszyfrowany plik RK KANCELARIA')
    try:
        from cryptography.fernet import Fernet
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    except Exception as exc: raise RuntimeError('Brak biblioteki cryptography') from exc
    salt=data[6:22]; token=data[22:]
    kdf=PBKDF2HMAC(algorithm=hashes.SHA256(),length=32,salt=salt,iterations=390000)
    key=base64.urlsafe_b64encode(kdf.derive(secret.encode('utf-8')))
    return Fernet(key).decrypt(token)


def export_case_package(case_id: int) -> tuple[bytes,str]:
    with db() as con:
        c=con.execute('SELECT * FROM cases WHERE id=?',(case_id,)).fetchone()
        if not c: raise ValueError('Nie znaleziono sprawy')
        tables={}
        tables['parties']=[dict(x) for x in con.execute('SELECT * FROM parties WHERE case_id=? ORDER BY id',(case_id,))]
        tables['events']=[dict(x) for x in con.execute('SELECT * FROM events WHERE case_id=? ORDER BY id',(case_id,))]
        tables['process_events']=[dict(x) for x in con.execute('SELECT * FROM process_events WHERE case_id=? ORDER BY id',(case_id,))]
        tables['tasks']=[dict(x) for x in con.execute('SELECT * FROM tasks WHERE case_id=? ORDER BY id',(case_id,))]
        tables['documents']=[dict(x) for x in con.execute('SELECT * FROM documents WHERE case_id=? ORDER BY id',(case_id,))]
        tables['notes']=[dict(x) for x in con.execute('SELECT * FROM case_notes WHERE case_id=? ORDER BY id',(case_id,))]
        tables['external_signatures']=[dict(x) for x in con.execute('SELECT * FROM case_external_signatures WHERE case_id=? ORDER BY id',(case_id,))]
        tables['tags']=[x['name'] for x in con.execute('SELECT t.name FROM case_tags ct JOIN tags t ON t.id=ct.tag_id WHERE ct.case_id=?',(case_id,))]
        tables['case_entities']=[dict(x) for x in con.execute('SELECT ce.*,e.entity_type,e.display_name,e.first_name,e.last_name,e.company_name,e.pesel,e.nip,e.krs,e.email,e.phone,e.address,e.notes entity_notes FROM case_entities ce JOIN entities e ON e.id=ce.entity_id WHERE ce.case_id=? ORDER BY ce.id',(case_id,))]
        tables['checklist']=[dict(x) for x in con.execute('SELECT * FROM case_checklist_items WHERE case_id=? ORDER BY sort_order,id',(case_id,))]
        tables['writing_projects']=[dict(x) for x in con.execute('SELECT * FROM writing_projects WHERE case_id=? ORDER BY id',(case_id,))]
        tables['draft_versions']=[dict(x) for x in con.execute('SELECT dv.* FROM draft_versions dv JOIN writing_projects w ON w.id=dv.project_id WHERE w.case_id=? ORDER BY dv.project_id,dv.version_no',(case_id,))]
        tables['strategy']=[dict(x) for x in con.execute('SELECT * FROM case_strategy WHERE case_id=?',(case_id,))]
        tables['assertions']=[dict(x) for x in con.execute('SELECT * FROM case_assertions WHERE case_id=? ORDER BY id',(case_id,))]
        tables['evidence']=[dict(x) for x in con.execute('SELECT e.* FROM case_evidence e JOIN case_assertions a ON a.id=e.assertion_id WHERE a.case_id=? ORDER BY e.id',(case_id,))]
        tables['claims']=[dict(x) for x in con.execute('SELECT * FROM case_claims WHERE case_id=? ORDER BY id',(case_id,))]
        tables['document_events']=[dict(x) for x in con.execute('SELECT * FROM document_events WHERE case_id=? ORDER BY id',(case_id,))]
        tables['document_versions']=[dict(x) for x in con.execute('SELECT dv.* FROM document_versions dv JOIN documents d ON d.id=dv.document_id WHERE d.case_id=? ORDER BY dv.document_id,dv.version_no',(case_id,))]
        # Powiązania są eksportowane jako odwołania do sygnatur/nazw drugiej sprawy.
        # Przy imporcie odtwarzamy je tylko wtedy, gdy druga sprawa już istnieje w docelowej bazie.
        rels=[]
        for x in con.execute('''SELECT r.*,
                    sc.signature source_signature,sc.internal_signature source_internal,sc.title source_title,
                    tc.signature target_signature,tc.internal_signature target_internal,tc.title target_title
                FROM case_relations r
                JOIN cases sc ON sc.id=r.source_case_id
                JOIN cases tc ON tc.id=r.target_case_id
                WHERE r.source_case_id=? OR r.target_case_id=? ORDER BY r.id''',(case_id,case_id)):
            if x['source_case_id']==case_id:
                rels.append({'direction':'out','relation_type':x['relation_type'],'note':x['note'],
                             'other_signature':x['target_signature'],'other_internal_signature':x['target_internal'],'other_title':x['target_title']})
            else:
                rels.append({'direction':'in','relation_type':x['relation_type'],'note':x['note'],
                             'other_signature':x['source_signature'],'other_internal_signature':x['source_internal'],'other_title':x['source_title']})
        tables['relations']=rels
        manifest={'format':'RK-KANCELARIA-CASE','version':4,'exported_at':datetime.now().isoformat(timespec='seconds'),'case':dict(c),'tables':tables}
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('case.json',json.dumps(manifest,ensure_ascii=False,indent=2))
        for d in tables['documents']:
            if d.get('stored_name'):
                fp=FILES_DIR/f"sprawa_{case_id}"/d['stored_name']
                if fp.is_file(): z.write(fp,f"files/{d['id']}/{safe_filename(d.get('original_name') or d['stored_name'])}")
        for w in tables.get('writing_projects',[]):
            if w.get('stored_name'):
                fp=DRAFTS_DIR/w['stored_name']
                if fp.is_file(): z.write(fp,f"drafts/{w['id']}/{safe_filename(w.get('original_name') or w['stored_name'])}")
        for v in tables.get('draft_versions',[]):
            if v.get('stored_name'):
                fp=DRAFTS_DIR/v['stored_name']
                if fp.is_file(): z.write(fp,f"draft_versions/{v['project_id']}/{v['id']}/{safe_filename(v.get('original_name') or fp.name)}")
        for v in tables.get('document_versions',[]):
            if v.get('stored_name'):
                fp=FILES_DIR/f"sprawa_{case_id}"/v['stored_name']
                if fp.is_file(): z.write(fp,f"document_versions/{v['document_id']}/{v['id']}/{safe_filename(v.get('original_name') or fp.name)}")
    sig=(c['internal_signature'] or c['signature'] or str(case_id)).replace('/','_').replace('\\','_')
    return out.getvalue(),f"RK_sprawa_{safe_filename(sig)}.rkcase.zip"


def row_payload(row: sqlite3.Row) -> str:
    return json.dumps({k: row[k] for k in row.keys()}, ensure_ascii=False, default=str)


TRASH_TABLES = {
    'task': ('tasks','Zadanie'),
    'event': ('events','Zdarzenie'),
    'process_event': ('process_events','Zdarzenie procesowe'),
    'party': ('parties','Osoba / uczestnik'),
    'document': ('documents','Dokument'),
    'note': ('case_notes','Notatka'),
    'external_signature': ('case_external_signatures','Dodatkowa sygnatura'),
    'relation': ('case_relations','Powiązanie'),
}


def move_to_trash(con: sqlite3.Connection, entity_type: str, entity_id: int, author: str) -> int | None:
    meta=TRASH_TABLES.get(entity_type)
    if not meta: return None
    table,_=meta
    row=con.execute(f"SELECT * FROM {table} WHERE id=?",(entity_id,)).fetchone()
    if not row: return None
    keys=set(row.keys())
    case_id=None
    if 'case_id' in keys:
        case_id=row['case_id']
    elif entity_type=='relation':
        case_id=row['source_case_id']
    label=''
    for col in ('title','name','note','signature'):
        if col in keys and row[col]:
            label=str(row[col])[:240]; break
    payload=json.loads(row_payload(row))
    if entity_type=='document':
        payload['_rk_versions']=[dict(v) for v in con.execute('SELECT * FROM document_versions WHERE document_id=? ORDER BY version_no',(entity_id,))]
    cur=con.execute("INSERT INTO recycle_bin(entity_type,entity_id,case_id,label,payload_json,deleted_by) VALUES(?,?,?,?,?,?)",
                    (entity_type,entity_id,case_id,label,json.dumps(payload,ensure_ascii=False,default=str),author[:120]))
    con.execute(f"DELETE FROM {table} WHERE id=?",(entity_id,))
    audit(con,case_id,entity_type,entity_id,'Usunięto do kosza',label or meta[1],author)
    return cur.lastrowid


def restore_from_trash(con: sqlite3.Connection, trash_id: int, author: str) -> tuple[bool,int|None]:
    tr=con.execute("SELECT * FROM recycle_bin WHERE id=?",(trash_id,)).fetchone()
    if not tr: return False,None
    meta=TRASH_TABLES.get(tr['entity_type'])
    if not meta: return False,tr['case_id']
    table,_=meta
    payload=json.loads(tr['payload_json'])
    cols={r['name'] for r in con.execute(f"PRAGMA table_info({table})")}
    data={k:v for k,v in payload.items() if k in cols}
    # Jeśli stary id jest już zajęty, SQLite nada nowy.
    if 'id' in data and con.execute(f"SELECT 1 FROM {table} WHERE id=?",(data['id'],)).fetchone():
        data.pop('id',None)
    from rk_core.sql_identifiers import insert_record
    # Kolumny zgodne z docelowym schematem, wartości wiązane.
    allowed_tables={item[0] for item in TRASH_TABLES.values()}
    if tr['entity_type']=='document':
        from rk_core.draft_integrity import attachment_hash
        case_id=payload.get('case_id')
        if not isinstance(case_id, (int, str)) or not re.fullmatch(r'[1-9][0-9]*', str(case_id)):
            raise RuntimeError('Nieprawidłowy identyfikator sprawy dokumentu w koszu.')
        if int(case_id) != tr['case_id']:
            raise RuntimeError('Niezgodne powiązanie sprawy dokumentu w koszu.')
        folder=FILES_DIR/f"sprawa_{case_id}"
        for item in [payload,*payload.get('_rk_versions',[])]:
            name=item.get('stored_name')
            if name is None or name=='': continue
            if not isinstance(name, str):
                raise RuntimeError('Nieprawidłowa ścieżka dokumentu w koszu.')
            # Never resolve an untrusted case directory first: doing so loses
            # the evidence that it is a link or a reparse point.
            digest=attachment_hash(folder,name)
            if item.get('file_hash') and digest!=item['file_hash']:
                raise RuntimeError('Brak lub uszkodzony plik dokumentu w koszu.')
    restored=insert_record(con,table,data,allowed_tables=allowed_tables,allowed_columns=cols).lastrowid
    if tr['entity_type']=='document':
        version_cols=('version_no','stored_name','original_name','file_hash','title','description','created_by','created_at')
        for v in payload.get('_rk_versions',[]):
            con.execute('INSERT INTO document_versions(document_id,'+','.join(version_cols)+') VALUES('+','.join('?' for _ in range(len(version_cols)+1))+')',(restored,*(v[k] for k in version_cols)))
    con.execute("DELETE FROM recycle_bin WHERE id=?",(trash_id,))
    audit(con,tr['case_id'],tr['entity_type'],payload.get('id'),'Przywrócono z kosza',tr['label'],author)
    return True,tr['case_id']


@guarded
def purge_old_trash() -> None:
    """Usuń z kosza rekordy starsze niż 30 dni. Pliki dokumentów kasuj dopiero wtedy."""
    try:
        from rk_core.file_transactions import document_transaction
        with document_transaction(db, FILES_DIR) as (con, tx):
            rows=con.execute("SELECT * FROM recycle_bin WHERE deleted_at < datetime('now', ?)",(f'-{TRASH_RETENTION_DAYS} days',)).fetchall()
            for tr in rows:
                if tr['entity_type']=='document':
                    try:
                        payload=json.loads(tr['payload_json'])
                        if payload.get('stored_name') and payload.get('case_id'):
                            p=FILES_DIR/f"sprawa_{payload['case_id']}"/payload['stored_name']
                            tx.retire(p)
                        for v in payload.get('_rk_versions',[]):
                            if v.get('stored_name'): tx.retire(FILES_DIR/f"sprawa_{payload['case_id']}"/v['stored_name'])
                    except (ValueError,TypeError,KeyError):
                        raise RuntimeError("Nieprawidłowy wpis dokumentu w koszu")
                con.execute("DELETE FROM recycle_bin WHERE id=?",(tr['id'],))
    except Exception as exc:
        log_event(f'Nie udało się oczyścić kosza: {exc}', 'ERROR')


@guarded
def ensure_daily_backup(*, prune=True) -> tuple[str,str]:
    """One verified encrypted SQLite backup per day. No plaintext fallback."""
    try:
        if not DB_PATH.exists() or not _looks_like_sqlite(DB_PATH): return '—','Brak prawidłowej bazy źródłowej.'
        with db() as con: secret=backup_secret_for_write(con)
        today=date.today().strftime('%Y%m%d')
        existing=sorted(DAILY_BACKUPS_DIR.glob(f'rk_kancelaria_{today}_*.sqlite3.rkenc'),reverse=True)
        # Do not reuse a damaged backup, or one encrypted under a different key.
        for p in existing[:1]:
            try:
                raw=decrypted_blob(read_bounded(p,MAX_ENCRYPTED_DATABASE_BYTES),secret)
                if len(raw)>MAX_DATABASE_BYTES or not raw.startswith(b'SQLite format 3\x00'):raise ValueError('Nieprawidłowa kopia')
                with contextlib.closing(sqlite3.connect(':memory:')) as check:
                    check.deserialize(raw)
                    check.execute('PRAGMA trusted_schema=OFF')
                    if check.execute('PRAGMA integrity_check').fetchall()!=[('ok',)] or check.execute('PRAGMA foreign_key_check').fetchone() is not None:raise ValueError('Naruszona integralność kopii')
                return datetime.fromtimestamp(p.stat().st_mtime).strftime('%d.%m.%Y %H:%M'),str(p)
            except Exception as exc:report_failure('backup.daily_reuse',exc)
        stamp=datetime.now().strftime('%H%M%S_%f')
        p=DAILY_BACKUPS_DIR/f'rk_kancelaria_{today}_{stamp}.sqlite3.rkenc'
        result=write_encrypted_database(DB_PATH,p,secret,encrypted_blob,decrypted_blob)
        if prune:_prune_encrypted_backups(DAILY_BACKUPS_DIR,'rk_kancelaria_*.sqlite3.rkenc',30)
        return result
    except Exception as exc:
        report_failure('backup.daily',exc)
        return 'błąd','Nie potwierdzono zaszyfrowanej kopii dziennej. Skonfiguruj klucz lub sprawdź dziennik.'


def user_display_name(row) -> str:
    if not row: return '—'
    fn=(row['function'] or '').strip() if 'function' in row.keys() else ''
    return f"{row['author_name']} — {fn}" if fn else row['author_name']


def case_lead_html(con: sqlite3.Connection, lead_user_id) -> str:
    if not lead_user_id: return '—'
    u=con.execute("SELECT * FROM users WHERE id=?",(lead_user_id,)).fetchone()
    return user_display_name(u) if u else 'konto usunięte'


def record_recent_case(user_id: int | None, case_id: int) -> None:
    if not user_id: return
    with db() as con:
        con.execute("INSERT INTO user_case_recent(user_id,case_id,opened_at) VALUES(?,?,CURRENT_TIMESTAMP) ON CONFLICT(user_id,case_id) DO UPDATE SET opened_at=CURRENT_TIMESTAMP",(user_id,case_id))
        # zachowaj maks. 30 ostatnich na użytkownika
        con.execute("DELETE FROM user_case_recent WHERE user_id=? AND case_id NOT IN (SELECT case_id FROM user_case_recent WHERE user_id=? ORDER BY opened_at DESC LIMIT 30)",(user_id,user_id))


def is_case_pinned(user_id: int | None, case_id: int) -> bool:
    if not user_id: return False
    with db() as con:
        return bool(con.execute("SELECT 1 FROM user_case_pins WHERE user_id=? AND case_id=?",(user_id,case_id)).fetchone())

def layout(title: str, body: str, active: str = "") -> str:
    body = nav_strip(title) + quick_nav_html() + body
    user = current_request_user()
    # RK_NEXT_RC1: lokalne powitanie tylko dla zalogowanego użytkownika.
    if user and (active in ('dashboard','home','today') or title in ('Pulpit','Dzisiaj','Strona główna')):
        try:
            from rk_domains.rk_next.humor import greeting_html
            body = greeting_html(user['id'],user['author_name']) + body
        except Exception as exc:
            report_failure('rk.lex_humor', exc)
    nav_html = render_sidebar_navigation(active, user, esc)
    if user:
        role = "Administrator" if user['role']=='admin' else "Użytkownik"
        func = f"<div class='small' style='color:#d7c48a;margin-top:3px'>{esc(user['function'])}</div>" if user['function'] else ''
        user_box = f"<div class='author-box'><div style='color:#f1d89a;font-weight:800'>{esc(user['author_name'])}</div>{func}<div class='small' style='color:#9bb1aa;margin:4px 0 9px'>@{esc(user['username'])} · {role}</div><a class='btn small' style='width:100%;text-align:center;margin-bottom:6px' href='/account'>Moje konto</a><form method='post' action='/logout'><button class='btn small' style='width:100%'>Wyloguj</button></form></div>"
    else:
        user_box = ""
    startup_notice = ""
    msgs = [m for m in (MIGRATION_MESSAGE, PRE_UPGRADE_BACKUP_MESSAGE) if m]
    if msgs:
        startup_notice = "<div class='notice'><b>Aktualizacja danych:</b><br>" + "<br>".join(esc(m) for m in msgs) + "</div>"
    return f"""<!doctype html>
<html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} – {APP_NAME}</title>
<link rel="icon" type="image/x-icon" href="/assets/rk_kancelaria.ico">
<link rel="manifest" href="/manifest.webmanifest"><meta name="theme-color" content="#082b36"><meta name="apple-mobile-web-app-capable" content="yes">
<link rel="stylesheet" href="/assets/rk_app.css?v={VERSION}">
<link rel="stylesheet" href="/assets/rk_ux.css?v={VERSION}">
<link rel="stylesheet" href="/assets/rk_dev3_nav.css?v={VERSION}">
</head><body data-auto-shutdown="{'1' if AUTO_SHUTDOWN else '0'}"><div class="app"><aside class="sidebar"><div class="dev3-nav-controls"><button type="button" data-dev3-nav-toggle class="dev3-nav-trigger" aria-label="Otwórz lub przypnij menu" aria-expanded="false" title="Rozwiń menu">☰</button><button type="button" data-dev3-nav-pin class="dev3-nav-pin" aria-label="Przypnij menu" aria-pressed="false" title="Przypnij menu">📌</button></div><div class="dev3-nav-filter"><input type="search" data-dev3-nav-filter placeholder="Szukaj zakładki…" aria-label="Wyszukaj zakładkę"></div><div class="brand"><img src="/assets/rk_kancelaria_logo.png" alt="RK"><div class="brand-title">RK KANCELARIA<small>Baza spraw · v{VERSION}</small></div></div>{nav_html}
{user_box}
<div class='sidebar-tools'><button type='button' class='sidebar-mini-btn' data-compact-toggle title='Przełącz gęstość interfejsu'>↔ Tryb kompaktowy</button></div><div class='shortcut-help'><span class='kbd'>Ctrl+F</span> szukaj · <span class='kbd'>Ctrl+J</span> dodaj · <span class='kbd'>Ctrl+N</span> sprawa</div>
<div class="program-author">AUTOR PROGRAMU<b>{APP_AUTHOR}</b></div>
</aside><main class="main">{startup_notice}{body}</main></div><a class="global-add" href="/quick-add" title="Dodaj czynność" aria-label="Dodaj czynność">＋</a><div id="autosaveStatus" class="autosave-status"></div>
<script src="/assets/rk_app.js?v={VERSION}" defer></script>
<script src="/assets/rk_ux.js?v={VERSION}" defer></script><script src="/assets/rk_dev3_nav.js?v={VERSION}" defer></script></body></html>"""


def writing_tabs(active: str) -> str:
    """Jeden moduł Pisma z dwoma widokami, bez dublowania pozycji w menu."""
    return (
        "<nav class='module-tabs' aria-label='Widoki modułu Pisma'>"
        f"<a class='module-tab {'active' if active == 'projects' else ''}' href='/drafts'>Projekty</a>"
        f"<a class='module-tab {'active' if active == 'templates' else ''}' href='/drafts?view=templates'>Szablony</a>"
        "</nav>"
    )

def badge(status: str) -> str:
    return f'<span class="badge {STATUS_BADGES.get(status,"gray")}">{esc(STATUS_LABELS.get(status,status))}</span>'


def display_case_signature(case_id: int, court_signature: str = '', internal_signature: str = '') -> tuple[str, str]:
    """Zwraca główną sygnaturę do wyświetlenia i jej typ.

    Kolejność głównej sygnatury: sygnatura sądowa -> pierwsza dodatkowa
    sygnatura innego organu -> "Bez sygnatury".

    Sygnatura wewnętrzna nie zastępuje głównej sygnatury. Jest pokazywana
    osobno i stale w interfejsie.
    """
    court_signature = (court_signature or '').strip()
    if court_signature:
        return court_signature, 'Sygnatura sądowa'
    cache=getattr(_REQUEST_CONTEXT,'signature_cache',None)
    if cache is not None and case_id in cache:
        return cache[case_id]
    result=('Bez sygnatury','')
    try:
        with db() as con:
            row = con.execute(
                "SELECT label,signature FROM case_external_signatures WHERE case_id=? AND TRIM(signature)<>'' ORDER BY id LIMIT 1",
                (case_id,)
            ).fetchone()
        if row and (row['signature'] or '').strip():
            result=(row['signature'].strip(), (row['label'] or 'Sygnatura innego organu').strip())
    except Exception as exc:
        report_failure("signature.lookup",exc)
    if cache is not None:
        cache[case_id]=result
    return result


def internal_signature_text(value: str) -> str:
    value = (value or '').strip()
    return f"Sygnatura wewnętrzna: {value or '—'}"


def display_signature_meta(case_id: int, court_signature: str = '', internal_signature: str = '') -> tuple[str, str]:
    # Zawsze zwracamy także etykietę rodzaju, aby interfejs mógł wyświetlić
    # np. „Sygnatura sądowa: III ...” albo „Sygnatura prokuratury: ...”.
    return display_case_signature(case_id, court_signature, internal_signature)


def primary_signature_text(case_id: int, court_signature: str = '', internal_signature: str = '') -> str:
    value, kind = display_case_signature(case_id, court_signature, internal_signature)
    if value == 'Bez sygnatury':
        return value
    return f"{kind or 'Sygnatura'}: {value}"


def primary_signature_fast(case_id: int, court_signature: str = '', external_map: dict[int,tuple[str,str]]|None=None) -> str:
    court=(court_signature or '').strip()
    if court:
        return f"Sygnatura sądowa: {court}"
    if external_map is not None:
        item=external_map.get(int(case_id))
        if item and item[1]:
            return f"{item[0] or 'Sygnatura'}: {item[1]}"
        return 'Bez sygnatury'
    return primary_signature_text(case_id,court_signature,'')








def build_case_pdf(case_id: int, sections: set[str]) -> tuple[bytes, str]:
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
    except Exception as e:
        raise RuntimeError("Eksport PDF wymaga biblioteki reportlab. Uruchom ponownie start_windows.bat albo wykonaj: python -m pip install reportlab") from e

    with db() as con:
        c=con.execute("SELECT * FROM cases WHERE id=?",(case_id,)).fetchone()
        if not c: raise ValueError("Nie znaleziono sprawy")
        lead_user=con.execute("SELECT * FROM users WHERE id=?",(c['lead_user_id'],)).fetchone() if c['lead_user_id'] else None
        parties=con.execute("SELECT * FROM parties WHERE case_id=? ORDER BY id",(case_id,)).fetchall()
        events=con.execute("SELECT * FROM events WHERE case_id=? ORDER BY event_date,id",(case_id,)).fetchall()
        tasks=con.execute("SELECT * FROM tasks WHERE case_id=? ORDER BY status,CASE WHEN due_date='' THEN 1 ELSE 0 END,due_date,id",(case_id,)).fetchall()
        docs=con.execute("SELECT * FROM documents WHERE case_id=? ORDER BY doc_date,id",(case_id,)).fetchall()
        notes=con.execute("SELECT * FROM case_notes WHERE case_id=? ORDER BY created_at,id",(case_id,)).fetchall()
        tags=[r['name'] for r in con.execute("SELECT t.name FROM case_tags ct JOIN tags t ON t.id=ct.tag_id WHERE ct.case_id=? ORDER BY t.name",(case_id,)).fetchall()]
        external_signatures=con.execute("SELECT label,signature FROM case_external_signatures WHERE case_id=? ORDER BY label COLLATE NOCASE,id",(case_id,)).fetchall()
        rels=con.execute("""SELECT r.*,s.signature ss,s.title st,t.signature ts,t.title tt FROM case_relations r JOIN cases s ON s.id=r.source_case_id JOIN cases t ON t.id=r.target_case_id WHERE r.source_case_id=? OR r.target_case_id=? ORDER BY r.id""",(case_id,case_id)).fetchall()

    buf=io.BytesIO()
    pdf_sig, pdf_sig_kind = display_case_signature(case_id, c['signature'], c['internal_signature'])
    doc=SimpleDocTemplate(buf,pagesize=A4,rightMargin=16*mm,leftMargin=16*mm,topMargin=16*mm,bottomMargin=16*mm,title=f"Wyciąg ze sprawy {pdf_sig if pdf_sig != 'Bez sygnatury' else c['title']}")
    styles=getSampleStyleSheet()
    font_name='Helvetica'
    font_path=find_pdf_font()
    if font_path:
        try:
            pdfmetrics.registerFont(TTFont('SprawnikFont',font_path)); font_name='SprawnikFont'
        except Exception as exc:
            report_failure('pdf.font_fallback',exc)
    normal=ParagraphStyle('SprawnikNormal',parent=styles['BodyText'],fontName=font_name,fontSize=9.5,leading=12,spaceAfter=4)
    small=ParagraphStyle('SprawnikSmall',parent=normal,fontSize=8,leading=10,textColor=colors.HexColor('#5c6674'))
    h1=ParagraphStyle('SprawnikH1',parent=styles['Heading1'],fontName=font_name,fontSize=18,leading=22,spaceAfter=8)
    h2=ParagraphStyle('SprawnikH2',parent=styles['Heading2'],fontName=font_name,fontSize=12.5,leading=15,spaceBefore=10,spaceAfter=6)
    center=ParagraphStyle('SprawnikCenter',parent=small,alignment=TA_CENTER)
    def P(x,style=normal):
        return Paragraph(esc(x).replace('\n','<br/>'),style)
    def author_line(created_by='', updated_by=''):
        bits=[]
        if created_by: bits.append('autor: '+created_by)
        if updated_by and updated_by!=created_by: bits.append('ostatnia zmiana: '+updated_by)
        return ' · '.join(bits)
    pdf_primary=(f"{pdf_sig_kind}: {pdf_sig}" if pdf_sig!='Bez sygnatury' else c['title'])
    pdf_sub=internal_signature_text(c['internal_signature'])+' · '+c['title']
    story=[P('RK KANCELARIA — WYCIĄG ZE SPRAWY',center),P(pdf_primary,h1),P(pdf_sub,small),Spacer(1,4)]
    if 'overview' in sections:
        rows=[['Sygnatura sądowa',c['signature'] or '—'],['Sygnatura wewnętrzna',c['internal_signature'] or '—']]
        rows += [[r['label'],r['signature']] for r in external_signatures]
        rows += [['Klient / zlecający',c['client'] or '—'],['Prowadzący',user_display_name(lead_user) if lead_user else '—'],['Status',STATUS_LABELS.get(c['status'],c['status'])],['Czekamy na',c['waiting_for'] or '—'],['Sąd',(c['court'] or '—')+((' · '+c['department']) if c['department'] else '')],['Kategoria',c['category'] or '—'],['Przedmiot',c['subject'] or '—'],['Tagi',', '.join(tags) or '—'],['Najbliższa data',fmt_date(c['next_date'])],['Następny krok',c['next_step'] or '—'],['Notatka główna',c['notes'] or '—'],['Autor / zmiana',author_line(c['created_by'],c['updated_by']) or '—']]
        tbl=Table([[P(a,small),P(b)] for a,b in rows],colWidths=[42*mm,130*mm]); tbl.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('GRID',(0,0),(-1,-1),0.25,colors.HexColor('#d9dee7')),('BACKGROUND',(0,0),(0,-1),colors.HexColor('#f4f6f9')),('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),5),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4)])); story += [P('Dane sprawy',h2),tbl]
    if 'parties' in sections:
        story.append(P('Strony / uczestnicy',h2))
        data=[[P('Osoba',small),P('Rola',small),P('Notatka',small),P('Autor',small)]]+[[P(r['name']),P(r['role']),P(r['notes']),P(author_line(r['created_by'],r['updated_by']) or '—',small)] for r in parties]
        tbl=Table(data,colWidths=[45*mm,35*mm,65*mm,27*mm],repeatRows=1); tbl.setStyle(TableStyle([('GRID',(0,0),(-1,-1),0.25,colors.HexColor('#d9dee7')),('BACKGROUND',(0,0),(-1,0),colors.HexColor('#eef2f7')),('VALIGN',(0,0),(-1,-1),'TOP')])); story.append(tbl)
    if 'relations' in sections:
        story.append(P('Powiązane sprawy',h2))
        for r in rels:
            labels=RELATION_TYPES.get(r['relation_type'],(r['relation_type'],r['relation_type']))
            if r['source_case_id']==case_id:
                label=labels[0]; other_sig=primary_signature_text(r['target_case_id'], r['ts'], '') ; other=other_sig if other_sig!='Bez sygnatury' else r['tt']
            else:
                label=labels[1]; other_sig=primary_signature_text(r['source_case_id'], r['ss'], '') ; other=other_sig if other_sig!='Bez sygnatury' else r['st']
            story.append(P(f"• {label}: {other}"));
            if r['note']: story.append(P(r['note'],small))
            if r['created_by'] or r['updated_by']: story.append(P(author_line(r['created_by'],r['updated_by']),small))
    if 'events' in sections:
        story.append(P('Oś czasu',h2))
        for r in events:
            story.append(P(f"{fmt_date(r['event_date'])} — {r['event_type']} — {r['title']}"))
            if r['description']: story.append(P(r['description'],small))
            if r['created_by'] or r['updated_by']: story.append(P(author_line(r['created_by'],r['updated_by']),small))
    if 'tasks' in sections:
        story.append(P('Zadania',h2))
        for r in tasks:
            status='wykonane' if r['status']=='done' else 'otwarte'; due=fmt_date(r['due_date'])
            story.append(P(f"• {r['title']} — {status} — termin: {due}"))
            extra=[]
            if r['depends_on']: extra.append('zależność: '+r['depends_on'])
            if r['notes']: extra.append(r['notes'])
            if extra: story.append(P(' · '.join(extra),small))
            if r['created_by'] or r['updated_by']: story.append(P(author_line(r['created_by'],r['updated_by']),small))
    if 'documents' in sections:
        story.append(P('Dokumenty',h2))
        data=[[P('Data dokumentu',small),P('Wpływ',small),P('Rodzaj',small),P('Dokument',small),P('Autor',small)]]
        for r in docs:
            desc=r['title']+((' — '+r['description']) if r['description'] else '')+((' ['+r['original_name']+']') if r['original_name'] else '')
            data.append([P(fmt_date(r['doc_date'])),P(fmt_date(r['received_date'])),P(r['doc_type']),P(desc),P(author_line(r['created_by'],r['updated_by']) or '—',small)])
        tbl=Table(data,colWidths=[25*mm,25*mm,30*mm,68*mm,24*mm],repeatRows=1); tbl.setStyle(TableStyle([('GRID',(0,0),(-1,-1),0.25,colors.HexColor('#d9dee7')),('BACKGROUND',(0,0),(-1,0),colors.HexColor('#eef2f7')),('VALIGN',(0,0),(-1,-1),'TOP')])); story.append(tbl)
    if 'notes' in sections:
        story.append(P('Notatki chronologiczne',h2))
        for r in notes:
            story.append(P(r['note']))
            story.append(P(f"{r['created_at']}"+((' · '+r['author']) if r['author'] else ''),small))
    story += [Spacer(1,10),P('Wygenerowano: '+datetime.now().strftime('%d.%m.%Y %H:%M'),center)]
    doc.build(story)
    filename=safe_filename(f"wyciag_{(pdf_sig if pdf_sig!='Bez sygnatury' else c['title']).replace('/', '_').replace('\\', '_')}.pdf")
    return buf.getvalue(), filename

def document_managed_path(row) -> Path | None:
    if not row: return None
    stored=(row_get(row,'stored_name','') or '').strip(); cid=row_get(row,'case_id',None)
    if not stored or not cid or Path(stored).name!=stored: return None
    folder=(FILES_DIR/f"sprawa_{int(cid)}").resolve()
    try:
        p=(folder/stored).resolve()
        return p if p.parent==folder else None
    except OSError: return None


def document_state(row) -> tuple[str,Path|None,str]:
    p=document_managed_path(row)
    if p is None: return 'missing',None,'Brak poprawnej ścieżki pliku.'
    try:
        if not p.exists(): return 'missing',p,'Plik nie istnieje w katalogu dokumentów.'
        if not p.is_file(): return 'invalid',p,'Ścieżka dokumentu nie wskazuje pliku.'
        if p.stat().st_size==0: return 'invalid',p,'Plik ma rozmiar 0 bajtów.'
        return 'ok',p,''
    except OSError as exc: return 'error',p,str(exc)






class Handler(*DOMAIN_MIXINS, Ux6Mixin, Dev5AccessMixin, Dev4Mixin, Dev3Mixin, CaseflowMixin, CaseCategoryMixin, WorkspacePlusMixin, CorrespondenceMixin, ActionCenterMixin, DocumentHubMixin, InboxMixin, BaseHTTPRequestHandler):
    server_version = f"{APP_NAME}/{VERSION}"
    rk_runtime = RuntimeServices(globals())

    def handle_one_request(self):
        started=time.perf_counter()
        try:
            return super().handle_one_request()
        finally:
            try: log_slow_request(getattr(self,'path','(brak ścieżki)'),time.perf_counter()-started)
            except Exception as exc: report_failure('http.slow_request',exc)

    def about_page(self):
        body = (
            "<div class='topbar'><div><h1>O programie</h1>"
            f"<div class='sub'>{esc(APP_NAME)} · wersja {esc(VERSION)}</div></div></div>"
            "<div class='card'><h2>RK KANCELARIA</h2>"
            "<p>System wspomagający organizację pracy kancelarii prawnej.</p>"
            "<p><b>Projekt i rozwój:</b> Robert Kłosowski</p>"
            "<p>© 2026 Robert Kłosowski — w zakresie przysługujących praw.</p>"
            "<p><b>Status:</b> wersja rozwojowa. Oprogramowanie wspomaga pracę, "
            "lecz nie zastępuje samodzielnej oceny prawnej ani weryfikacji terminów.</p>"
            "<p>Korzystanie z komponentów zewnętrznych podlega ich własnym licencjom. "
            "Zasady korzystania opisano w pliku LICENSE.txt dołączonym do programu.</p></div>"
        )
        return self.send_html(layout('O programie', body, 'about'))

    def log_message(self, format, *args):
        # mniej hałaśliwy terminal
        return

    def is_authorized(self) -> bool:
        user = session_user(self.cookie_value(SESSION_COOKIE))
        _REQUEST_CONTEXT.user = user
        return bool(user)

    def require_auth(self) -> bool:
        if user_count() == 0:
            self.redirect('/setup')
            return False
        if self.is_authorized():
            return True
        self.redirect('/login')
        return False

    def require_admin(self) -> bool:
        user = current_request_user()
        if not user or user['role'] != 'admin':
            self.send_html(layout('Brak dostępu', "<div class='card'><h1>Brak dostępu</h1><p>Ta część programu jest dostępna tylko dla administratora.</p><a class='btn' href='/'>Wróć</a></div>"), 403)
            return False
        return True

    def send_html(self, content: str, status=200):
        token=csrf_for_session(self.cookie_value(SESSION_COOKIE))
        if '</head>' in content and '/assets/rk_ux6.js' not in content:
            ux6_assets=('<link rel="stylesheet" href="/assets/rk_ux6.css">'
                        '<script defer src="/assets/rk_ux6.js"></script>')
            content=content.replace('</head>',ux6_assets+'</head>',1)
        content=csrf_html(content,token)
        data=content.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type','text/html; charset=utf-8')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','private, no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Referrer-Policy','same-origin')
        self.end_headers();self.wfile.write(data)

    def redirect(self, url: str):
        url=str(url or '/')
        if not url.startswith('/') or url.startswith('//') or '\\' in url or any(ord(c)<32 or ord(c)==127 for c in url):url='/'
        url=quote(url,safe="/%?=&:#-._~!$'()*+,;@[]")
        if getattr(self,'_autosave_mode',False) and getattr(self,'_rk_autosave_committed',False):
            self._rk_autosave_committed=False
            self.send_response(204); self.send_header('X-RK-Autosave-Ack','1'); self.send_header('X-RK-Autosave-Location',url); self.send_header('Cache-Control','no-store'); self.end_headers(); return
        self.send_response(303); self.send_header('Location',url); self.end_headers()

    def send_no_content(self):
        self.send_response(204); self.send_header('Cache-Control','no-store'); self.end_headers()

    def send_asset(self, name: str):
        safe = Path(name).name
        # Wszystkie zasoby interfejsu mają jedno źródło. Dawne duplikaty z
        # katalogu głównego powodowały rozjazdy stylów między ekranami.
        path = BASE_DIR / 'assets' / safe
        if not path.is_file():
            return self.send_error(404)
        stat = path.stat()
        cache_key = str(path)
        with _ASSET_CACHE_LOCK:
            cached = _ASSET_CACHE.get(cache_key)
            if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
                _, _, data, ctype, etag = cached
            else:
                data = path.read_bytes()
                ctype = mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
                etag = '"' + hashlib.sha256(data).hexdigest()[:20] + '"'
                _ASSET_CACHE[cache_key] = (stat.st_mtime_ns, stat.st_size, data, ctype, etag)
        if self.headers.get('If-None-Match') == etag:
            self.send_response(304)
            self.send_header('ETag', etag)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('ETag', etag)
        if safe == 'service-worker.js':
            self.send_header('Cache-Control','no-cache, no-store, must-revalidate')
            self.send_header('Service-Worker-Allowed','/')
        else:
            self.send_header('Cache-Control', 'public, max-age=86400')
        self.end_headers(); self.wfile.write(data)

    def read_post(self):
        raw_length = self.headers.get("Content-Length", "0") or "0"
        try:
            length = int(raw_length)
        except (TypeError, ValueError):
            raise ValueError("Nieprawidłowy nagłówek Content-Length.")
        if length < 0:
            raise ValueError("Nieprawidłowy rozmiar żądania.")
        if length > MAX_POST_BYTES:
            raise OverflowError(f"Przesyłany formularz jest zbyt duży. Maksymalny rozmiar to {MAX_POST_BYTES // 1024 // 1024} MB.")
        body = self.rfile.read(length)
        if len(body) != length:
            raise ValueError("Przesyłanie zostało przerwane przed odebraniem całego formularza.")
        ctype = self.headers.get("Content-Type", "")
        if ctype.startswith("multipart/form-data"):
            return parse_multipart(self.headers, body)
        fields = {k: v[-1] for k,v in parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True).items()}
        return fields, {}

    def cookie_value(self, name: str) -> str:
        raw=self.headers.get('Cookie','')
        try:
            c=SimpleCookie(); c.load(raw)
            return unquote(c[name].value) if name in c else ''
        except Exception:
            return ''

    def current_author(self, fields=None) -> str:
        user = current_request_user()
        return (user['author_name'] if user else '')[:120]

    def set_session_cookie(self, token: str):
        secure='; Secure' if os.getenv('RK_HTTPS_PROXY','0').lower() in ('1','true','yes') else ''
        self.send_header('Set-Cookie',f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_HOURS*3600}"+secure)

    def clear_session_cookie(self):
        self.send_header('Set-Cookie', f"{SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0")

    def websocket_presence(self, tab_id: str):
        """Minimalny WebSocket służący wyłącznie do wykrywania obecności karty."""
        tab_id = (tab_id or '')[:120]
        key = (self.headers.get('Sec-WebSocket-Key') or '').strip()
        upgrade = (self.headers.get('Upgrade') or '').lower()
        if not tab_id or upgrade != 'websocket' or not key:
            return self.send_error(400, 'Nieprawidłowe połączenie WebSocket')
        guid = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
        accept = base64.b64encode(hashlib.sha1((key + guid).encode('ascii')).digest()).decode('ascii')
        self.send_response(101, 'Switching Protocols')
        self.send_header('Upgrade', 'websocket')
        self.send_header('Connection', 'Upgrade')
        self.send_header('Sec-WebSocket-Accept', accept)
        self.end_headers()
        self.close_connection = True
        client_heartbeat(tab_id)
        sock = self.connection
        old_timeout = sock.gettimeout()
        try:
            sock.settimeout(0.25)
            while not getattr(self.server,"draining",threading.Event()).is_set():
                try:
                    first = sock.recv(2)
                except socket.timeout:
                    client_heartbeat(tab_id)
                    continue
                if not first or len(first) < 2:
                    break
                b1, b2 = first[0], first[1]
                opcode = b1 & 0x0F
                masked = bool(b2 & 0x80)
                length = b2 & 0x7F
                if length == 126:
                    raw = self._recv_exact(sock, 2)
                    if raw is None: break
                    length = struct.unpack('!H', raw)[0]
                elif length == 127:
                    raw = self._recv_exact(sock, 8)
                    if raw is None: break
                    length = struct.unpack('!Q', raw)[0]
                if not masked or length>4096 or (opcode>=8 and length>125):break
                mask = self._recv_exact(sock, 4) if masked else b''
                if masked and mask is None: break
                payload = self._recv_exact(sock, length) if length else b''
                if payload is None: break
                if masked and mask:
                    payload = bytes(ch ^ mask[i % 4] for i, ch in enumerate(payload))
                if opcode == 0x8:  # CLOSE
                    try: sock.sendall(b'\x88\x00')
                    except OSError: pass
                    break
                if opcode == 0x9:  # PING -> PONG
                    try:
                        plen = len(payload)
                        if plen < 126:
                            sock.sendall(bytes([0x8A, plen]) + payload)
                    except OSError:
                        break
                client_heartbeat(tab_id)
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError):
            pass
        finally:
            try: sock.settimeout(old_timeout)
            except OSError: pass
            client_closing(tab_id)

    def _recv_exact(self, sock, count: int):
        data = bytearray()
        deadline=time.monotonic()+3
        while len(data) < count:
            if time.monotonic()>=deadline or getattr(self.server,"draining",threading.Event()).is_set():return None
            try:
                chunk = sock.recv(count - len(data))
            except socket.timeout:
                continue
            except OSError:
                return None
            if not chunk:
                return None
            data.extend(chunk)
        return bytes(data)

    def mutation_case_id(self,path,fields):
        m=re.fullmatch(r"/case/(\d+)/(?:update|delete|party|event|task|document|relation|external-signature|note|next-action|process-event|next-action/complete|smart-link|law-link|strategy|assertion|claim|document-event)",path)
        if m: return int(m.group(1))
        if path in {'/task/create','/deadline/create','/quick/event','/quick/note','/quick/document','/alert/create'}:
            try: return int(fields.get('case_id','0') or 0) or None
            except (TypeError,ValueError): return None
        mm=re.fullmatch(r"/assertion/(\d+)/evidence",path)
        if mm:
            with db() as con:
                r=con.execute('SELECT case_id cid FROM case_assertions WHERE id=?',(int(mm.group(1)),)).fetchone()
            return int(r['cid']) if r else None
        mm=re.fullmatch(r"/evidence/(\d+)/delete",path)
        if mm:
            with db() as con:
                r=con.execute('SELECT a.case_id cid FROM case_evidence e JOIN case_assertions a ON a.id=e.assertion_id WHERE e.id=?',(int(mm.group(1)),)).fetchone()
            return int(r['cid']) if r else None
        mm=re.fullmatch(r"/document/(\d+)/version/(\d+)/restore",path)
        if mm:
            with db() as con:
                r=con.execute('SELECT case_id cid FROM documents WHERE id=?',(int(mm.group(1)),)).fetchone()
            return int(r['cid']) if r else None
        mapping=[('party','parties','case_id'),('event','events','case_id'),('process-event','process_events','case_id'),('task','tasks','case_id'),('document','documents','case_id'),('external-signature','case_external_signatures','case_id'),('note','case_notes','case_id'),('case-entity','case_entities','case_id'),('checklist/item','case_checklist_items','case_id'),('smart-link','smart_links','case_id'),('alert','alerts','case_id'),('law-case-link','law_case_links','case_id'),('deadline-suggestion','deadline_suggestions','case_id'),('assertion','case_assertions','case_id'),('claim','case_claims','case_id'),('document-event','document_events','case_id')]
        for prefix,table,col in mapping:
            mm=re.fullmatch(rf"/{re.escape(prefix)}/(\d+)/(?:update|delete|toggle|accept)",path)
            if mm:
                with db() as con:
                    r=con.execute(f"SELECT {col} cid FROM {table} WHERE id=?",(int(mm.group(1)),)).fetchone()
                return int(r['cid']) if r else None
        mm=re.fullmatch(r"/relation/(\d+)/(?:update|delete)",path)
        if mm:
            with db() as con:
                r=con.execute('SELECT source_case_id cid FROM case_relations WHERE id=?',(int(mm.group(1)),)).fetchone()
            return int(r['cid']) if r else None
        return None

    def do_GET(self):
        path = urlparse(self.path).path
        if path.startswith('/assets/') or path in ('/system/ws','/system/heartbeat','/manifest.webmanifest','/service-worker.js'):
            return self._handle_get()
        with data_guard():
            return self._handle_get()

    def _handle_get(self):
        _REQUEST_CONTEXT.remote_addr = self.client_address[0] if self.client_address else ''
        _REQUEST_CONTEXT.signature_cache = {}
        u = urlparse(self.path)
        path, qs = u.path, parse_qs(u.query)
        if path.startswith('/assets/'):
            return self.send_asset(path.split('/')[-1])
        if path == '/manifest.webmanifest': return self.send_asset('manifest.webmanifest')
        if path == '/service-worker.js': return self.send_asset('service-worker.js')
        if path == "/system/heartbeat":
            client_heartbeat((qs.get("tab") or [""])[0]); return self.send_no_content()
        if path == "/system/ws":
            if not self.require_auth(): return
            return self.websocket_presence((qs.get("tab") or [""])[0])
        if path == '/setup': return self.setup_page()
        if path == '/login': return self.login_page(qs)
        if not self.require_auth():
            return
        try:
            if self.dev5_access_get(path, qs): return
            if self.billing_get(path, qs): return
            if self.cb_get(path, qs): return
            if self.ux6_get(path, qs): return
            if self.dev4_get(path, qs): return
            if self.dev3_get(path, qs): return
            if dispatch_static_get(self, path, qs): return
            if path == '/onboarding': return self.onboarding_page()
            if path == '/account': return self.account_page()
            if path == '/admin/users': return self.users_page()
            if path == '/admin/user/new': return self.user_new_page()
            if re.fullmatch(r"/admin/user/\d+/edit", path): return self.user_edit_page(int(path.split('/')[3]))




            if re.fullmatch(r"/appointment/\d+",path): return self.appointment_page(int(path.split("/")[2]))
            if re.fullmatch(r"/case/\d+/sidecases",path): return self.sidecase_page(int(path.split("/")[2]))
            if path == "/law": return self.law_page(qs)
            if re.fullmatch(r"/law/[A-Za-z0-9_-]+", path): return self.law_page(qs, path.split("/")[2].upper())






            if re.fullmatch(r"/case/\d+/chronology",path): return self.caseflow_chronology(int(path.split("/")[2]),qs)
            if re.fullmatch(r"/task/\d+/dependencies",path): return self.caseflow_dependencies_page(int(path.split("/")[2]))




            if re.fullmatch(r"/entity/\d+", path): return self.entity_view(int(path.split("/")[2]))
            if re.fullmatch(r"/entity/\d+/edit", path): return self.entity_edit_page(int(path.split("/")[2]))






            if re.fullmatch(r"/case/\d+/export/package", path): return self.case_export_package(int(path.split("/")[2]))




            if re.fullmatch(r"/case/\d+/history", path): return self.case_history_page(int(path.split("/")[2]))
            if re.fullmatch(r"/process-event/\d+/edit", path): return self.process_event_edit(int(path.split("/")[2]))
            if re.fullmatch(r"/case/\d+", path): return self.case_view(int(path.split("/")[-1]), qs)
            if re.fullmatch(r"/case/\d+/edit", path): return self.case_edit(int(path.split("/")[-2]))
            if re.fullmatch(r"/case/\d+/delete", path): return self.case_delete_confirm(int(path.split("/")[-2]))
            if re.fullmatch(r"/case/\d+/export", path): return self.case_export_page(int(path.split("/")[-2]))
            if re.fullmatch(r"/case/\d+/export/pdf", path): return self.case_export_pdf(int(path.split("/")[-3]), qs, None)
            if re.fullmatch(r"/party/\d+/edit", path): return self.party_edit(int(path.split("/")[2]))
            if re.fullmatch(r"/event/\d+/edit", path): return self.event_edit(int(path.split("/")[2]))
            if re.fullmatch(r"/task/\d+/edit", path): return self.task_edit(int(path.split("/")[2]), qs)
            if re.fullmatch(r"/document/\d+/edit", path): return self.document_edit(int(path.split("/")[2]))
            if re.fullmatch(r"/relation/\d+/edit", path): return self.relation_edit(int(path.split("/")[2]))
            if re.fullmatch(r"/external-signature/\d+/edit", path): return self.external_signature_edit(int(path.split("/")[2]))


            if path == "/drafts":
                if (qs.get('view') or ['projects'])[0] == 'templates':
                    return self.draft_templates_page()
                return self.drafts_page(qs)
            if path == "/draft/new": return self.draft_new_page(qs)
            if path == "/draft/templates": return self.redirect('/drafts?view=templates')
            if re.fullmatch(r"/draft/\d+", path): return self.draft_view(int(path.split("/")[2]))
            if re.fullmatch(r"/draft/\d+/edit", path): return self.draft_edit_page(int(path.split("/")[2]))
            if re.fullmatch(r"/draft/\d+/file", path): return self.draft_inline_file(int(path.split("/")[2]))
            if re.fullmatch(r"/draft/\d+/download", path): return self.draft_download(int(path.split("/")[2]))


            if re.fullmatch(r"/powers/\d+/edit",path): return self.power_edit_page(int(path.split("/")[2]))
            if re.fullmatch(r"/document/\d+/links",path): return self.document_links_page(int(path.split("/")[2]))




            if re.fullmatch(r"/correspondence/\d+/edit",path): return self.correspondence_form(record_id=int(path.split("/")[2]))
            if re.fullmatch(r"/correspondence/\d+",path): return self.correspondence_detail(int(path.split("/")[2]))
            if re.fullmatch(r"/workflow/review/\d+",path): return self.action_center_review_page(int(path.split("/")[3]))
            if re.fullmatch(r"/inbox/\d+/file", path): return self.inbox_file(int(path.split("/")[2]))
            if re.fullmatch(r"/inbox/\d+", path): return self.inbox_review(int(path.split("/")[2]))




            if re.fullmatch(r"/document/\d+/open", path): return self.document_view(int(path.split("/")[2]), qs)
            if re.fullmatch(r"/document/\d+/download", path): return self.document_file(int(path.split("/")[2]), download=True)
            if re.fullmatch(r"/document/\d+/file", path): return self.document_file(int(path.split("/")[2]), download=False)
            if re.fullmatch(r"/document/\d+/page/\d+", path): return self.document_pdf_page(int(path.split("/")[2]), int(path.split("/")[4]))
            mm=re.fullmatch(r"/preview/(document|draft|inbox)/(\d+)/(?:page/(\d+)|image)",path)
            if mm: return self.unified_preview_asset(mm.group(1),int(mm.group(2)),
                "page" if mm.group(3) else "image",int(mm.group(3)) if mm.group(3) else None)
            self.send_error(404)
        except Exception as e:
            log_app_exception(path, e)
            self.send_html(layout("Nie udało się wykonać operacji", f'<div class="card friendly-error"><div class="friendly-error-icon">!</div><h1>Coś poszło nie tak</h1><p>Nie udało się otworzyć tej części programu. Twoje zapisane dane nie zostały usunięte.</p><p><a class="btn primary" href="/">Wróć do pulpitu</a></p><details><summary>Pokaż szczegóły techniczne</summary><pre>{esc(str(e))}</pre><div class="small muted">Log: {esc(str(ERROR_LOG))}</div></details></div>'), 500)

    def do_POST(self):
        self._autosave_mode=False; self._rk_autosave_committed=False
        _REQUEST_CONTEXT.remote_addr = self.client_address[0] if self.client_address else ''
        _REQUEST_CONTEXT.signature_cache = {}
        u = urlparse(self.path); path = u.path
        # Deny unauthenticated large uploads BEFORE loading request bodies.
        if path not in ('/setup','/login','/system/closing','/desktop/quit'):
            if not self.require_auth(): return
        try:
            fields, files = self.read_post()
        except OverflowError as exc:
            log_event(f"Odrzucono zbyt duże żądanie {path}: {exc}", "WARNING")
            recovery_hint = ("<p>Dużą pełną kopię przywróć offline: zamknij wszystkie instancje RK KANCELARIA, uruchom ODZYSKAJ_DANE.bat obok EXE (lub python desktop.py --recover-snapshot) i wybierz snapshot. <a href='/recovery'>Wróć do Recovery</a>.</p>" if path=='/recovery/snapshot-import' else '')
            return self.send_html(auth_layout('Plik jest zbyt duży', f"<div class='error'><b>Nie odebrano pliku.</b><br>{esc(str(exc))}</div>{recovery_hint}"), 413)
        except Exception as exc:
            log_app_exception(path + '/read-post', exc)
            return self.send_html(auth_layout('Błąd formularza', f"<div class='error'><b>Nie udało się odczytać przesłanych danych.</b><br>{esc(str(exc))}</div>"), 400)
        if not same_origin_request(self.headers):
            return self.send_html(auth_layout('Odrzucone żądanie','<div class="error">Niedozwolone pochodzenie żądania.</div>'),403)
        if path not in ('/setup','/login','/system/closing','/desktop/quit'):
            if not csrf_valid(self.cookie_value(SESSION_COOKIE),fields,self.headers):
                return self.send_html(auth_layout('Odrzucone żądanie','<div class="error">Nieprawidłowy token formularza. Odśwież stronę i spróbuj ponownie.</div>'),403)
        with data_guard():
            return self._handle_post(path, fields, files, u)

    def _handle_post(self, path, fields, files, u):
        if path == "/system/closing":
            client_closing((parse_qs(u.query).get("tab") or [""])[0]); return self.send_no_content()
        if PENDING_RESTORE_MARKER.exists() and path not in ('/login','/desktop/quit'):
            return self.send_html(auth_layout('Oczekujące przywracanie','<div class="note">Uruchom program ponownie przed dokonaniem zmian.</div>'),409)
        if path == '/setup': return self.setup_create(fields)
        if path == '/login': return self.login_submit(fields)
        if path == '/desktop/quit' and DESKTOP_MODE:
            try:
                DESKTOP_EXIT_FLAG.parent.mkdir(parents=True, exist_ok=True)
                DESKTOP_EXIT_FLAG.write_text(str(time.time()), encoding='utf-8')
            except Exception as exc:
                log_app_exception('/desktop/quit', exc)
            return self.send_html(auth_layout('Zamykanie', "<div class='note'><b>RK KANCELARIA jest zamykana…</b></div>"))
        if not self.require_auth():
            return
        self._autosave_mode = fields.get("_autosave", "") == "1" or self.headers.get("X-Sprawnik-Autosave") == "1"
        # Kontrola pozostaje dla zgodności ze starszymi bazami. Sam status
        # „zakończona” nie odbiera już możliwości edycji sprawy.
        if not re.fullmatch(r"/case/\d+/(?:unlock|lock|reopen|pin|duplicate|delete)", path):
            cid_ro=self.mutation_case_id(path,fields)
            if cid_ro:
                with db() as con: ro=case_read_only(con,cid_ro)
                if ro:
                    return self.send_html(layout('Sprawa tylko do odczytu',f"<div class='readonly-banner'><b>Sprawa jest zakończona i zablokowana.</b> Administrator może ją odblokować z karty sprawy. <a class='btn' href='/case/{cid_ro}'>Wróć</a></div>",'cases'),403)
        try:




            if self.dev5_access_post(path, fields, files): return
            if self.billing_post(path, fields): return
            if self.cb_post(path, fields): return
            if self.ux6_post(path, fields, files): return
            if self.dev4_post(path, fields, files): return
            if self.dev3_post(path, fields, files): return
            if dispatch_static_post(self, path, fields, files): return
            if re.fullmatch(r"/admin/user/\d+/update", path): return self.user_update(int(path.split('/')[3]), fields)
            if re.fullmatch(r"/admin/user/\d+/password", path): return self.user_password_reset(int(path.split('/')[3]), fields)
            if re.fullmatch(r"/admin/user/\d+/delete", path): return self.user_delete(int(path.split('/')[3]), fields)

            if re.fullmatch(r"/entity/\d+/update", path): return self.entity_update(int(path.split('/')[2]), fields)
            if re.fullmatch(r"/case/\d+/entity", path): return self.case_entity_add(int(path.split('/')[2]), fields)
            if re.fullmatch(r"/case-entity/\d+/delete", path): return self.case_entity_delete(int(path.split('/')[2]), fields)

            if re.fullmatch(r"/checklist/template/\d+/delete", path): return self.checklist_template_delete(int(path.split('/')[3]), fields)
            if re.fullmatch(r"/case/\d+/checklist/apply", path): return self.case_checklist_apply(int(path.split('/')[2]), fields)
            if re.fullmatch(r"/case/\d+/checklist/add", path): return self.case_checklist_add(int(path.split('/')[2]), fields)
            if re.fullmatch(r"/checklist/item/\d+/toggle", path): return self.checklist_item_toggle(int(path.split('/')[3]), fields)
            if re.fullmatch(r"/checklist/item/\d+/delete", path): return self.checklist_item_delete(int(path.split('/')[3]), fields)
            if re.fullmatch(r"/case/\d+/unlock", path): return self.case_unlock(int(path.split('/')[2]), fields)
            if re.fullmatch(r"/case/\d+/lock", path): return self.case_lock(int(path.split('/')[2]), fields)
            if re.fullmatch(r"/case/\d+/reopen", path): return self.case_reopen(int(path.split('/')[2]), fields)














            if re.fullmatch(r"/document/\d+/relocate", path): return self.document_relocate(int(path.split("/")[2]), fields, files)
            if re.fullmatch(r"/document/\d+/open-default", path): return self.document_open_default(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/document/\d+/open-folder", path): return self.document_open_folder(int(path.split("/")[2]), fields)
            if path == "/case/import": return self.case_import(fields, files)
            if path == "/draft/create": return self.draft_create(fields, files)
            if path == "/draft/template/create": return self.draft_template_create(fields)
            if re.fullmatch(r"/draft/template/\d+/delete", path): return self.draft_template_delete(int(path.split("/")[3]), fields)
            if path == "/draft/from-template": return self.draft_from_template(fields)
            if re.fullmatch(r"/draft/\d+/version/\d+/restore", path): return self.draft_version_restore(int(path.split("/")[2]), int(path.split("/")[4]), fields)
            if re.fullmatch(r"/draft/\d+/update", path): return self.draft_update(int(path.split("/")[2]), fields, files)
            if re.fullmatch(r"/draft/\d+/archive", path): return self.draft_archive(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/draft/\d+/to-document", path): return self.draft_to_document(int(path.split("/")[2]), fields)
            if path == "/alert/create": return self.alert_create(fields)
            if re.fullmatch(r"/alert/\d+/toggle", path): return self.alert_toggle(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/alert/\d+/delete", path): return self.alert_delete(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/smart-link", path): return self.smart_link_add(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/smart-link/\d+/delete", path): return self.smart_link_delete(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/law/[A-Za-z0-9_-]+/update", path): return self.law_update(path.split("/")[2].upper(), fields)
            if path == "/law/add-eli": return self.law_add_eli(fields)
            if re.fullmatch(r"/case/\d+/law-link", path): return self.case_law_link_add(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/strategy", path): return self.case_strategy_update(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/assertion", path): return self.case_assertion_add(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/assertion/\d+/update", path): return self.case_assertion_update(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/assertion/\d+/delete", path): return self.case_assertion_delete(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/assertion/\d+/evidence", path): return self.case_evidence_add(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/evidence/\d+/delete", path): return self.case_evidence_delete(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/claim", path): return self.case_claim_add(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/claim/\d+/update", path): return self.case_claim_update(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/claim/\d+/delete", path): return self.case_claim_delete(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/document-event", path): return self.document_event_add(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/document-event/\d+/delete", path): return self.document_event_delete(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/law-case-link/\d+/delete", path): return self.case_law_link_delete(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/document/\d+/suggest-deadlines", path): return self.document_deadline_suggest(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/deadline-suggestion/\d+/accept", path): return self.deadline_suggestion_accept(int(path.split("/")[2]), fields)
            if path == "/case/create": return self.case_create(fields)
            if path == "/task/create": return self.task_add_global(fields)
            if path == "/powers/save": return self.power_save(fields)
            if path == "/powers/remove": return self.power_remove(fields)
            if re.fullmatch(r"/document/\d+/link",path): return self.document_link_add(int(path.split("/")[2]),fields)
            if re.fullmatch(r"/document/\d+/unlink",path): return self.document_link_remove(int(path.split("/")[2]),fields)
            if path == "/inbox/upload": return self.inbox_upload(fields, files)
            if re.fullmatch(r"/inbox/\d+/retry",path): return self.inbox_retry(int(path.split('/')[2]),fields)
            if path == "/correspondence/create": return self.correspondence_save(fields)
            if re.fullmatch(r"/correspondence/\d+/update",path): return self.correspondence_save(fields,int(path.split("/")[2]))
            if re.fullmatch(r"/correspondence/\d+/followup",path): return self.correspondence_followup(int(path.split("/")[2]),fields)
            if re.fullmatch(r"/workflow/analyze/(document|draft)/\d+",path):
                return self.action_center_analyze(path.split("/")[3],int(path.split("/")[4]),fields)
            if re.fullmatch(r"/workflow/review/\d+/decide",path):
                return self.action_center_decide(int(path.split("/")[3]),fields)
            if re.fullmatch(r"/workflow/review/\d+/add",path):
                return self.action_center_add(int(path.split("/")[3]),fields)
            if re.fullmatch(r"/inbox/\d+/approve", path): return self.inbox_approve(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/inbox/\d+/discard", path): return self.inbox_discard(int(path.split("/")[2]), fields)
            if path == "/view/save": return self.saved_view_save(fields)
            if re.fullmatch(r"/view/\d+/delete", path): return self.saved_view_delete(int(path.split('/')[2]), fields)
            if path == "/deadline/create": return self.deadline_create(fields)
            if re.fullmatch(r"/task/\d+/dependencies/add",path): return self.caseflow_dependency_add(int(path.split("/")[2]),fields)
            if re.fullmatch(r"/task-dependency/\d+/remove",path): return self.caseflow_dependency_remove(int(path.split("/")[2]),fields)
            if re.fullmatch(r"/task/\d+/force-complete",path): return self.caseflow_force_complete(int(path.split("/")[2]),fields)
            if path == "/case-category/create": return self.category_create(fields)
            if re.fullmatch(r"/case-category/\d+/rename",path): return self.category_rename(int(path.split("/")[2]),fields)
            if path == "/appointment/create": return self.appointment_save(fields)
            if re.fullmatch(r"/appointment/\d+/update",path): return self.appointment_save(fields,int(path.split("/")[2]))
            if re.fullmatch(r"/appointment/\d+/delete",path): return self.appointment_delete(int(path.split("/")[2]),fields)
            if re.fullmatch(r"/appointment/\d+/restore",path): return self.appointment_restore(int(path.split("/")[2]),fields)
            if re.fullmatch(r"/task/\d+/assignees",path): return self.task_assignments_save(int(path.split("/")[2]),fields)
            if re.fullmatch(r"/case/\d+/sidecase",path): return self.sidecase_create(int(path.split("/")[2]),fields)
            if re.fullmatch(r"/sidecase/\d+/status",path): return self.sidecase_status(int(path.split("/")[2]),fields)
            if re.fullmatch(r"/case/\d+/clear-next-date",path): return self.clear_case_next_date(int(path.split("/")[2]),fields)
            if path == "/quick/event": return self.quick_event_add(fields)
            if path == "/quick/note": return self.quick_note_add(fields)
            if path == "/quick/document": return self.quick_document_add(fields, files)
            if re.fullmatch(r"/case/\d+/update", path): return self.case_update(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/next-action", path): return self.case_next_action(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/next-action/complete", path): return self.case_next_action_complete(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/process-event", path): return self.process_event_add(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/delete", path): return self.case_delete(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/pin", path): return self.case_pin_toggle(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/duplicate", path): return self.case_duplicate(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/party", path): return self.party_add(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/event", path): return self.event_add(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/task", path): return self.task_add(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/document", path): return self.document_add(int(path.split("/")[2]), fields, files)
            if re.fullmatch(r"/case/\d+/relation", path): return self.relation_add(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/external-signature", path): return self.external_signature_add(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/note", path): return self.note_add(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/note/\d+/delete", path): return self.note_delete(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/case/\d+/export/pdf", path): return self.case_export_pdf(int(path.split("/")[2]), {}, fields)
            if re.fullmatch(r"/party/\d+/update", path): return self.party_update(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/event/\d+/update", path): return self.event_update(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/process-event/\d+/update", path): return self.process_event_update(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/process-event/\d+/toggle", path): return self.process_event_toggle(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/process-event/\d+/delete", path): return self.process_event_delete(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/task/\d+/update", path): return self.task_update(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/document/\d+/update", path): return self.document_update(int(path.split("/")[2]), fields, files)
            if re.fullmatch(r"/document/\d+/version/\d+/restore", path): return self.document_version_restore(int(path.split("/")[2]),int(path.split("/")[4]),fields)
            if re.fullmatch(r"/relation/\d+/update", path): return self.relation_update(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/external-signature/\d+/update", path): return self.external_signature_update(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/task/\d+/toggle", path): return self.task_toggle(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/task/\d+/delete", path): return self.task_delete(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/event/\d+/delete", path): return self.event_delete(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/document/\d+/delete", path): return self.document_delete(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/party/\d+/delete", path): return self.party_delete(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/relation/\d+/delete", path): return self.relation_delete(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/external-signature/\d+/delete", path): return self.external_signature_delete(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/trash/\d+/restore", path): return self.trash_restore(int(path.split("/")[2]), fields)
            if re.fullmatch(r"/trash/\d+/purge", path): return self.trash_purge(int(path.split("/")[2]), fields)
            self.send_error(404)
        except Exception as e:
            log_app_exception(path, e)
            self.send_html(layout("Nie udało się wykonać operacji", f'<div class="card friendly-error"><div class="friendly-error-icon">!</div><h1>Coś poszło nie tak</h1><p>Nie udało się dokończyć czynności. Sprawdź, czy zmiana jest widoczna, zanim spróbujesz ponownie. Szczegóły są w logu.</p><p><a class="btn primary" href="/">Wróć do pulpitu</a></p><details><summary>Pokaż szczegóły techniczne</summary><pre>{esc(str(e))}</pre><div class="small muted">Log: {esc(str(ERROR_LOG))}</div></details></div>'), 500)

    def setup_page(self, error=''):
        if user_count() > 0:
            return self.redirect('/login')
        err = f"<div class='error'>{esc(error)}</div>" if error else "<div class='note'>Pierwsze uruchomienie: utwórz konto administratora. Będzie ono zarządzać pozostałymi kontami.</div>"
        body=f"""{err}<form method='post' action='/setup'><label>Login administratora</label><input name='username' autocomplete='username' required><label>Autor wpisów / imię i nazwisko</label><input name='author_name' value='{APP_AUTHOR}' required><label>Funkcja</label><input name='function' placeholder='np. Adwokat, Aplikant, Asystent, Prawnik'><label>Hasło</label><input type='password' name='password' autocomplete='new-password' minlength='8' required><label>Powtórz hasło</label><input type='password' name='password2' autocomplete='new-password' minlength='8' required><button>Utwórz konto administratora</button></form>"""
        self.send_html(auth_layout('Pierwsza konfiguracja',body))

    def setup_create(self, f):
        if user_count() > 0:
            return self.redirect('/login')
        username=normalize_username(f.get('username','') or '')
        author=(f.get('author_name','') or '').strip()[:120]
        function=(f.get('function','') or '').strip()[:120]
        pw=f.get('password','') or ''; pw2=f.get('password2','') or ''
        if not valid_username(username): return self.setup_page('Login musi mieć 3–80 znaków. Może zawierać litery (także polskie), cyfry, spacje, kropkę, _, @ lub -.')
        if not author: return self.setup_page('Podaj autora wpisów.')
        if len(pw)<8: return self.setup_page('Hasło musi mieć co najmniej 8 znaków.')
        if pw!=pw2: return self.setup_page('Hasła nie są identyczne.')
        ph,salt=password_hash(pw)
        with db() as con:
            cur=con.execute("INSERT INTO users(username,author_name,password_hash,password_salt,role,function,is_active) VALUES(?,?,?,?, 'admin',?,1)",(username,author,ph,salt,function))
            uid=cur.lastrowid
        token=make_session(uid)
        self.send_response(303); self.send_header('Location','/onboarding'); self.set_session_cookie(token); self.end_headers()

    def onboarding_page(self):
        with db() as con:
            case_count=con.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
            task_count=con.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
            doc_count=con.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        case_state='done' if case_count else 'current'
        work_state='done' if (task_count or doc_count) else ('current' if case_count else '')
        body=f"""<div class='onboarding-wrap'><div class='onboarding-hero'><div class='eyebrow'>WITAJ W RK KANCELARIA</div><h1>Trzy kroki i możesz pracować</h1><p>Nie musisz poznawać całego programu. Zacznij od sprawy, a reszta pojawi się wtedy, kiedy będzie potrzebna.</p></div><div class='onboarding-steps'><div class='onboarding-step done'><span>1</span><div><b>Konto gotowe</b><small>Jesteś zalogowany. Program zapisuje autora każdej czynności.</small></div><strong>✓</strong></div><div class='onboarding-step {case_state}'><span>2</span><div><b>Dodaj pierwszą sprawę</b><small>Wystarczy nazwa i jedno zdanie: czego dotyczy sprawa.</small></div><a class='btn primary' href='/case/new'>{'Dodaj sprawę' if not case_count else 'Sprawy'}</a></div><div class='onboarding-step {work_state}'><span>3</span><div><b>Dodaj zadanie albo dokument</b><small>To wystarczy, aby zacząć korzystać z pulpitu i historii sprawy.</small></div><a class='btn' href='/quick-add'>Szybko dodaj</a></div></div><div class='onboarding-footer'><a class='btn primary' href='/'>Przejdź do pulpitu</a><span class='small muted'>Zaawansowane funkcje znajdziesz później w sekcji System.</span></div></div>"""
        self.send_html(layout('Pierwsze kroki',body,'dashboard'))

    def login_page(self, qs=None, error=''):
        if user_count()==0: return self.redirect('/setup')
        if self.is_authorized(): return self.redirect('/')
        qerr=(qs or {}).get('error',[''])[0] if qs else ''
        msg=error or ('Nieprawidłowy login lub hasło.' if qerr else '')
        err=f"<div class='error'>{esc(msg)}</div>" if msg else ''
        close_btn = ""
        if DESKTOP_MODE:
            close_btn = """<form method='post' action='/desktop/quit'><button type='submit' style='margin-top:10px;background:#fff;color:#7d2828;border:1px solid #d9b6b6'>Zamknij program</button></form>"""
        body=f"""{err}<form method='post' action='/login'><label>Login</label><input name='username' autocomplete='username' autofocus required><label>Hasło</label><input type='password' name='password' autocomplete='current-password' required><button>Zaloguj</button></form>{close_btn}"""
        self.send_html(auth_layout('Logowanie',body))

    def login_submit(self, f):
        username=normalize_username(f.get('username','') or ''); pw=f.get('password','') or ''
        with db() as con:
            u=con.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE AND is_active=1",(username,)).fetchone()
        if not u or not verify_password(pw,u['password_hash'],u['password_salt']):
            return self.login_page(error='Nieprawidłowy login lub hasło albo konto jest nieaktywne.')
        token=make_session(u['id'])
        self.send_response(303); self.send_header('Location','/'); self.set_session_cookie(token); self.end_headers()

    def logout_submit(self):
        token=self.cookie_value(SESSION_COOKIE); destroy_session(token)
        self.send_response(303); self.send_header('Location','/login'); self.clear_session_cookie(); self.end_headers()

    def account_page(self, message=''):
        u=current_request_user()
        notice=f"<div class='notice'>{esc(message)}</div>" if message else ''
        role='Administrator' if u['role']=='admin' else 'Użytkownik'
        body=f"""<div class='topbar'><div><h1>Moje konto</h1><div class='sub'>Edytuj własny login, autora wpisów, funkcję i hasło.</div></div><a class='btn' href='/'>Wróć</a></div>{notice}<div class='grid'><div class='card span6'><h2>Dane konta</h2><form method='post' action='/account/update' class='form-grid'><div class='full'><label>Login</label><input name='username' value='{esc(u['username'])}' required><div class='small muted'>Login może zawierać spacje, np. „Robert Kłosowski”.</div></div><div class='full'><label>Autor wpisów</label><input name='author_name' value='{esc(u['author_name'])}' required></div><div class='full'><label>Funkcja</label><input name='function' value='{esc(u['function'])}' placeholder='np. Adwokat, Aplikant, Asystent, Prawnik'></div><div class='full'><label>Uprawnienia</label><input value='{role}' disabled></div><div class='full'><button class='btn primary'>Zapisz moje dane</button></div></form><p class='small muted'>Zmiana autora wpływa tylko na nowe wpisy. Dotychczasowe rekordy zachowują autora zapisanego w chwili ich utworzenia lub modyfikacji.</p></div><div class='card span6'><h2>Zmień hasło</h2><form method='post' action='/account/password'><label>Obecne hasło</label><input type='password' name='current_password' required><label>Nowe hasło</label><input type='password' name='new_password' minlength='8' required><label>Powtórz nowe hasło</label><input type='password' name='new_password2' minlength='8' required><button class='btn primary' style='margin-top:12px'>Zmień hasło</button></form></div></div>"""
        self.send_html(layout('Moje konto',body))

    def account_update(self, f):
        u=current_request_user()
        username=normalize_username(f.get('username','') or '')
        author=(f.get('author_name','') or '').strip()[:120]
        function=(f.get('function','') or '').strip()[:120]
        if not valid_username(username):
            return self.account_page('Nieprawidłowy login. Dozwolone są litery, cyfry, spacje oraz . _ @ -.')
        if not author:
            return self.account_page('Podaj autora wpisów.')
        try:
            with db() as con:
                con.execute("UPDATE users SET username=?,author_name=?,function=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(username,author,function,u['id']))
        except sqlite3.IntegrityError:
            return self.account_page('Taki login już istnieje.')
        # Odśwież dane użytkownika w kontekście bieżącego żądania.
        with db() as con:
            _REQUEST_CONTEXT.user=con.execute("SELECT * FROM users WHERE id=?",(u['id'],)).fetchone()
        return self.account_page('Dane konta zostały zmienione.')

    def account_password(self, f):
        u=current_request_user(); cur=f.get('current_password','') or ''; new=f.get('new_password','') or ''; new2=f.get('new_password2','') or ''
        if not verify_password(cur,u['password_hash'],u['password_salt']): return self.account_page('Obecne hasło jest nieprawidłowe.')
        if len(new)<8: return self.account_page('Nowe hasło musi mieć co najmniej 8 znaków.')
        if new!=new2: return self.account_page('Nowe hasła nie są identyczne.')
        ph,salt=password_hash(new)
        with db() as con: con.execute("UPDATE users SET password_hash=?,password_salt=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(ph,salt,u['id']))
        return self.account_page('Hasło zostało zmienione.')

    def users_page(self, message=''):
        if not self.require_admin(): return
        with db() as con: rows=con.execute("SELECT * FROM users ORDER BY is_active DESC, role='admin' DESC, author_name COLLATE NOCASE").fetchall()
        trs=[]
        for r in rows:
            role='Administrator' if r['role']=='admin' else 'Użytkownik'; active='Aktywne' if r['is_active'] else 'Nieaktywne'
            trs.append(f"<tr><td><b>{esc(r['author_name'])}</b><div class='small muted'>@{esc(r['username'])}</div></td><td>{esc(r['function']) or '—'}</td><td>{role}</td><td>{active}</td><td>{esc(r['created_at'])}</td><td><a class='btn small' href='/admin/user/{r['id']}/edit'>Edytuj</a></td></tr>")
        notice=f"<div class='notice'>{esc(message)}</div>" if message else ''
        body=f"""<div class='topbar'><div><h1>Użytkownicy</h1><div class='sub'>Konta, funkcje, uprawnienia i autorzy wpisów.</div></div><a class='btn primary' href='/admin/user/new'>+ Nowe konto</a></div>{notice}<div class='card'><table><tr><th>Konto / autor</th><th>Funkcja</th><th>Uprawnienia</th><th>Status</th><th>Utworzono</th><th></th></tr>{''.join(trs)}</table></div>"""
        self.send_html(layout('Użytkownicy',body,'users'))

    def user_new_page(self, error=''):
        if not self.require_admin(): return
        err=f"<div class='notice' style='background:#fee2e2;color:#991b1b;border-color:#fecaca'>{esc(error)}</div>" if error else ''
        body=f"""<div class='topbar'><div><h1>Nowe konto</h1><div class='sub'>Autor wszystkich nowych wpisów będzie automatycznie pobierany z tego konta.</div></div><a class='btn' href='/admin/users'>Anuluj</a></div>{err}<div class='card'><form method='post' action='/admin/user/create' class='form-grid'><div><label>Login *</label><input name='username' required></div><div><label>Autor wpisów *</label><input name='author_name' placeholder='Imię i nazwisko' required></div><div><label>Funkcja</label><input name='function' placeholder='np. Adwokat, Aplikant, Asystent, Prawnik'></div><div><label>Uprawnienia</label><select name='role'><option value='user'>Użytkownik</option><option value='admin'>Administrator</option></select></div><div><label>Hasło startowe *</label><input type='password' name='password' minlength='8' required></div><div class='full'><button class='btn primary'>Utwórz konto</button></div></form></div>"""
        self.send_html(layout('Nowe konto',body,'users'))

    def user_create(self, f):
        if not self.require_admin(): return
        username=normalize_username(f.get('username','') or ''); author=(f.get('author_name','') or '').strip()[:120]; function=(f.get('function','') or '').strip()[:120]; role=f.get('role','user'); pw=f.get('password','') or ''
        if role not in {'admin','user'}: role='user'
        if not valid_username(username): return self.user_new_page('Nieprawidłowy login. Dozwolone są litery, cyfry, spacje oraz . _ @ -.')
        if not author: return self.user_new_page('Podaj autora wpisów.')
        if len(pw)<8: return self.user_new_page('Hasło musi mieć co najmniej 8 znaków.')
        ph,salt=password_hash(pw)
        try:
            with db() as con: con.execute("INSERT INTO users(username,author_name,password_hash,password_salt,role,function,is_active) VALUES(?,?,?,?,?,?,1)",(username,author,ph,salt,role,function))
        except sqlite3.IntegrityError: return self.user_new_page('Taki login już istnieje.')
        return self.redirect('/admin/users')

    def user_edit_page(self, uid, message=''):
        if not self.require_admin(): return
        with db() as con: u=con.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone()
        if not u: return self.send_error(404)
        me=current_request_user()
        notice=f"<div class='notice'>{esc(message)}</div>" if message else ''
        role_opts=f"<option value='user' {'selected' if u['role']=='user' else ''}>Użytkownik</option><option value='admin' {'selected' if u['role']=='admin' else ''}>Administrator</option>"
        checked='checked' if u['is_active'] else ''
        if uid==me['id']:
            delete_html="<div class='notice'>Nie można usunąć konta, na którym jesteś aktualnie zalogowany.</div>"
        else:
            delete_html=f"""<form method='post' action='/admin/user/{uid}/delete' onsubmit="return confirm('Usunąć konto {esc(u['username'])}? Dane wprowadzone przez to konto NIE zostaną usunięte, a autorzy historycznych wpisów zostaną zachowani.');"><button class='btn danger'>Usuń konto</button></form><p class='small muted'>Usunięcie konta usuwa wyłącznie możliwość logowania i jego sesje. Sprawy, zadania, dokumenty, zdarzenia, relacje i zapisani autorzy pozostają bez zmian.</p>"""
        body=f"""<div class='topbar'><div><h1>Edytuj konto</h1><div class='sub'>@{esc(u['username'])}</div></div><a class='btn' href='/admin/users'>Wróć</a></div>{notice}<div class='grid'><div class='card span7'><h2>Dane konta</h2><form method='post' action='/admin/user/{uid}/update' class='form-grid'><div><label>Login</label><input name='username' value='{esc(u['username'])}' required><div class='small muted'>Login może zawierać spacje.</div></div><div><label>Autor wpisów</label><input name='author_name' value='{esc(u['author_name'])}' required></div><div><label>Funkcja</label><input name='function' value='{esc(u['function'])}' placeholder='np. Adwokat, Aplikant, Asystent, Prawnik'></div><div><label>Uprawnienia</label><select name='role'>{role_opts}</select></div><div><label>Status</label><label style='font-size:14px;font-weight:500'><input style='width:auto' type='checkbox' name='is_active' value='1' {checked}> Konto aktywne</label></div><div class='full'><button class='btn primary'>Zapisz konto</button></div></form></div><div class='card span5'><h2>Reset hasła</h2><form method='post' action='/admin/user/{uid}/password'><label>Nowe hasło</label><input type='password' name='password' minlength='8' required><label>Powtórz hasło</label><input type='password' name='password2' minlength='8' required><button class='btn' style='margin-top:12px'>Ustaw nowe hasło</button></form><p class='small muted'>Po resecie istniejące sesje tego konta zostaną wylogowane.</p><hr style='border:0;border-top:1px solid #e5ece8;margin:22px 0'><h2>Usuń konto</h2>{delete_html}</div></div>"""
        self.send_html(layout('Edytuj konto',body,'users'))

    def user_update(self, uid, f):
        if not self.require_admin(): return
        me=current_request_user(); username=normalize_username(f.get('username','') or ''); author=(f.get('author_name','') or '').strip()[:120]; function=(f.get('function','') or '').strip()[:120]; role=f.get('role','user'); active=1 if f.get('is_active') else 0
        if not valid_username(username) or not author: return self.user_edit_page(uid,'Nieprawidłowe dane konta. Login może zawierać także spacje.')
        if role not in {'admin','user'}: role='user'
        if uid==me['id'] and (role!='admin' or not active): return self.user_edit_page(uid,'Nie możesz odebrać sobie uprawnień administratora ani wyłączyć własnego aktywnego konta.')
        try:
            with db() as con:
                con.execute("UPDATE users SET username=?,author_name=?,function=?,role=?,is_active=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(username,author,function,role,active,uid))
                if not active:
                    con.execute("DELETE FROM user_sessions WHERE user_id=?",(uid,))
        except sqlite3.IntegrityError: return self.user_edit_page(uid,'Taki login już istnieje.')
        return self.redirect(f'/admin/user/{uid}/edit')

    def user_password_reset(self, uid, f):
        if not self.require_admin(): return
        pw=f.get('password','') or ''; pw2=f.get('password2','') or ''
        if len(pw)<8: return self.user_edit_page(uid,'Hasło musi mieć co najmniej 8 znaków.')
        if pw!=pw2: return self.user_edit_page(uid,'Hasła nie są identyczne.')
        ph,salt=password_hash(pw)
        with db() as con:
            con.execute("UPDATE users SET password_hash=?,password_salt=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(ph,salt,uid))
            con.execute("DELETE FROM user_sessions WHERE user_id=?",(uid,))
        return self.redirect('/admin/users')

    def user_delete(self, uid, f):
        if not self.require_admin(): return
        me=current_request_user()
        if uid==me['id']:
            return self.user_edit_page(uid,'Nie możesz usunąć konta, na którym jesteś aktualnie zalogowany.')
        with db() as con:
            u=con.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone()
            if not u:
                return self.send_error(404)
            if u['role']=='admin' and u['is_active']:
                active_admins=con.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND is_active=1").fetchone()[0]
                if active_admins<=1:
                    return self.user_edit_page(uid,'Nie można usunąć ostatniego aktywnego administratora.')
            # Dane merytoryczne nie mają klucza obcego do konta. Autorzy są zapisani
            # tekstowo przy rekordach, więc usunięcie konta nie usuwa ani nie zmienia historii.
            # Deletion must not silently transfer encrypted files whose passwords
            # the administrator may not know. Require explicit vault handover first.
            held=con.execute('SELECT COUNT(*) FROM dev3_vault_files WHERE owner_id=?',(uid,)).fetchone()[0]
            if held:
                return self.user_edit_page(uid,'Konto ma %s plików sejfu. Przed usunięciem przekaż pliki i hasła właścicielowi lub dezaktywuj konto; automatyczne przejęcie nie odszyfrowuje dokumentów.'%held)
            con.execute("DELETE FROM users WHERE id=?",(uid,))
        return self.users_page(f"Konto „{u['username']}” zostało usunięte. Wszystkie dane i historyczne informacje o autorach zostały zachowane.")
























    @staticmethod
    def _case_tab_url(cid: int, tab: str) -> str:
        return f"/case/{cid}?tab={quote(tab)}"







    @staticmethod
    def _claim_values(f):
        return {
            'claim_type':(f.get('claim_type') or 'Roszczenie główne').strip(),
            'title':(f.get('title') or '').strip(),
            'principal_cents':money_to_cents(f.get('principal')),
            'interest_cents':money_to_cents(f.get('interest')),
            'costs_cents':money_to_cents(f.get('costs')),
            'paid_cents':money_to_cents(f.get('paid')),
            'awarded_cents':money_to_cents(f.get('awarded')),
            'settlement_cents':money_to_cents(f.get('settlement')),
            'currency':(f.get('currency') or 'PLN').strip().upper()[:8],
            'status':(f.get('status') or 'dochodzone').strip(),
            'notes':(f.get('notes') or '').strip(),
        }









































































































    def ensure_case_editable(self,cid):
        with db() as con:
            ro=case_read_only(con,cid)
        if ro:
            self.send_html(layout('Sprawa tylko do odczytu',f"<div class='card'><h1>Sprawa zakończona — tylko do odczytu</h1><p>Ta sprawa jest zablokowana przed przypadkową edycją. Administrator może ją odblokować z karty sprawy.</p><a class='btn' href='/case/{cid}'>Wróć</a></div>",'cases'),403)
            return False
        return True

    def immutable_audit_page(self,qs):
        if not self.require_admin(): return
        q=(qs.get('q') or [''])[0].strip(); case_id=(qs.get('case_id') or [''])[0].strip(); params=[]
        sql="""SELECT a.*,c.title case_title,c.signature,c.internal_signature FROM immutable_audit a LEFT JOIN cases c ON c.id=a.case_id WHERE 1=1"""
        if q:
            like=f"%{q}%"; sql += " AND (a.action LIKE ? OR a.description LIKE ? OR a.author LIKE ? OR a.username LIKE ? OR a.remote_addr LIKE ? OR c.title LIKE ? OR c.signature LIKE ? OR c.internal_signature LIKE ?)"; params += [like]*8
        if case_id.isdigit(): sql += " AND a.case_id=?"; params.append(int(case_id))
        sql += " ORDER BY a.id DESC LIMIT 1000"
        with db() as con: rows=con.execute(sql,params).fetchall()
        trs=[]
        for r in rows:
            case='—'
            if r['case_id']:
                label=primary_signature_text(r['case_id'],r['signature'],r['internal_signature']) if r['case_title'] else f"Sprawa #{r['case_id']}"
                case=f"<a class='case-link' href='/case/{r['case_id']}'>{esc(label)}</a>"
            trs.append(f"<tr><td class='nowrap'>{esc(r['created_at'])}</td><td>{esc(r['author'])}<div class='small muted'>@{esc(r['username'])} · {esc(r['remote_addr'])}</div></td><td>{case}</td><td><b>{esc(r['action'])}</b><div class='audit-tech'>{esc(r['entity_type'])} #{esc(r['entity_id'])}</div></td><td>{esc(r['description'])}</td></tr>")
        body=f"""<div class='topbar'><div><h1>Dziennik audytowy</h1><div class='sub'>Nieusuwalny techniczny log. Każda operacja dopisuje nowy rekord; aplikacja nie udostępnia edycji ani kasowania tego dziennika.</div></div></div><div class='card'><form class='searchbar'><input name='q' value='{esc(q)}' placeholder='czynność, użytkownik, sygnatura, adres IP…'><button class='btn primary'>Filtruj</button></form></div><br><div class='card'><table><tr><th>Data</th><th>Użytkownik</th><th>Sprawa</th><th>Operacja</th><th>Szczegóły</th></tr>{''.join(trs) or '<tr><td colspan=5>Brak wpisów.</td></tr>'}</table></div>"""
        self.send_html(layout('Dziennik audytowy',body,'audit'))








































    def security_page(self,message=''):
        if not self.require_admin(): return
        with db() as con:
            configured=bool(backup_secret(con)); dpapi=bool(settings_get(con,'backup_key_dpapi','')); verifier=bool(settings_get(con,'backup_key_verifier',''))
            try:backup_secret_for_write(con,upgrade=False)
            except Exception as exc:configured=False;report_failure('backup.security_status',exc)
        try: import cryptography; crypto='Dostępna'
        except Exception: crypto='BRAK — zainstaluj: pip install cryptography'
        tcmd=find_tesseract(); ocr_lang=ocr_language_for(tcmd) if tcmd else '';
        try:
            import fitz; pymu='Dostępny'
        except Exception:
            pymu='BRAK — pip install pymupdf'
        ocr_state=(f'Dostępny · {tcmd} · język {ocr_lang}' if tcmd else 'BRAK Tesseract — uruchom instalator OCR')
        with db() as con:
            ocr_queue=con.execute("SELECT COUNT(*) FROM rk_ocr_jobs WHERE state IN ('queued','processing')").fetchone()[0]
        msg=f"<div class='notice'>{esc(message)}</div>" if message else ''
        status='Skonfigurowany' if configured else 'Brak dostępnego klucza – automatyczne kopie wstrzymane'
        body=f"""<div class='topbar'><div><h1>Bezpieczeństwo</h1><div class='sub'>Klucz szyfrowania backupów i stan ochrony danych.</div></div></div>{msg}<div class='grid'><div class='card span6 security-card'><h2>Szyfrowanie backupów</h2><p><b>Status klucza:</b> {status}<br><b>Biblioteka cryptography:</b> {esc(crypto)}</p><p class='small muted'>Windows: klucz jest chroniony przez DPAPI bieżącego konta Windows. Serwer Linux/macOS: ustaw zmienną środowiskową RK_BACKUP_KEY. Klucz nie jest zapisywany jawnym tekstem w bazie. Automatyczne kopie wymagają klucza; program nie tworzy ich w postaci jawnej. Zachowaj hasła do starszych kopii w bezpiecznym miejscu.</p><form method='post' action='/security/key'><label>Nowy klucz administracyjny / hasło</label><input type='password' name='secret' minlength='12' required autocomplete='new-password'><label>Powtórz</label><input type='password' name='secret2' minlength='12' required><button class='btn primary'>Ustaw klucz</button></form></div><div class='card span6'><h2>Zaszyfrowany backup teraz</h2><p>Tworzy zaszyfrowaną kopię bazy SQLite do pobrania. Odszyfrowanie wymaga klucza.</p><form method='post' action='/backup/encrypted'><button class='btn primary'>Pobierz zaszyfrowany backup</button></form><hr><h2>OCR i indeks dokumentów</h2><p><b>Tesseract:</b> {esc(ocr_state)}<br><b>Renderowanie PDF (PyMuPDF):</b> {esc(pymu)}<br><b>Kolejka OCR:</b> {ocr_queue}</p><p class='small muted'>RK KANCELARIA może zainstalować silnik Tesseract oraz modele polski + angielski. Instalator korzysta z Windows Package Manager i zapisuje modele językowe w katalogu danych programu.</p><form method='post' action='/security/ocr/install' style='margin-bottom:8px'><button class='btn primary'>Zainstaluj / napraw silnik OCR</button></form><form method='post' action='/admin/reindex-documents'><input type='hidden' name='force_all' value='1'><button class='btn'>Przebuduj indeks + OCR</button></form></div></div>"""
        self.send_html(layout('Bezpieczeństwo',body,'security'))

    def security_key_update(self,f):
        if not self.require_admin(): return
        s1=f.get('secret','') or ''; s2=f.get('secret2','') or ''
        if len(s1.strip())<12 or s1!=s2: return self.security_page('Klucz musi mieć co najmniej 12 znaków po usunięciu skrajnych spacji, a oba pola muszą być identyczne.')
        captured=False; previous_sidecar=None
        try:
            if os.name=='nt' and not os.getenv('RK_BACKUP_KEY','').strip():
                previous_sidecar=_dpapi_file_bytes(BACKUP_KEY_FILE,missing=True) or None
                captured=True
            with db() as con:
                ok=save_backup_secret(con,s1)
                if ok: immutable_audit(con,None,'security',None,'Zmieniono klucz szyfrowania backupów','DPAPI/zmienna środowiskowa',self.current_author(f))
        except Exception as exc:
            report_failure('backup.key_update',exc)
            # A commit failure can leave a new DPAPI file but the old DB value.
            # Restore DB-authoritative state where possible; never claim success.
            try:
                if captured:
                    with db() as con:
                        if settings_get(con,'backup_key_dpapi',''): backup_secret(con)
                        elif previous_sidecar is not None: _write_dpapi_file(BACKUP_KEY_FILE,previous_sidecar)
                        else:
                            _archive_dpapi_key(_dpapi_file_bytes(BACKUP_KEY_FILE,missing=True))
                            BACKUP_KEY_FILE.unlink(missing_ok=True)
            except Exception as repair_error:
                report_failure('backup.key_reconcile',repair_error)
            return self.security_page('Nie potwierdzono zapisu klucza. Zachowaj poprzednie i nowe hasło; sprawdź kopię odzyskiwania.')
        if ok and os.getenv('RK_BACKUP_KEY','').strip():
            return self.security_page('Potwierdzono klucz środowiskowy. Hasło pozostaje w konfiguracji serwera.')
        return self.security_page('Klucz zapisano bezpiecznie.' if ok else 'Nie zapisano klucza. Sprawdź DPAPI lub zgodność z RK_BACKUP_KEY.')









def _run_main():
    prepare_runtime()
    if pending_sync_journal(DATA_DIR):
        raise RuntimeError('Przerwana synchronizacja. Najpierw odzyskaj dane z kopii; nie uruchamiaj programu.')
    apply_pending_restore_if_any()
    recover_database_if_needed()
    init_db()
    purge_old_trash()
    ensure_daily_backup()
    full_status,full_info=ensure_full_daily_backup()
    print(f"Pełny backup: {full_status} — {full_info}")
    # STABLE: ciężkie indeksowanie/OCR nie uruchamia się automatycznie przy starcie.
    # Nowe dokumenty nadal są indeksowane podczas dodawania, a administrator może
    # ręcznie przebudować indeks z poziomu Bezpieczeństwo / Wyszukiwarka.
    try:
        VERSION_MARKER.write_text(VERSION, encoding="utf-8")
    except OSError:
        pass
    port=PORT
    while True:
        try:
            server=AppServer((HOST,port),Handler); break
        except OSError:
            if os.getenv("SPRAWNIK_PORT"):
                raise
            port += 1
    browser_host = "127.0.0.1" if HOST in {"0.0.0.0", "::", ""} else HOST
    url=f"http://{browser_host}:{port}/"
    mode = "serwer/LAN" if not LOCAL_MODE else "lokalnie"
    print(f"\n{APP_NAME} {VERSION} działa ({mode}) pod adresem: {url}")
    if HOST in {"0.0.0.0", "::"}:
        print(f"Nasłuch: {HOST}:{port} — inni użytkownicy w LAN łączą się przez adres IP tego komputera/serwera.")
    print(f"Baza: {DB_PATH}")
    print(f"Dokumenty: {FILES_DIR}")
    if MIGRATION_MESSAGE:
        print(MIGRATION_MESSAGE)
    if PRE_UPGRADE_BACKUP_MESSAGE:
        print(PRE_UPGRADE_BACKUP_MESSAGE)
    print("Logowanie: konta użytkowników w bazie RK KANCELARIA")
    print("Przy pierwszym uruchomieniu aplikacja poprosi o utworzenie konta administratora.")
    print("Auto-zamykanie po zamknięciu kart: " + (f"włączone (WebSocket karty + ~{AUTO_SHUTDOWN_GRACE:g}s bufora; autosave zachowany)" if AUTO_SHUTDOWN else "wyłączone"))
    print("Aby zakończyć ręcznie: Ctrl+C\n")
    if OPEN_BROWSER:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    if AUTO_SHUTDOWN:
        threading.Thread(target=auto_shutdown_monitor, args=(server,), daemon=True).start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        server.server_close()
        if not stop_worker(15):raise RuntimeError('Nie zatrzymano kolejki OCR; nie wykonano kopii przy zamknięciu.')
        result=create_shutdown_backup();full=ensure_full_daily_backup(refresh=True)
        if not backup_ok(result) or full[0]!='OK':
            report_failure('main.shutdown_backup',RuntimeError())
            print('UWAGA: nie potwierdzono kopii przy zamknięciu. Sprawdź klucz i dziennik.')
        print("\nZamknięto RK KANCELARIA.")

def main():
    import rk_sync
    rk_sync.acquire_app_lock(DATA_DIR, APP_MODE)
    try:
        return _run_main()
    finally:
        if stop_worker(15) and not _HTTP_DRAIN_FAILED:
            rk_sync.release_app_lock(DATA_DIR)
        else:report_failure("main.retain_lease",RuntimeError())

if __name__ == '__main__': main()
