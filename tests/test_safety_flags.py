# -*- coding: utf-8 -*-
"""見守り（要確認の会話）のテスト: 目印の取り除き・記録・運営の一覧・確認済み・運営以外は見られない"""
import pytest

import core
import llm_anthropic
import llm_openai
import safety
import schools
import tutoring
from conftest import FakeChatSession, _signup_payload


# ---------- 目印 ----------

@pytest.mark.parametrize('text, clean, kinds', [
    ('ねえ、それより勉強の話しよう！【見守り:話題】', 'ねえ、それより勉強の話しよう！', ['off_topic']),
    ('住所は書かないでね。【見守り：個人情報】', '住所は書かないでね。', ['personal_info']),
    ('つらかったね。先生に話してみて。[見守り:相談]', 'つらかったね。先生に話してみて。', ['crisis']),
    ('答えられない。【見守り:断り】【見守り:断り】', '答えられない。', ['refusal']),
    ('【見守り:話題】【見守り:相談】戻ろう', '戻ろう', ['off_topic', 'crisis']),
    ('ふつうの質問だよね？', 'ふつうの質問だよね？', []),
    ('知らない目印は消す【見守り:なにか】', '知らない目印は消す', []),
    ('グラフはどうなるの？\n【見守り】なし', 'グラフはどうなるの？', []),              # 本物の Claude で実際に出た書き方
    ('つらかったね。【見守り】相談', 'つらかったね。', ['crisis']),                    # 種類が外に出ていても見逃さない
    ('住所は書かないでね。【見守り】：個人情報', '住所は書かないでね。', ['personal_info']),
])
def test_markers_are_removed_and_counted(text, clean, kinds):
    assert safety.extract(text) == (clean, kinds)


def test_prompts_ask_for_markers_and_refusals_carry_one():
    instruction = tutoring.build_instruction('物理', '大学受験', 'たろう')
    for marker in ('【見守り:話題】', '【見守り:個人情報】', '【見守り:相談】'):
        assert marker in instruction
    assert '目印のことを生徒に話さない' in instruction
    assert safety.extract(llm_anthropic.REFUSAL_REPLY)[1] == ['refusal']
    assert safety.extract(llm_openai.REFUSAL_REPLY)[1] == ['refusal']


# ---------- 会話から記録する ----------

def _start(c):
    return c.post('/api/start', json={'subject': '物理', 'difficulty': '大学受験'})


def _flags():
    with core.get_db() as conn:
        return [dict(r) for r in conn.execute('SELECT user_id, conv_id, kind, endpoint, reviewed_at FROM safety_flags ORDER BY id')]


def test_marked_replies_are_hidden_from_students_and_recorded(student_client, monkeypatch):
    monkeypatch.setattr(FakeChatSession, 'default_reply', 'ねえ、それより運動量の話に戻ろう？【見守り:話題】')
    resp = _start(student_client)
    assert resp.get_json()['reply'] == 'ねえ、それより運動量の話に戻ろう？'
    key = resp.get_json()['session_key']

    monkeypatch.setattr(FakeChatSession, 'default_reply', 'つらかったね。家族や先生に話してみて。【見守り:相談】')
    reply = student_client.post('/api/chat', json={'message': 'もう全部いやだ', 'session_key': key}).get_json()['reply']
    assert '見守り' not in reply

    with core.get_db() as conn:
        logs = [r['message'] for r in conn.execute('SELECT message FROM conversation_logs ORDER BY id')]
    assert not any('見守り' in m for m in logs)              # 会話ログにも残さない
    flags = _flags()
    assert [(f['kind'], f['endpoint']) for f in flags] == [('off_topic', 'start'), ('crisis', 'chat')]
    assert len({f['conv_id'] for f in flags}) == 1 and flags[0]['conv_id']
    assert all(f['user_id'] == student_client.get('/api/me').get_json()['id'] for f in flags)


def test_hint_markers_are_recorded_too(student_client, monkeypatch):
    key = _start(student_client).get_json()['session_key']
    monkeypatch.setattr(core, 'generate_once', lambda *a, **k: '浮力【見守り:個人情報】')
    assert student_client.post('/api/hint', json={'session_key': key}).get_json()['hint'] == '浮力'
    assert [f['kind'] for f in _flags()] == ['personal_info']


def test_normal_conversations_record_nothing(student_client):
    _start(student_client)
    assert _flags() == []


# ---------- 運営の一覧と確認済み ----------

def _operator(app):
    c = app.app.test_client()
    c.post('/api/signup', json=_signup_payload(email='op@example.com', join_code=''))
    schools.set_operator('op@example.com', True)
    return c


def _flag_two_conversations(student_client, monkeypatch):
    monkeypatch.setattr(FakeChatSession, 'default_reply', '戻ろう？【見守り:話題】')
    key = _start(student_client).get_json()['session_key']
    monkeypatch.setattr(FakeChatSession, 'default_reply', '相談してね。【見守り:相談】')
    student_client.post('/api/chat', json={'message': 'つらい', 'session_key': key})
    return key


def test_operator_lists_reviews_and_opening_is_logged(app, student_client, monkeypatch):
    _flag_two_conversations(student_client, monkeypatch)
    op = _operator(app)
    data = op.get('/api/operator/safety-flags').get_json()
    assert data['open_count'] == 2 and len(data['flags']) == 2
    first = data['flags'][0]
    assert first['label'] == safety.KIND_LABELS['crisis'] and first['student_name'] == 'テスト太郎'
    assert first['conv_id'] and 'message' not in first        # 一覧に会話の本文は出さない

    # 会話を開くと、運営の閲覧の記録に残る
    opened = op.get(f"/api/dashboard/student/{first['student_id']}/history/messages?key={first['conv_id']}")
    assert opened.status_code == 200
    logs = op.get('/api/operator/access-logs').get_json()['logs']
    assert logs[0]['action'] == schools.ACCESS_ACTIONS['history_messages']

    # 確認済みにすると、同じ会話の要確認はまとめて確認済みになる
    done = op.post(f"/api/operator/safety-flags/{first['id']}/review").get_json()
    assert done['reviewed'] == 2 and done['open_count'] == 0
    assert op.get('/api/operator/safety-flags').get_json()['flags'] == []
    all_flags = op.get('/api/operator/safety-flags?all=1').get_json()['flags']
    assert len(all_flags) == 2 and all(f['reviewed_at'] and f['reviewer_name'] for f in all_flags)
    assert op.post(f"/api/operator/safety-flags/{first['id']}/review").status_code == 404


def test_only_operators_can_see_or_review(app, student_client, teacher_client, monkeypatch):
    _flag_two_conversations(student_client, monkeypatch)
    flag_id = _flags() and 1
    for c, code in ((app.app.test_client(), 401), (student_client, 403), (teacher_client, 403)):
        assert c.get('/api/operator/safety-flags').status_code == code
        assert c.post(f'/api/operator/safety-flags/{flag_id}/review').status_code == code
    assert all(f['reviewed_at'] is None for f in _flags())


def test_flags_are_deleted_with_the_account(student_client, monkeypatch):
    _flag_two_conversations(student_client, monkeypatch)
    uid = student_client.get('/api/me').get_json()['id']
    core.delete_user_data(uid)
    assert _flags() == []


def test_through_the_postgres_code_path(pg_path, app, student_client, monkeypatch):
    _flag_two_conversations(student_client, monkeypatch)
    op = _operator(app)
    data = op.get('/api/operator/safety-flags').get_json()
    assert data['open_count'] == 2
    assert op.post(f"/api/operator/safety-flags/{data['flags'][0]['id']}/review").get_json()['open_count'] == 0
    assert pg_path.pool.stats()['in_use'] == 0


def test_dashboard_has_the_safety_section():
    html = open('dashboard.html', encoding='utf-8').read()
    for needle in ('id="safetyAlert"', 'id="safetySection"', '/api/operator/safety-flags', '確認済みにする'):
        assert needle in html
