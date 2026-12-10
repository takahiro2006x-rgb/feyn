# -*- coding: utf-8 -*-
"""テスター向けの安全装置: ALLOW_MINORS（18歳未満を受け付けるか）と BILLING_ENABLED（有料プランを出すか）"""
import os
import subprocess
import sys
from datetime import date

import pytest

import ai_config
import core
import minors
from conftest import _signup_payload

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TODAY = date(2026, 12, 10)


@pytest.fixture
def fixed_today(monkeypatch):
    monkeypatch.setattr(core, 'today_jst', lambda: TODAY)


# ---------- 設定 ----------

@pytest.mark.parametrize('env, expected', [
    ({}, False), ({'ALLOW_MINORS': ''}, False), ({'ALLOW_MINORS': 'false'}, False),
    ({'ALLOW_MINORS': 'true'}, True), ({'ALLOW_MINORS': ' TRUE '}, True), ({'ALLOW_MINORS': '1'}, True),
])
def test_allow_minors_defaults_to_false(env, expected):
    assert ai_config.allow_minors(env) is expected


def test_billing_defaults_to_false():
    assert ai_config.billing_enabled({}) is False
    assert ai_config.billing_enabled({'BILLING_ENABLED': 'true'}) is True


def test_minors_with_gemini_is_a_config_error():
    with pytest.raises(ai_config.ConfigError):
        ai_config.check_settings('gemini', True)
    ai_config.check_settings('gemini', False)
    ai_config.check_settings('anthropic', True)
    ai_config.check_settings('openai', True)


def test_app_does_not_start_with_gemini_and_minors(tmp_path):
    """本物の起動と同じく core を読み込み、設定の間違いで止まって理由が出ることを確かめる"""
    env = dict(os.environ, AI_PROVIDER='gemini', ALLOW_MINORS='true', DATABASE_URL='', RENDER='', PYTHONIOENCODING='utf-8')
    code = 'import core'
    result = subprocess.run([sys.executable, '-c', code], cwd=str(tmp_path), env=dict(env, PYTHONPATH=ROOT),
                            capture_output=True, text=True, encoding='utf-8', timeout=120)
    assert result.returncode != 0
    assert 'ALLOW_MINORS=true と AI_PROVIDER=gemini は一緒に使えません' in result.stderr


# ---------- 18歳未満（ALLOW_MINORS=false の間） ----------

def test_minor_cannot_sign_up_while_closed(client, fixed_today, monkeypatch):
    monkeypatch.setattr(core, 'ALLOW_MINORS', False)
    resp = client.post('/api/signup', json=_signup_payload(
        email='kid@example.com', birth_year=2010, birth_month=4, guardian_consent=True))
    assert resp.status_code == 403
    assert resp.get_json()['error'] == minors.MINORS_CLOSED_MESSAGE
    assert resp.get_json()['minors_closed'] is True
    with core.get_db() as conn:
        assert conn.execute("SELECT 1 FROM users WHERE email = 'kid@example.com'").fetchone() is None


def test_adults_can_still_sign_up_while_closed(client, fixed_today, monkeypatch):
    monkeypatch.setattr(core, 'ALLOW_MINORS', False)
    assert client.post('/api/signup', json=_signup_payload(email='a@example.com', birth_year=2008, birth_month=11)).status_code == 200


def _existing_minor(app, monkeypatch):
    """18歳未満を受け付けていた間に登録した生徒（あとから受け付けを止めた）"""
    c = app.app.test_client()
    monkeypatch.setattr(core, 'ALLOW_MINORS', True)
    assert c.post('/api/signup', json=_signup_payload(
        email='kid@example.com', birth_year=2010, birth_month=4, guardian_consent=True)).status_code == 200
    monkeypatch.setattr(core, 'ALLOW_MINORS', False)
    return c


def test_existing_minor_can_log_in_and_read_records_but_not_start(app, fixed_today, monkeypatch):
    c = _existing_minor(app, monkeypatch)
    me = c.get('/api/me').get_json()
    assert me['minors_closed'] is True
    assert c.get('/api/history').status_code == 200
    assert c.get('/api/gaps').status_code == 200
    resp = c.post('/api/start', json={'subject': '物理', 'difficulty': '大学受験'})
    assert resp.status_code == 403 and resp.get_json()['error'] == minors.MINORS_CLOSED_MESSAGE
    c.post('/api/logout')
    assert c.post('/api/login', json={'email': 'kid@example.com', 'password': 'testpass123'}).status_code == 200

    monkeypatch.setattr(core, 'ALLOW_MINORS', True)       # 受け付けを始めたら使える
    assert c.post('/api/start', json={'subject': '物理', 'difficulty': '大学受験'}).status_code == 200


def test_public_config_and_screens(client, monkeypatch):
    monkeypatch.setattr(core, 'ALLOW_MINORS', False)
    monkeypatch.setattr(core, 'BILLING_ENABLED', False)
    assert client.get('/api/public-config').get_json() == {'allow_minors': False, 'billing_enabled': False}
    login = open(os.path.join(ROOT, 'login.html'), encoding='utf-8').read()
    assert 'id="minorsClosedNote"' in login and minors.MINORS_CLOSED_MESSAGE in login
    js = open(os.path.join(ROOT, 'script.js'), encoding='utf-8').read()
    assert 'data.minors_closed' in js


# ---------- 有料プラン（BILLING_ENABLED） ----------

def test_landing_hides_pricing_when_billing_is_off(client, monkeypatch):
    monkeypatch.setattr(core, 'BILLING_ENABLED', False)
    page = client.get('/landing').get_data(as_text=True)
    assert 'id="price"' not in page and '¥980' not in page and '受験生プラン' not in page
    assert 'href="#price"' not in page                       # ナビの「料金」も消える
    assert '保護者の方へ' in page                             # 保護者向けの欄は残す
    assert 'BILLING:' not in page
    assert page.count('<section') == page.count('</section>')


def test_landing_shows_pricing_when_billing_is_on(client, monkeypatch):
    monkeypatch.setattr(core, 'BILLING_ENABLED', True)
    page = client.get('/landing').get_data(as_text=True)
    assert 'id="price"' in page and '¥980' in page and 'href="#price"' in page
    assert 'BILLING:' not in page
    assert page.count('<section') == page.count('</section>')


def test_checkout_is_closed_but_life_limit_stays_when_billing_is_off(student_client, monkeypatch):
    monkeypatch.setattr(core, 'BILLING_ENABLED', False)
    assert student_client.post('/api/billing/create-checkout-session').status_code == 403
    assert student_client.get('/api/me').get_json()['billing_enabled'] is False
    for subject in ['物理', '数学', '英語']:
        assert student_client.post('/api/start', json={'subject': subject, 'difficulty': '大学受験'}).status_code == 200
    blocked = student_client.post('/api/start', json={'subject': '化学', 'difficulty': '大学受験'})
    data = blocked.get_json()
    assert blocked.status_code == 403 and 'ライフ' in data['error']   # ライフ制はそのまま
    assert data['upgrade_required'] is False and '有料プラン' not in data['error']


def test_webhook_still_works_when_billing_is_off(client, monkeypatch):
    monkeypatch.setattr(core, 'BILLING_ENABLED', False)
    resp = client.post('/api/billing/webhook', data='{}', headers={'Content-Type': 'application/json'})
    assert resp.status_code != 404                            # 裏の処理は残っている


def test_app_screens_hide_upsell_when_billing_is_off():
    mypage = open(os.path.join(ROOT, 'mypage.html'), encoding='utf-8').read()
    assert '} else if (!billingEnabled) {' in mypage and 'Boolean(data.billing_enabled)' in mypage
    js = open(os.path.join(ROOT, 'script.js'), encoding='utf-8').read()
    assert "step.text.replace('有料プランなら無制限です。', '')" in js
