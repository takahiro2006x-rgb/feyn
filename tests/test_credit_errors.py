# -*- coding: utf-8 -*-
"""Anthropic のクレジット切れ（残高不足）を、ほかのエラーと分けて記録し、運営に知らせる"""
import logging
from types import SimpleNamespace

import pytest

import core
import gap_analyzer
import llm
from conftest import FakeChatSession, _signup_payload

CREDIT_MESSAGE = ("Error code: 400 - {'type': 'error', 'error': {'type': 'invalid_request_error', "
                  "'message': 'Your credit balance is too low to access the Anthropic API. "
                  "Please go to Plans & Billing to upgrade or purchase credits.'}}")


class CreditError(Exception):
    status_code = 400


def test_credit_error_is_its_own_kind():
    assert llm.classify_error(CreditError(CREDIT_MESSAGE)) == llm.ERROR_CREDIT
    # ほかの 400（入力の誤り）や、上限・混雑は今までどおり
    assert llm.classify_error(CreditError('Error code: 400 - messages: field required')) == llm.ERROR_OTHER
    assert llm.classify_error(SimpleNamespace(code=429, __str__=lambda self: '429')) == llm.ERROR_QUOTA
    # 同じ提供元のどのモデルでも失敗するので、予備のモデルには切り替えない
    assert llm.ERROR_CREDIT not in llm.RETRYABLE_ON_NEXT_MODEL


def _failing_chat(monkeypatch, message):
    class Failing(FakeChatSession):
        def send_message(self, text, image=None):
            raise CreditError(message)
    monkeypatch.setattr(llm, 'create_chat', lambda *a, **k: Failing())


def test_start_with_no_credit_is_logged_and_shown_as_busy(student_client, monkeypatch, caplog):
    _failing_chat(monkeypatch, CREDIT_MESSAGE)
    with caplog.at_level(logging.ERROR, logger='feyn.ai'):
        resp = student_client.post('/api/start', json={'subject': '物理', 'difficulty': '大学受験'})
    # 生徒への表示は今のまま
    assert resp.status_code == 503 and '混み合っています' in resp.get_json()['error']
    assert 'のクレジット切れ（残高不足）' in caplog.text
    with core.get_db() as conn:
        kinds = [r['error_kind'] for r in conn.execute('SELECT error_kind FROM api_calls').fetchall()]
    assert kinds and set(kinds) == {llm.ERROR_CREDIT}


def test_other_errors_are_not_called_credit(student_client, monkeypatch, caplog):
    _failing_chat(monkeypatch, 'Error code: 500 - internal error')
    with caplog.at_level(logging.ERROR, logger='feyn.ai'):
        student_client.post('/api/start', json={'subject': '物理', 'difficulty': '大学受験'})
    assert 'クレジット切れ' not in caplog.text
    assert core.recent_credit_errors()['count'] == 0


def test_operator_sees_the_credit_alert(app, client, student_client, monkeypatch):
    _failing_chat(monkeypatch, CREDIT_MESSAGE)
    student_client.post('/api/start', json={'subject': '物理', 'difficulty': '大学受験'})

    op = app.app.test_client()
    op.post('/api/signup', json=_signup_payload(email='op@example.com', join_code=''))
    with core.get_db() as conn:
        conn.execute("UPDATE users SET is_operator = 1 WHERE email = 'op@example.com'")
        conn.commit()
    credit = op.get('/api/operator/ai-alerts').get_json()['credit']
    assert credit['count'] >= 1 and credit['last_at'].endswith('+09:00')
    # クレジット切れは予備に切り替えないので、記録されるのは最初のモデルの提供元だけ
    import ai_config
    assert credit['providers'] == [core.PROVIDER_NAMES[ai_config.provider_of_model(core.ALL_MODELS[0])]]

    # 生徒・先生は見られない
    assert student_client.get('/api/operator/ai-alerts').status_code == 403


def test_old_credit_errors_are_not_shown(app):
    with core.get_db() as conn:
        conn.execute("INSERT INTO api_calls (model, endpoint, success, provider, error_kind, created_at) "
                     "VALUES ('claude-haiku-5-5', 'chat', 0, 'anthropic', 'credit', '2020-01-01 00:00:00')")
        conn.commit()
    assert core.recent_credit_errors()['count'] == 0


def test_analysis_passes_the_error_to_the_callback(monkeypatch):
    seen = []

    class Boom(Exception):
        pass

    def raise_credit(*a, **k):
        raise Boom(CREDIT_MESSAGE)
    monkeypatch.setattr('llm_anthropic.generate_json', raise_credit)
    monkeypatch.setattr('llm_anthropic.get_client', lambda: None)
    rows = [{'role': 'feyn', 'message': 'なんで？'}, {'role': 'user', 'message': '力がはたらくから'}]
    gap_analyzer.analyze_session(None, ['claude-haiku-5-5'], '物理', '大学受験', rows,
                                 on_attempt=lambda model, ok, usage=None, error=None: seen.append((model, ok, error)))
    assert seen and seen[0][1] is False and llm.classify_error(seen[0][2]) == llm.ERROR_CREDIT
    # error を受け取らないコールバックも、今までどおり動く
    old = []
    gap_analyzer.analyze_session(None, ['claude-haiku-5-5'], '物理', '大学受験', rows,
                                 on_attempt=lambda model, ok: old.append((model, ok)))
    assert old == [('claude-haiku-5-5', False)]
