# -*- coding: utf-8 -*-
"""未成年の確認（生まれた年と月・保護者の同意）のテスト。

- 年齢は生まれた年と月から毎回計算する。誕生月が終わるまでは、まだその歳になっていないとみなす
- 新規登録: 生徒は生まれた年と月が必要。18歳未満は保護者の同意のチェックが必要で、同意と日時を記録する
- 先生アカウントには聞かない
- 以前からいる生徒には、次のログインのときに一度だけ聞く（答えるまで会話を始められない）
"""
from datetime import date

import pytest

import core
import minors
from conftest import TEST_TEACHER_CODE, _signup_payload
from page_files import read_page

TODAY = date(2026, 12, 10)


@pytest.fixture
def fixed_today(monkeypatch):
    monkeypatch.setattr(core, 'today_jst', lambda: TODAY)
    return TODAY


@pytest.fixture
def minors_open(monkeypatch):
    """18歳未満を受け付けている設定（ALLOW_MINORS=true。Claude などに切り替えたあと）"""
    monkeypatch.setattr(core, 'ALLOW_MINORS', True)


# ---------- 年齢の計算 ----------

@pytest.mark.parametrize('birth, today, age', [
    ((2008, 12), date(2026, 12, 1), 17),    # 誕生月の間は、まだ18歳ではない（安全側）
    ((2008, 12), date(2026, 12, 31), 17),
    ((2008, 12), date(2027, 1, 1), 18),     # 誕生月が終わったら18歳
    ((2008, 6), date(2026, 6, 30), 17),
    ((2008, 6), date(2026, 7, 1), 18),
    ((2008, 1), date(2026, 1, 15), 17),
    ((2008, 1), date(2026, 2, 1), 18),
    ((2000, 1), date(2026, 12, 10), 26),
])
def test_age_counts_the_birth_month_as_not_yet(birth, today, age):
    assert minors.age_in_years(*birth, today) == age
    assert minors.is_minor(*birth, today) == (age < 18)


@pytest.mark.parametrize('year, month', [
    (None, 1), ('abc', 1), (2008, 0), (2008, 13), (2027, 1),
    (2024, 1),          # 2歳: 入力の間違いとみなす
    (1900, 1),          # 126歳
])
def test_bad_birth_inputs_are_rejected(year, month):
    with pytest.raises(ValueError):
        minors.parse_birth(year, month, TODAY)


def test_future_month_is_rejected_but_this_month_is_ok():
    with pytest.raises(ValueError):
        minors.parse_birth(2026, 12, date(2026, 11, 30))
    assert minors.parse_birth('2010', '4', TODAY) == (2010, 4)


# ---------- 新規登録 ----------

def _row(email):
    with core.get_db() as conn:
        return dict(conn.execute(
            'SELECT role, birth_year, birth_month, guardian_consent, guardian_consent_at FROM users WHERE email = ?',
            (email,)).fetchone())


def test_minor_cannot_sign_up_without_guardian_consent(client, fixed_today, minors_open):
    resp = client.post('/api/signup', json=_signup_payload(email='kid@example.com', birth_year=2010, birth_month=4))
    assert resp.status_code == 400 and resp.get_json()['guardian_required'] is True
    with core.get_db() as conn:
        assert conn.execute("SELECT 1 FROM users WHERE email = 'kid@example.com'").fetchone() is None


@pytest.mark.parametrize('consent', [False, 'false', 0, '', None])
def test_falsy_consent_values_do_not_count(client, fixed_today, minors_open, consent):
    resp = client.post('/api/signup', json=_signup_payload(
        email='kid@example.com', birth_year=2010, birth_month=4, guardian_consent=consent))
    assert resp.status_code == 400


def test_minor_with_consent_is_recorded(client, fixed_today, minors_open):
    resp = client.post('/api/signup', json=_signup_payload(
        email='kid@example.com', birth_year=2008, birth_month=12, guardian_consent=True))   # 誕生月の間なので17歳
    assert resp.status_code == 200
    row = _row('kid@example.com')
    assert (row['birth_year'], row['birth_month'], row['guardian_consent']) == (2008, 12, 1)
    assert row['guardian_consent_at'] is not None


def test_adult_needs_no_consent_and_none_is_recorded(client, fixed_today):
    resp = client.post('/api/signup', json=_signup_payload(
        email='adult@example.com', birth_year=2008, birth_month=11, guardian_consent=True))   # 18歳
    assert resp.status_code == 200
    row = _row('adult@example.com')
    assert row['guardian_consent'] == 0 and row['guardian_consent_at'] is None


def test_students_must_give_birth_year_and_month(client, fixed_today):
    payload = _signup_payload(email='x@example.com')
    del payload['birth_year']
    resp = client.post('/api/signup', json=payload)
    assert resp.status_code == 400 and resp.get_json()['birth_required'] is True


def test_teachers_are_not_asked(client, fixed_today):
    payload = _signup_payload(email='t@example.com', teacher_code=TEST_TEACHER_CODE)
    del payload['birth_year'], payload['birth_month']
    assert client.post('/api/signup', json=payload).status_code == 200
    row = _row('t@example.com')
    assert row['role'] == 'teacher' and row['birth_year'] is None
    assert client.get('/api/me').get_json()['needs_birth_info'] is False


def test_age_itself_is_not_stored(app):
    with core.get_db() as conn:
        columns = [r[1] for r in conn.execute('PRAGMA table_info(users)').fetchall()]
    assert 'birth_year' in columns and 'birth_month' in columns
    assert not any(c in columns for c in ('age', 'birth_day', 'birthday'))


# ---------- 以前からいる生徒（一度だけ聞く） ----------

def _make_existing(client, email='old@example.com'):
    client.post('/api/signup', json=_signup_payload(email=email))
    with core.get_db() as conn:
        conn.execute('UPDATE users SET birth_year = NULL, birth_month = NULL WHERE email = ?', (email,))
        conn.commit()


def _start(client):
    return client.post('/api/start', json={'subject': '物理', 'difficulty': '大学受験'})


def test_existing_student_is_asked_once_before_starting(client, fixed_today, minors_open):
    _make_existing(client)
    assert client.get('/api/me').get_json()['needs_birth_info'] is True
    resp = _start(client)
    assert resp.status_code == 403 and resp.get_json()['birth_required'] is True

    assert client.post('/api/profile/birth', json={'birth_year': 2010, 'birth_month': 4}).status_code == 400
    ok = client.post('/api/profile/birth', json={'birth_year': 2010, 'birth_month': 4, 'guardian_consent': True})
    assert ok.status_code == 200
    row = _row('old@example.com')
    assert row['guardian_consent'] == 1 and row['guardian_consent_at'] is not None

    assert client.get('/api/me').get_json()['needs_birth_info'] is False
    assert _start(client).status_code == 200
    # 一度登録したら、ここからは変えられない
    again = client.post('/api/profile/birth', json={'birth_year': 1990, 'birth_month': 1})
    assert again.status_code == 409
    assert _row('old@example.com')['birth_year'] == 2010


def test_existing_adult_answers_without_consent(client, fixed_today):
    _make_existing(client)
    assert client.post('/api/profile/birth', json={'birth_year': 1995, 'birth_month': 5}).status_code == 200
    assert _row('old@example.com')['guardian_consent'] == 0


def test_birth_endpoint_requires_login_and_students(app, teacher_client):
    assert app.app.test_client().post('/api/profile/birth', json={}).status_code == 401
    assert teacher_client.post('/api/profile/birth', json={'birth_year': 1990, 'birth_month': 1}).status_code == 400


def test_through_the_postgres_code_path(pg_path, client, fixed_today):
    _make_existing(client)
    assert client.post('/api/profile/birth', json={'birth_year': 2009, 'birth_month': 3,
                                                   'guardian_consent': 'true'}).status_code == 200
    row = _row('old@example.com')
    assert row['guardian_consent'] == 1 and row['guardian_consent_at'] is not None
    assert pg_path.pool.stats()['in_use'] == 0


# ---------- 画面 ----------

def test_screens_ask_for_birth_and_consent():
    login = open('login.html', encoding='utf-8').read()
    for needle in ('id="birthYearInput"', 'id="birthMonthInput"', 'id="consentInput"', 'guardian_consent',
                   'function isTeacherSignup', '保護者の方の同意を得ています'):
        assert needle in login
    index = open('index.html', encoding='utf-8').read()
    assert 'id="birthModal"' in index and 'id="birthConsent"' in index
    js = read_page('script.js')
    assert '/api/profile/birth' in js and 'user.needs_birth_info' in js and 'data.birth_required' in js
    # 画面とサーバーで同じ数え方（誕生月の間はまだその歳ではない）
    assert 'if (today.getMonth() + 1 <= month) age -= 1;' in js and 'if (today.getMonth() + 1 <= month) age -= 1;' in login


def test_legal_pages_explain_birth_and_guardian_consent():
    privacy = open('privacy.html', encoding='utf-8').read()
    assert '生まれた年と月' in privacy and '年齢の確認' in privacy
    assert '18歳未満の方は、保護者の同意を得たうえで登録・利用してください' in privacy
    assert 'Anthropic の Claude API（米国）に送信されます' in privacy   # 送り先のAIは、本番の設定（anthropic）に合わせて埋めた
    terms = open('terms.html', encoding='utf-8').read()
    assert '18歳未満の方は、保護者の同意を得たうえで登録・利用してください' in terms
    assert '方針を決めて記入: 例 何歳未満' not in terms
