# -*- coding: utf-8 -*-
"""テスター用のアカウント（〜@feyn.test）と、実在しないアドレスの判定のテスト"""
from datetime import date, datetime, timedelta, timezone

import pytest

import core
import emails
import schools
from conftest import _signup_payload


# ---------- 実在しないアドレス ----------

@pytest.mark.parametrize('email', [
    'kenta_123@feyn.test', 'a@school.invalid', 'b@foo.example', 'c@localhost', 'd@dev.localhost',
    'e@example.com', 'f@mail.example.org', 'no-at-sign', 'g@nodot', '', None, 'h@FEYN.TEST',
])
def test_undeliverable_addresses(email):
    assert emails.is_undeliverable(email) is True


@pytest.mark.parametrize('email', ['someone@gmail.com', 'kid@school.ed.jp', 'x@feyn-school.jp', 'y@testing.com'])
def test_real_looking_addresses(email):
    assert emails.is_undeliverable(email) is False


def test_tester_addresses():
    assert emails.is_tester('kenta_123@feyn.test') and emails.is_tester('Kenta@Feyn.Test')
    assert not emails.is_tester('kenta@feyn.testing') and not emails.is_tester('kenta@other.test')


def test_testers_can_sign_up_with_the_tester_address(client):
    resp = client.post('/api/signup', json=_signup_payload(email='insta_user.01@feyn.test'))
    assert resp.status_code == 200


def test_signup_screen_shows_the_tester_hint():
    login = open('login.html', encoding='utf-8').read()
    assert 'テスターの方は、案内された形式（例: name@feyn.test）で登録してください' in login


# ---------- 運営の画面のテスター ----------

def _signup(app, email, **kw):
    c = app.app.test_client()
    assert c.post('/api/signup', json=_signup_payload(email=email, name=email.split('@')[0][:20], **kw)).status_code == 200
    return c


def _uid(c):
    return c.get('/api/me').get_json()['id']


def _event(user_id, kind, at):
    with core.get_db() as conn:
        conn.execute('INSERT INTO events (event_type, user_id, created_at) VALUES (?, ?, ?)',
                     (kind, user_id, at.strftime('%Y-%m-%d %H:%M:%S')))
        conn.commit()


def _operator(app):
    c = app.app.test_client()
    c.post('/api/signup', json=_signup_payload(email='op@example.com', join_code=''))
    schools.set_operator('op@example.com', True)
    return c


@pytest.fixture
def world(app, monkeypatch):
    monkeypatch.setattr(core, 'today_jst', lambda: date(2026, 12, 10))
    monkeypatch.setattr(core, 'ALLOW_MINORS', True)
    a = _signup(app, 'aoi@feyn.test')                                         # 2日に分けて使った
    b = _signup(app, 'ren@feyn.test', birth_year=2010, birth_month=4, guardian_consent=True)   # 18歳未満・1日だけ
    c = _signup(app, 'mio@feyn.test')                                         # まだ使っていない
    _signup(app, 'someone@gmail.com')                                         # テスターではない
    with core.get_db() as conn:
        conn.execute('DELETE FROM events')    # 登録のイベントは使わない
        conn.commit()
    day1 = datetime(2026, 12, 8, 1, 0, tzinfo=timezone.utc)      # 日本時間 12/8 10:00
    day2 = datetime(2026, 12, 9, 14, 30, tzinfo=timezone.utc)    # 日本時間 12/9 23:30
    _event(_uid(a), 'conversation_started', day1)
    _event(_uid(a), 'conversation_completed', day1 + timedelta(minutes=5))
    _event(_uid(a), 'conversation_started', day2)
    late = datetime(2026, 12, 9, 15, 30, tzinfo=timezone.utc)    # 日本時間 12/10 0:30（UTCでは同じ日）
    _event(_uid(b), 'conversation_started', late)
    _event(_uid(b), 'conversation_started', late + timedelta(minutes=30))
    return {'a': _uid(a), 'b': _uid(b), 'c': _uid(c)}


def test_tester_stats(world):
    data = core.compute_testers(today=date(2026, 12, 10))
    by = {t['email']: t for t in data['testers']}
    assert set(by) == {'aoi@feyn.test', 'ren@feyn.test', 'mio@feyn.test'}
    aoi, ren, mio = by['aoi@feyn.test'], by['ren@feyn.test'], by['mio@feyn.test']
    assert (aoi['started'], aoi['completed'], aoi['returned_another_day'], aoi['minor']) == (2, 1, True, False)
    assert (ren['started'], ren['completed'], ren['returned_another_day'], ren['minor']) == (2, 0, False, True)
    assert (mio['started'], mio['last_active']) == (0, None)
    assert aoi['last_active'].startswith('2026-12-09 23:30')
    assert data['summary'] == {'registered': 3, 'minors': 1, 'completed_any': 1, 'returned_another_day': 1}
    assert all('message' not in t for t in data['testers'])     # 会話の本文は出さない


def test_operator_sees_testers_and_can_filter_the_list(app, world, student_client):
    op = _operator(app)
    data = op.get('/api/operator/testers').get_json()
    assert data['summary']['registered'] == 3
    ids = {s['id'] for s in op.get('/api/dashboard?school=testers').get_json()['students']}
    assert ids == {world['a'], world['b'], world['c']}


def test_only_operators_see_testers(app, world, student_client, teacher_client):
    assert app.app.test_client().get('/api/operator/testers').status_code == 401
    assert student_client.get('/api/operator/testers').status_code == 403
    assert teacher_client.get('/api/operator/testers').status_code == 403
    # 先生が ?school=testers を付けても何も変わらない（自分の組織の生徒の一覧のまま）
    with_param = teacher_client.get('/api/dashboard?school=testers').get_json()['students']
    assert with_param == teacher_client.get('/api/dashboard').get_json()['students']


def test_through_the_postgres_code_path(pg_path, app, world):
    data = _operator(app).get('/api/operator/testers').get_json()
    assert data['summary']['returned_another_day'] == 1
    assert pg_path.pool.stats()['in_use'] == 0


def test_dashboard_has_the_tester_section():
    html = open('dashboard.html', encoding='utf-8').read()
    for needle in ('id="testerSection"', '/api/operator/testers', 'value="testers"', '別の日に2回目'):
        assert needle in html
