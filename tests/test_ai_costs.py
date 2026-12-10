# -*- coding: utf-8 -*-
"""AIの使用量と概算の費用（運営アカウントの画面）のテスト"""
from datetime import datetime, timedelta, timezone

import pytest

import core
import schools
from conftest import _signup_payload

NOW = datetime(2026, 12, 10, 3, 0, tzinfo=timezone.utc)


def _call(model, endpoint, ok, usage, conv_id, at):
    with core.get_db() as conn:
        conn.execute(
            'INSERT INTO api_calls (model, endpoint, success, provider, input_tokens, output_tokens, conv_id, created_at) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            (model, endpoint, 1 if ok else 0, core.ai_config.provider_of_model(model),
             usage[0] if usage else None, usage[1] if usage else None, conv_id,
             at.strftime('%Y-%m-%d %H:%M:%S'))
        )
        conn.commit()


def test_costs_are_grouped_by_provider_with_per_conversation_average(app):
    recent = NOW - timedelta(days=1)
    # Claude: 2会話。1会話目は開始＋分析、2会話目は開始だけ
    _call('claude-haiku-5-5', 'start', True, (10000, 1000), 'c1', recent)
    _call('claude-haiku-5-5', 'analysis', True, (2000, 500), 'c1', recent)
    _call('claude-haiku-5-5', 'start', True, (12000, 1500), 'c2', recent)
    # 数えないもの: 失敗・トークン数の無い昔の記録・期間の外
    _call('claude-haiku-5-5', 'chat', False, None, 'c2', recent)
    _call('gemini-2.5-flash', 'chat', True, None, None, recent)
    _call('claude-haiku-5-5', 'start', True, (99999, 9999), 'old', NOW - timedelta(days=40))
    # Groq は料金が分からない
    _call('llama-3.3-70b-versatile', 'chat', True, (500, 100), 'g1', recent)

    result = core.compute_ai_costs(days=30, now=NOW)
    by = {p['provider']: p for p in result['providers']}
    claude = by['anthropic']
    assert claude['conversations'] == 2 and claude['calls'] == 3
    assert claude['input_tokens'] == 24000 and claude['output_tokens'] == 3000
    # (24,000 × 0.10 + 3,000 × 0.50) / 1M = $0.0039 → 0.585円
    assert claude['cost_yen'] == pytest.approx(0.58, abs=0.01)
    assert claude['cost_per_conversation_yen'] == pytest.approx(0.29, abs=0.01)
    assert claude['cost_complete'] is True
    assert by['groq']['cost_complete'] is False
    assert by['groq']['cost_per_conversation_yen'] is None     # 0円に見せない
    assert 'gemini' not in by
    assert result['current_provider'] == core.AI_PROVIDER


def _operator(app):
    c = app.app.test_client()
    c.post('/api/signup', json=_signup_payload(email='op@example.com', join_code=''))
    schools.set_operator('op@example.com', True)
    return c


def test_only_operators_can_see_costs(app, student_client, teacher_client):
    assert app.app.test_client().get('/api/operator/ai-costs').status_code == 401
    assert student_client.get('/api/operator/ai-costs').status_code == 403
    assert teacher_client.get('/api/operator/ai-costs').status_code == 403
    data = _operator(app).get('/api/operator/ai-costs').get_json()
    assert data['providers'] == [] and data['current_models']


def test_costs_through_the_postgres_code_path(pg_path, app):
    _call('gpt-6-luna', 'start', True, (1000, 100), 'o1', datetime.now(timezone.utc))
    data = _operator(app).get('/api/operator/ai-costs').get_json()
    assert data['providers'][0]['provider'] == 'openai'
    assert pg_path.pool.stats()['in_use'] == 0


def test_dashboard_has_the_cost_section():
    html = open('dashboard.html', encoding='utf-8').read()
    assert 'id="aiCostSection"' in html and '/api/operator/ai-costs' in html
    assert '今日のGemini使用量' not in html
