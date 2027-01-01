"""Adapt the application's shared parameterized SQL subset for psycopg.

Joins, upserts and concurrency stay explicit at the call site. Only templates
pass through here; user values are always bound separately by psycopg.
"""
import re
from functools import lru_cache

import psycopg
from psycopg.conninfo import conninfo_to_dict


def connection_options(url):
    cfg = conninfo_to_dict(url)
    if cfg.get('host') not in ('localhost', '127.0.0.1', '::1'):
        if cfg.get('sslmode') not in ('verify-ca', 'verify-full'):
            cfg['sslmode'] = 'require'
    return dict(cfg, connect_timeout=10, prepare_threshold=None)


def rows(cursor):
    """Preserve tuple unpacking and CamelCase field access after PG folds names."""
    if not cursor.description:
        return tuple
    columns = {field.name.lower(): i for i, field in enumerate(cursor.description)}

    class Row(tuple):
        def __getattr__(self, name):
            try:
                return self[columns[name.lower()]]
            except KeyError:
                raise AttributeError(name) from None
    return Row


@lru_cache(maxsize=256)
def statement(sql):
    sql = sql.strip()
    # Shared SELECTs have exactly one hinted base table. OF avoids locking the
    # nullable side of joins. Hall changes serialize on the parent hall row.
    hint = re.search(r'FROM (\w+|\[\w+\])(?: (\w+))? WITH\((UPDLOCK(?:,HOLDLOCK)?|HOLDLOCK)\)', sql)
    if hint:
        strength = 'SHARE' if hint[3] == 'HOLDLOCK' else 'UPDATE'
        sql = sql.replace(' WITH(' + hint[3] + ')', '')
        sql += f' FOR {strength} OF {hint[2] or hint[1]}'
    # TOP and OUTPUT occur only on simple outer statements.
    top = re.match(r'SELECT TOP (?:\((\d+)\)|(\d+)) ', sql)
    if top:
        sql = 'SELECT ' + sql[top.end():] + ' LIMIT ' + (top[1] or top[2])
    output = re.search(r'OUTPUT INSERTED\.(\w+)', sql)
    if output:
        sql = sql[:output.start()] + sql[output.end():] + ' RETURNING ' + output[1]
    sql = re.sub(r'^INSERT (?!INTO\b)', 'INSERT INTO ', sql)
    sql = re.sub(r'^DELETE (?!FROM\b)', 'DELETE FROM ', sql)
    sql = re.sub(r'\bDATEADD\((hour|minute|day),\s*(-?\d+|\?),\s*(?:GETDATE|SYSDATETIME)\(\)\)',
                 r"(cinema_now() + (\2) * interval '1 \1')", sql, flags=re.I)
    sql = re.sub(r'DATEDIFF\(second,SYSDATETIME\(\),([\w.]+)\)',
                 r'floor(extract(epoch from (\1 - cinema_now())))::int', sql)
    sql = sql.replace('GETDATE()', 'cinema_now()').replace('SYSDATETIME()', 'cinema_now()')
    sql = sql.replace('[Session]', 'sessions').replace('[User]', 'users')
    sql = sql.replace('[Password]', 'password').replace('[Language]', 'language')
    sql = re.sub(r"\bN'", "'", sql)
    sql = sql.replace(' LIKE ?', ' ILIKE ?')
    return sql.replace('%', '%%').replace('?', '%s')


class Cursor(psycopg.Cursor):
    def execute(self, sql, params=(), *extra, **kwargs):
        if extra or not isinstance(params, (tuple, list)):
            params = (params, *extra)
        return super().execute(statement(sql), params, **kwargs)


def connect(url):
    conn = psycopg.connect(**connection_options(url), row_factory=rows)
    try:
        conn.execute("SET search_path TO cinema, pg_catalog")
        conn.commit()
        conn.cursor_factory = Cursor
        return conn
    except Exception:
        conn.close()
        raise
