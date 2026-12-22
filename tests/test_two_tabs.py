# -*- coding: utf-8 -*-
"""同じ科目の会話を2つのタブで開いても、会話が混ざらない（1つの会話に1つの鍵）"""
from datetime import timedelta

import core
from test_restart_and_resend import Replies, _me, _say, _start, ai  # noqa: F401


def _lines(user_id):
    """会話ごとの発言（始めた順）"""
    with core.get_db() as conn:
        rows = conn.execute('SELECT session_id, message FROM conversation_logs WHERE user_id = ? ORDER BY id',
                            (user_id,)).fetchall()
    talks = {}
    for r in rows:
        talks.setdefault(r['session_id'], []).append(r['message'])
    return list(talks.values())


def test_messages_from_two_tabs_go_to_their_own_conversation(student_client, ai):  # noqa: F811
    ai.texts = ['Aの質問', 'Bの質問', 'Aへの返事', 'Bへの返事']
    tab_a, tab_b = _start(student_client), _start(student_client)
    _say(student_client, tab_a, 'Aの説明')
    _say(student_client, tab_b, 'Bの説明')
    assert _lines(_me(student_client)) == [['Aの質問', 'Aの説明', 'Aへの返事'], ['Bの質問', 'Bの説明', 'Bへの返事']]


def test_finishing_in_one_tab_still_records_the_analysis_of_that_tab(student_client, ai):  # noqa: F811
    ai.texts = ['Aの質問', 'Bの質問', 'なるほど！【会話終了】', 'それで？']
    tab_a, tab_b = _start(student_client), _start(student_client)
    assert _say(student_client, tab_a).get_json()['is_done'] is True
    assert student_client.post('/api/complete', json={'session_key': tab_a}).status_code == 200
    # 片方が終わっても、もう片方は続けられる
    assert _say(student_client, tab_b).get_json()['reply'] == 'それで？'


def test_hint_is_about_the_question_shown_in_that_tab(student_client, ai, monkeypatch):  # noqa: F811
    ai.texts = ['Aの質問', 'Bの質問']
    asked = []
    monkeypatch.setattr(core, 'generate_once', lambda instruction, text, *a, **k: asked.append(text) or '浮力')
    tab_a, _ = _start(student_client), _start(student_client)
    assert student_client.post('/api/hint', json={'session_key': tab_a}).status_code == 200
    assert 'Aの質問' in asked[0]


def test_each_tab_goes_on_after_a_server_restart(student_client, ai):  # noqa: F811
    ai.texts = ['Aの質問', 'Bの質問', 'Aへの返事']
    tab_a, _ = _start(student_client), _start(student_client)
    core.chat_sessions.clear()   # サーバーの再起動
    assert _say(student_client, tab_a, 'Aの説明').status_code == 200
    assert _lines(_me(student_client))[0] == ['Aの質問', 'Aの説明', 'Aへの返事']


def test_conversation_goes_on_after_midnight_and_a_restart(student_client, ai, monkeypatch):  # noqa: F811
    """夜の11時台に始めた会話が、0時をまたいでサーバーが再起動しても「見つかりません」にならない"""
    key = _start(student_client)
    tomorrow = str(core.today_jst() + timedelta(days=1))
    monkeypatch.setattr(core, 'today_jst_str', lambda: tomorrow)
    core.chat_sessions.clear()
    assert _say(student_client, key).status_code == 200


def test_hint_and_answer_work_right_after_a_server_restart(student_client, ai, monkeypatch):  # noqa: F811
    monkeypatch.setattr(core, 'generate_once', lambda *a, **k: '浮力')
    key = _start(student_client)
    for url in ('/api/hint', '/api/reveal'):
        core.chat_sessions.clear()
        assert student_client.post(url, json={'session_key': key}).status_code == 200


def test_no_hint_after_the_conversation_is_over(student_client, ai, monkeypatch):  # noqa: F811
    """終わったあとにヒントを頼んでも、AIを呼ばない"""
    monkeypatch.setattr(core, 'generate_once', lambda *a, **k: 1 / 0)
    ai.texts = ['質問', 'なるほど！【会話終了】']
    key = _start(student_client)
    _say(student_client, key)
    for url in ('/api/hint', '/api/reveal'):
        resp = student_client.post(url, json={'session_key': key})
        assert resp.status_code == 400 and 'もう終わっています' in resp.get_json()['error']


def test_another_students_conversation_cannot_be_opened(student_client, ai, app):  # noqa: F811
    from conftest import _signup_payload
    key = _start(student_client)
    other = app.app.test_client()
    other.post('/api/signup', json=_signup_payload(email='other@example.com'))
    stolen = f"{_me(other)}_{key.split('_', 1)[1]}"
    core.chat_sessions.clear()
    for k in (key, stolen):
        assert _say(other, k).status_code == 400
        assert other.post('/api/hint', json={'session_key': k}).status_code == 400


def test_old_conversations_do_not_pile_up_in_memory(student_client, ai, monkeypatch):  # noqa: F811
    monkeypatch.setattr(core, 'check_and_consume_life', lambda user_id: None)
    keys = [_start(student_client) for _ in range(12)]
    assert len(core.chat_sessions) <= 5
    assert _say(student_client, keys[0]).status_code == 200   # 記録から戻せる
