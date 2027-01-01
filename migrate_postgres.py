"""Offline SQL Server -> empty Supabase schema. No writes to the source."""
import argparse
import os
import uuid
from getpass import getpass
from contextlib import closing
from pathlib import Path

import psycopg
from psycopg import sql

from media_storage import upload_jpeg
from postgres_backend import connection_options

ROOT = Path(__file__).resolve().parent
# Foreign-key order. Short-lived verification codes are intentionally invalidated.
TABLES = """Cinema Hall Seat Movie MovieGenre MovieActor MovieLanguage CastMember
Session User UserCinema DiscountCode Orders Payment PaymentMethod Ticket Attempt
Refund AuditLog Notice Favorite Review Vote Waitlist Support""".split()


def target_name(table):
    return {'User': 'users', 'Session': 'sessions'}.get(table, table.lower())


def transfer(source, target, apply):
    source.execute('SET TRANSACTION ISOLATION LEVEL SERIALIZABLE')
    target.execute('SET LOCAL search_path TO cinema, pg_catalog')
    for table in [*TABLES, 'Challenge']:
        dest = sql.Identifier(target_name(table))
        target.execute(sql.SQL('LOCK TABLE {} IN ACCESS EXCLUSIVE MODE NOWAIT').format(dest))
        if target.execute(sql.SQL('SELECT 1 FROM {} LIMIT 1').format(dest)).fetchone():
            raise ValueError('Target must be empty: ' + table)
    for table in TABLES:
        name = target_name(table)
        dest = sql.Identifier(name)
        schema = target.execute("""
            SELECT column_name, is_identity FROM information_schema.columns
            WHERE table_schema='cinema' AND table_name=%s ORDER BY ordinal_position
        """, (name,)).fetchall()
        source.execute(f'SELECT * FROM dbo.[{table}]')
        fields = [col[0].lower() for col in source.description]
        if set(fields) != {col for col, _ in schema}:
            raise ValueError(f'Schema mismatch: {table}. Check SQL Server upgrade 05_cinema.sql')
        columns = sql.SQL(',').join(map(sql.Identifier, fields))
        count = 0
        with target.cursor().copy(sql.SQL('COPY {} ({}) FROM STDIN').format(dest, columns)) as stream:
            for row in source:
                data = [int(v) if isinstance(v, bool) else v for v in row]
                if table == 'Movie':
                    for field in ('posterurl', 'bannerurl'):
                        idx = fields.index(field)
                        url = data[idx] or ''
                        if url.startswith('/static/media/'):
                            path = (ROOT / url[1:]).resolve()
                            if path.parent != (ROOT/'static/media').resolve() or path.suffix != '.jpg':
                                raise ValueError('Unexpected local media path')
                            raw = path.read_bytes()
                            if apply:
                                data[idx] = upload_jpeg(uuid.uuid4().hex+'.jpg', raw)
                stream.write_row(data)
                count += 1
        if target.execute(sql.SQL('SELECT count(*) FROM {}').format(dest)).fetchone()[0] != count:
            raise ValueError('Row count mismatch: ' + name)
        for column, identity in schema:
            if identity == 'YES':
                field = sql.Identifier(column)
                next_id = target.execute(sql.SQL('SELECT coalesce(max({}),0)+1 FROM {}')
                                         .format(field, dest)).fetchone()[0]
                # Unlike setval(), RESTART rolls back together with the imported rows.
                target.execute(sql.SQL('ALTER TABLE {} ALTER COLUMN {} RESTART WITH {}')
                               .format(dest, field, sql.Literal(next_id)))
        print(f'{name}: {count}')
    if not apply:
        target.rollback()


def create_role(target, password):
    """Create a runtime role without schema ownership or DDL rights."""
    if len(password)<16:
        raise ValueError('Use at least 16 characters for the application password')
    verifier = target.pgconn.encrypt_password(password.encode(), b'cinema_app', b'scram-sha-256')
    target.execute(sql.SQL("CREATE ROLE cinema_app LOGIN PASSWORD {}").format(sql.Literal(verifier.decode())))
    target.execute("GRANT USAGE ON SCHEMA cinema TO cinema_app")
    target.execute("GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA cinema TO cinema_app")
    target.execute("GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA cinema TO cinema_app")
    target.execute("GRANT EXECUTE ON FUNCTION cinema.cinema_now() TO cinema_app")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['init', 'check', 'copy', 'role'])
    parser.add_argument('--apply', action='store_true', help='Commit the data copy instead of rolling back')
    args = parser.parse_args()
    if args.apply and args.action != 'copy':
        parser.error('--apply is only valid with copy')
    options = connection_options(os.environ['DATABASE_URL'])
    if args.action == 'init':
        with psycopg.connect(**options, autocommit=True) as target:
            target.execute((ROOT/'supabase/schema.sql').read_text(encoding='utf-8'))
        print('Created private cinema schema.')
        return
    with psycopg.connect(**options) as target:
        if args.action == 'role':
            password = getpass('New cinema_app password: ')
            if password != getpass('Repeat password: '):
                parser.error('Passwords do not match')
            create_role(target, password)
            print('Created cinema_app. Use its Session pooler URL on Render.')
            return
        if args.action == 'check':
            print('Tehran clock, movies, future shows:', target.execute("""
                SELECT cinema.cinema_now(), (SELECT count(*) FROM cinema.movie),
                (SELECT count(*) FROM cinema.sessions WHERE cancelled=0
                 AND showdate+starttime>cinema.cinema_now())""").fetchone())
            return
        if not os.getenv('DB_NAME'):
            parser.error('Set DB_NAME explicitly to the SQL Server source database')
        import pyodbc
        from database import sqlserver_dsn
        with closing(pyodbc.connect(sqlserver_dsn(), readonly=True)) as source:
            transfer(source.cursor(), target, args.apply)
    print('Copy committed.' if args.apply else 'Dry run passed. All database changes rolled back.')


if __name__ == '__main__':
    main()
