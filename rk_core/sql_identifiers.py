"""SQLite identifier policy for schema-compatible record import and recovery.
Values are always bound; identifiers are never treated as values or SQL fragments.
Extra legacy columns remain supported if present in the target schema.
"""
from collections.abc import Mapping


def quote_identifier(name: str) -> str:
    if not isinstance(name, str) or not name or '\x00' in name:
        raise ValueError('Nieprawidłowy identyfikator SQLite.')
    return '"' + name.replace('"', '""') + '"'


def table_columns(con, table, *, allowed_tables):
    if table not in allowed_tables:
        raise ValueError('Niedozwolona tabela SQLite.')
    return {row[1] for row in con.execute('PRAGMA table_info(' + quote_identifier(table) + ')')}


def insert_record(con, table, data, *, allowed_tables, allowed_columns):
    if table not in allowed_tables:
        raise ValueError('Niedozwolona tabela SQLite.')
    if not isinstance(data, Mapping) or not data:
        raise ValueError('Brak pól rekordu SQLite.')
    names = tuple(data)
    if any(name not in allowed_columns for name in names):
        raise ValueError('Niedozwolona kolumna SQLite.')
    # Check actual target schema as well as caller policy; no silent filtering here.
    if not set(names) <= table_columns(con, table, allowed_tables=allowed_tables):
        raise ValueError('Kolumna nie istnieje w docelowej tabeli SQLite.')
    sql = ('INSERT INTO ' + quote_identifier(table) + '(' +
           ','.join(quote_identifier(name) for name in names) + ') VALUES(' +
           ','.join('?' for _ in names) + ')')
    return con.execute(sql, tuple(data[name] for name in names))
