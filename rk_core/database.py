"""Krótko żyjące transakcje SQLite. Bez globalnego stanu aplikacji."""
from __future__ import annotations
import sqlite3
from contextlib import contextmanager
from rk_core.failure_diagnostics import report_failure

@contextmanager
def db_connection(db_path, data_dir):
    """Transakcyjne, krótko żyjące połączenie SQLite."""
    data_dir.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path, timeout=15, cached_statements=256)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("PRAGMA busy_timeout = 15000")
        con.execute("PRAGMA synchronous = FULL")
        con.execute("PRAGMA temp_store = MEMORY")
        con.execute("PRAGMA cache_size = -32768")
        con.execute("PRAGMA mmap_size = 134217728")
        yield con
        con.commit()
    except BaseException as original:
        try: con.rollback()
        except Exception as rollback_error:
            report_failure('sqlite.rollback',rollback_error)
            original.add_note('SQLite rollback failed; see technical diagnostics.')
        try: con.close()
        except Exception as close_error:
            report_failure('sqlite.close_after_failure',close_error)
            original.add_note('SQLite close failed; see technical diagnostics.')
        raise
    else:
        try: con.close()
        except Exception as close_error:
            report_failure('sqlite.close_after_commit',close_error)
            # Do not falsely tell a caller that a committed transaction was rolled back.
            raise RuntimeError('Transakcja zatwierdzona, ale nie zamknięto połączenia SQLite.') from close_error


class MigrationConnection(sqlite3.Connection):
    """Run legacy schema scripts without sqlite3.executescript's implicit COMMIT.

    sqlite3.complete_statement handles quoted semicolons and trigger bodies.
    Only application-owned schema scripts are accepted; no transaction-control
    statements occur in these scripts. All schema hooks share one connection.
    """
    def executescript(self, script):
        statement=''
        cursor=self.cursor()
        for char in script:
            statement+=char
            if char==';' and sqlite3.complete_statement(statement):
                cursor.execute(statement); statement=''
                if not self.in_transaction:
                    raise RuntimeError('Migracja zakończyła transakcję przedwcześnie')
        if statement.strip(): cursor.execute(statement)
        return cursor


@contextmanager
def migration_connection(db_path, data_dir, maximum):
    data_dir.mkdir(parents=True,exist_ok=True)
    con=sqlite3.connect(db_path,timeout=15,factory=MigrationConnection)
    con.row_factory=sqlite3.Row
    try:
        con.execute('PRAGMA foreign_keys=ON')
        version=con.execute('PRAGMA user_version').fetchone()[0]
        if version>maximum: raise RuntimeError(f'Nowszy schemat {version}; obsługiwany maksymalnie {maximum}.')
        from rk_core.db_identity import check_identity
        check_identity(con,maximum,allow_empty=True)
        con.execute('PRAGMA journal_mode=WAL')
        con.execute('PRAGMA synchronous=FULL')
        con.execute('BEGIN IMMEDIATE')
        # Recheck under the write lock; the repair shares this transaction.
        check_identity(con,maximum,allow_empty=True)
        from rk_core.legacy_document_versions import migrate_legacy_document_versions
        migrate_legacy_document_versions(con,data_dir / 'dokumenty')
        yield con
        if not con.in_transaction: raise RuntimeError('Utracono transakcję migracji')
        # Fail before committing a migration that produced an incomplete schema.
        check_identity(con,maximum)
        con.commit()
    except BaseException:
        con.rollback(); raise
    finally: con.close()
