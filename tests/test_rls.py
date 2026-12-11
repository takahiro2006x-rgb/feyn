# -*- coding: utf-8 -*-
"""Supabase（Postgres）の public の全テーブルで、RLS（行レベルセキュリティ）をオンにする"""
import importlib.util
import logging
import os

import core
import db

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class FakeRows:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class FakePostgres:
    """pg_tables を持つ、小さな偽の Postgres。ALTER TABLE ... ENABLE ROW LEVEL SECURITY でオンになる"""

    def __init__(self, tables):
        self.rls = dict(tables)   # テーブル名 → RLS がオンか
        self.statements = []

    def execute(self, sql, params=()):
        self.statements.append(sql)
        if sql == db.TABLES_WITHOUT_RLS_SQL:
            return FakeRows([{'tablename': name} for name, on in sorted(self.rls.items()) if not on])
        prefix, suffix = 'ALTER TABLE public."', '" ENABLE ROW LEVEL SECURITY'
        assert sql.startswith(prefix) and sql.endswith(suffix), sql
        self.rls[sql[len(prefix):-len(suffix)].replace('""', '"')] = True
        return FakeRows([])


def test_enables_rls_on_every_public_table_and_is_safe_to_repeat(monkeypatch):
    monkeypatch.setattr(db, 'USE_POSTGRES', True)
    conn = FakePostgres({'users': False, 'conversations': False, 'api_calls': True})
    assert db.enable_row_level_security(conn) == ['conversations', 'users']
    assert all(conn.rls.values())
    # 2回目は、オフのテーブルがないので何もしない（ALTER TABLE を出さない）
    conn.statements.clear()
    assert db.enable_row_level_security(conn) == []
    assert conn.statements == [db.TABLES_WITHOUT_RLS_SQL]


def test_table_names_are_quoted(monkeypatch):
    monkeypatch.setattr(db, 'USE_POSTGRES', True)
    conn = FakePostgres({'odd"name': False})
    db.enable_row_level_security(conn)
    assert 'ALTER TABLE public."odd""name" ENABLE ROW LEVEL SECURITY' in conn.statements
    assert conn.rls['odd"name'] is True


def test_does_nothing_on_sqlite():
    assert db.USE_POSTGRES is False
    conn = FakePostgres({'users': False})
    assert db.enable_row_level_security(conn) == []
    assert conn.statements == []


def test_init_db_turns_rls_on(app, monkeypatch):
    calls = []
    monkeypatch.setattr(db, 'enable_row_level_security', lambda conn: calls.append(conn) or ['users'])
    core.init_db()
    assert len(calls) == 1


def test_a_failure_does_not_stop_the_app(app, monkeypatch, caplog):
    def boom(conn):
        raise RuntimeError('must be owner of table users')
    monkeypatch.setattr(db, 'enable_row_level_security', boom)
    with caplog.at_level(logging.ERROR, logger='feyn'):
        assert core.enable_rls() is None
    assert 'RLS をオンにできませんでした' in caplog.text


# ---------- 公開前チェック ----------

def _checker():
    spec = importlib.util.spec_from_file_location('check_before_deploy', os.path.join(ROOT, 'scripts', 'check_before_deploy.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeCursor:
    def __init__(self, conn):
        self._conn = conn

    def execute(self, sql):
        self._rows = self._conn.execute(sql).fetchall()

    def fetchall(self):
        return self._rows


class FakeConnection:
    def __init__(self, tables):
        self.pg = FakePostgres(tables)
        self.closed = False

    def cursor(self):
        return FakeCursor(self.pg)

    def close(self):
        self.closed = True


def test_pre_deploy_check_finds_tables_without_rls():
    checker = _checker()
    url = {'DATABASE_URL': 'postgresql://user@host/db'}
    conn = FakeConnection({'users': True, 'safety_flags': False})
    errors, warnings, _ = checker.check_database(url, connect=lambda u: conn)
    assert len(errors) == 1 and 'public.safety_flags の RLS がオフ' in errors[0] and warnings == []
    assert conn.closed
    # 全部オンなら合格。読むだけで、何も書き換えない
    conn = FakeConnection({'users': True, 'safety_flags': True})
    assert checker.check_database(url, connect=lambda u: conn)[:2] == ([], [])
    assert conn.pg.statements == [db.TABLES_WITHOUT_RLS_SQL]


def test_pre_deploy_check_without_postgres_or_when_unreachable():
    checker = _checker()
    errors, warnings, summary = checker.check_database({})
    assert errors == [] and warnings == [] and '調べていません' in summary

    def unreachable(url):
        raise OSError('could not connect')
    errors, warnings, _ = checker.check_database({'DATABASE_URL': 'postgres://x'}, connect=unreachable)
    assert errors == [] and len(warnings) == 1 and '調べられませんでした' in warnings[0]
