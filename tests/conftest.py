# -*- coding: utf-8 -*-
"""APIレベルのテスト共通フィクスチャ。

- 本物の feyn.db には絶対に触れないよう、テストごとに一時ファイルへ db.DB_PATH を差し替えたうえで
  core.init_db() を再実行し、chat_sessions もクリアする。
  Flaskアプリ本体やGemini/Groqクライアントはプロセス全体で1回だけ作られたものを再利用する
  （テストごとに再構築すると、クライアント初期化のオーバーヘッドで実行時間が大きく伸びるため）。
- Gemini/Groq への実際のAPI呼び出しはせず、llm.create_chat をテスト用の偽チャットに置き換える。
- gap_analyzer.analyze_session も同様にモックし、/api/complete がAPIを叩かないようにする。
"""
import importlib
from types import ModuleType, SimpleNamespace

import pytest

import app as app_module
import core
import db as db_module
import gap_analyzer as gap_analyzer_module
import llm as llm_module
import ratelimit
import schools

# テスト用の塾。先生（teacher_client）と生徒（student_client・_signup_payload で作る生徒）は、
# 既定でここに入る（先生は同じ組織の生徒しか見られないため）。DEFAULT の挙動を確かめるテストは、
# join_code='' を渡して作るか、別の組織を作る
TEST_SCHOOL_NAME = 'テスト塾'
TEST_JOIN_CODE = 'JOINCODE2345'
TEST_TEACHER_CODE = 'TEACHCODE234'


class FakeChatSession:
    """llm.create_chat() の戻り値（.send_message()/.get_history()）を模倣する"""

    default_reply = 'テスト用の返答です。'

    def __init__(self, history=None):
        self.history = list(history) if history else []

    def send_message(self, text, image=None):
        self.history.append({'role': 'user', 'message': text})
        reply = FakeChatSession.default_reply
        self.history.append({'role': 'model', 'message': reply})
        return SimpleNamespace(text=reply)

    def get_history(self):
        return list(self.history)


# core.py は窓口で、中身は役割ごとのファイルにある。テストは今までどおり core.○○ を差し替えればよいように、
# 同じものを読み込んでいるファイルにも、差し替え（と、元に戻す操作）を届ける
_CORE_PARTS = [importlib.import_module(name) for name in (
    'settings', 'dates', 'db_schema', 'ai_clients', 'metrics', 'students_csv', 'lives', 'conversations', 'account_data')]


class _CoreModule(ModuleType):
    def __setattr__(self, name, value):
        old = self.__dict__.get(name)
        super().__setattr__(name, value)
        for part in _CORE_PARTS:
            if name in part.__dict__ and part.__dict__[name] is old:
                setattr(part, name, value)


core.__class__ = _CoreModule


@pytest.fixture
def app(monkeypatch, tmp_path):
    """テストごとに空の一時DBへ切り替え、core側のグローバル状態をリセットする。
    llm.create_chat / gap_analyzer.analyze_session のモックもこのフィクスチャの中に閉じ込め、
    これらの実装そのものをテストしている test_llm.py / test_gap_analyzer.py に影響しないようにする。"""
    monkeypatch.setattr(db_module, 'DB_PATH', str(tmp_path / 'test_feyn.db'))
    monkeypatch.setattr(llm_module, 'create_chat',
                         lambda gemini_client, groq_client, model, instruction, history=None:
                             FakeChatSession(history=history))
    monkeypatch.setattr(gap_analyzer_module, 'analyze_session', lambda *a, **k: None)

    core.init_db()
    core.ensure_default_school()
    schools.create_school(TEST_SCHOOL_NAME, join_code=TEST_JOIN_CODE, teacher_code=TEST_TEACHER_CODE)
    core.chat_sessions.clear()
    ratelimit.limiter.reset_all()  # テスト間でログイン失敗の記録が残らないようにする
    return app_module


@pytest.fixture
def pg_path(app, monkeypatch):
    """アプリを本番と同じ「Postgres用の経路」（接続プール → _PGConnection）で動かす。
    データの置き場所はSQLiteのまま（tests/fake_pg.py）。テーブル作成は app フィクスチャで済んでいる。
    acquire_timeout を短くしてあるので、返却漏れがあれば待ち続けずにエラーで気づける"""
    import psycopg2
    import psycopg2.extras  # noqa: F401  (_PGConnection が RealDictCursor を参照する)
    from fake_pg import FakePGConnection

    created = []

    def connect():
        conn = FakePGConnection(db_module.DB_PATH)
        created.append(conn)
        return conn

    pool = db_module.ConnectionPool(connect, max_size=5, acquire_timeout=2)
    monkeypatch.setattr(db_module, 'USE_POSTGRES', True)
    monkeypatch.setattr(db_module, 'psycopg2', psycopg2, raising=False)
    monkeypatch.setattr(db_module, '_pool', pool)
    yield SimpleNamespace(pool=pool, created=created)
    pool.close_all()


@pytest.fixture
def client(app):
    return app.app.test_client()


def _signup_payload(**overrides):
    payload = {
        'name':              'テスト太郎',
        'email':             'test_user@example.com',
        'password':          'testpass123',
        'security_question': '好きな食べ物は？',
        'security_answer':   'apple',
        'join_code':         TEST_JOIN_CODE,
        # 生徒は生まれた年と月が必要（18歳以上にしておく。18歳未満のテストは保護者の同意を渡す）
        'birth_year':        2000,
        'birth_month':       1,
        'agree_terms':       True,   # 利用規約・プライバシーポリシーへの同意（チェックボックス）
    }
    payload.update(overrides)
    return payload


@pytest.fixture
def student_client(app):
    """新規登録済み・ログイン済みの生徒アカウントとしてのtest_client（自分専用のクッキーを持つ）"""
    c = app.app.test_client()
    resp = c.post('/api/signup', json=_signup_payload())
    assert resp.status_code == 200
    return c


@pytest.fixture
def teacher_client(app):
    """新規登録済み・ログイン済みの先生アカウントとしてのtest_client（自分専用のクッキーを持つ）"""
    c = app.app.test_client()
    resp = c.post('/api/signup', json=_signup_payload(
        name='テスト先生', email='test_teacher@example.com', teacher_code=TEST_TEACHER_CODE,
    ))
    assert resp.status_code == 200
    return c
