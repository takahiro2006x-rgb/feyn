# -*- coding: utf-8 -*-
"""規約の質問リスト（docs/policy-questions.md）の答えを反映したことのテスト（2026-12-11）"""
import importlib.util
import os

import pytest

import core
import tutoring
from conftest import _signup_payload

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(name):
    return open(os.path.join(ROOT, name), encoding='utf-8').read()


def _checker():
    spec = importlib.util.spec_from_file_location('check_before_deploy', os.path.join(ROOT, 'scripts', 'check_before_deploy.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_privacy_policy_has_the_answers():
    text = _read('privacy.html')
    assert 'Feyn 運営事務局（代表: 藤本貴大）' in text                  # P1
    assert '遅滞なくお知らせします' in text                              # P1（住所は請求があれば）
    assert 'feynsupport@gmail.com' in text
    assert '米国（オレゴン州）' in text and '日本（東京）' in text        # P3
    assert 'アメリカ合衆国' in text and '個人情報の保護に関する制度' in text   # P2（外国の制度の情報）
    assert '二段階認証' in text                                          # P5
    assert '効力が生じる前に告知' in text                                # P6
    assert '現在は、18歳以上の方のみご利用いただけます' in text           # P7
    assert '有料プランは準備中' in text                                  # P4


def test_terms_have_the_answers():
    text = _read('terms.html')
    assert 'Feyn 運営事務局（代表: 藤本貴大' in text
    assert '有料プランは準備中' in text                                  # T1
    assert '1万円' in text and '直接かつ通常の損害' in text               # T2
    assert '東京地方裁判所' in text                                      # T3
    assert '現在は、18歳以上の方のみご利用いただけます' in text           # P7
    assert '米国にあるサーバー（Render）と米国のAI（Anthropic）' in text  # P2


def test_tokushoho_says_no_paid_sales_yet(client):
    text = client.get('/tokushoho').get_data(as_text=True)
    assert '現在、有料の販売は行っていません' in text                     # S1
    assert 'feynsupport@gmail.com' in text
    assert '【' not in text and '雛形' not in text


def test_legal_pages_pass_the_pre_deploy_check():
    checker = _checker()
    off = {'BILLING_ENABLED': 'false'}
    for name, text in checker.pages():
        if name.startswith('LP'):
            continue   # LP の【要確認】（使った人の声など）は別の話
        errors, _ = checker.check(name, text, environ=off)
        assert errors == [], (name, errors)


def test_turning_on_billing_with_pending_pages_is_an_error():
    checker = _checker()
    on = {'BILLING_ENABLED': 'true'}
    flagged = [name for name, text in checker.pages() if checker.check(name, text, environ=on)[0]]
    assert any('tokushoho' in n for n in flagged) and any('terms' in n for n in flagged)


def test_signup_needs_the_terms_checkbox(client):
    resp = client.post('/api/signup', json=_signup_payload(agree_terms=False))
    assert resp.status_code == 400 and resp.get_json().get('terms_required')
    resp = client.post('/api/signup', json={k: v for k, v in _signup_payload().items() if k != 'agree_terms'})
    assert resp.status_code == 400
    # 文字の "true" では同意とみなさない（チェックボックスからは真偽値で届く）
    assert client.post('/api/signup', json=_signup_payload(agree_terms='true')).status_code == 400


def test_signup_records_when_and_which_version_was_agreed(client):
    from blueprints import auth
    assert client.post('/api/signup', json=_signup_payload()).status_code == 200
    with core.get_db() as conn:
        row = conn.execute('SELECT terms_agreed_at, terms_version FROM users WHERE email = ?',
                           (_signup_payload()['email'],)).fetchone()
    assert row['terms_agreed_at'] and row['terms_version'] == auth.TERMS_VERSION


def test_login_page_has_the_terms_checkbox(client):
    html = client.get('/login').get_data(as_text=True)
    assert 'id="termsInput"' in html and '利用規約とプライバシーポリシーに同意します' in html
    assert '米国のサーバー（Render）' in html and '米国のAI（Anthropic）' in html
    assert 'agree_terms' in html


def test_feyn_suggests_help_lines_for_adults_too():
    instruction = tutoring.build_instruction('物理', '大学受験', 'たろう')
    # 厚生労働省「まもろうよ こころ」の電話相談窓口のページで 2026-12-11 に確かめた番号
    assert '0120-0-78310' in instruction    # 24時間子供SOSダイヤル（18歳未満）
    assert '0120-061-338' in instruction    # #いのちSOS（24時間）
    assert '0120-279-338' in instruction    # よりそいホットライン（24時間）
