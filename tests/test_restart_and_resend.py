# -*- coding: utf-8 -*-
"""サーバーが再起動しても復習・課題のつながりが切れない／通信が切れて送り直しても二重に記録しない"""
import threading
from types import SimpleNamespace

import pytest

import core
import gap_analyzer
import llm


class Replies:
    """AIの代わり。返事を順番に返し、何回呼ばれたかを数える"""

    def __init__(self, *texts):
        self.texts, self.asked, self.before = list(texts), [], None

    def create_chat(self, gemini, groq, model, instruction, history=None):
        outer = self

        class Chat:
            def __init__(self):
                self.history = list(history or [])

            def send_message(self, text, image=None):
                outer.asked.append(text)
                if outer.before:
                    outer.before()
                reply = outer.texts.pop(0) if outer.texts else 'なんで？'
                self.history += [{'role': 'user', 'message': text}, {'role': 'model', 'message': reply}]
                return SimpleNamespace(text=reply)

            def get_history(self):
                return list(self.history)
        return Chat()


@pytest.fixture
def ai(monkeypatch, app):
    replies = Replies()
    monkeypatch.setattr(llm, 'create_chat', replies.create_chat)
    return replies


def _me(client):
    return client.get('/api/me').get_json()['id']


def _one(sql, *params):
    with core.get_db() as conn:
        return dict(conn.execute(sql, params).fetchone())


def _gap(user_id, topic='慣性の法則'):
    with core.get_db() as conn:
        conn.execute("INSERT INTO knowledge_gaps (user_id, subject, topic, gap_type, description, evidence, suggested_question, session_date) "
                     "VALUES (?, '物理', ?, 'vague', '摩擦が無いときの話を混ぜている', 'e', 'q', '2026-12-01')", (user_id, topic))
        gap_id = conn.execute('SELECT MAX(id) AS id FROM knowledge_gaps').fetchone()['id']
        conn.commit()
    return gap_id


def _start(client, **body):
    resp = client.post('/api/start', json={'subject': '物理', 'difficulty': '大学受験', **body})
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()['session_key']


def _say(client, key, text='説明', **body):
    return client.post('/api/chat', json={'session_key': key, 'message': text, **body})


def _messages(user_id):
    with core.get_db() as conn:
        return [(r['role'], r['message']) for r in conn.execute(
            'SELECT role, message FROM conversation_logs WHERE user_id = ? ORDER BY id', (user_id,)).fetchall()]


def restart():
    core.chat_sessions.clear()


# ===== 再起動しても、復習・課題のつながりが残る =====
@pytest.mark.parametrize('database', ['sqlite', 'postgres'])
def test_review_is_resolved_after_a_restart(student_client, ai, request, database):
    if database == 'postgres':
        request.getfixturevalue('pg_path')
    uid = _me(student_client)
    gap_id = _gap(uid)
    key = _start(student_client, gap_id=gap_id)
    before = core.chat_sessions[key]['instruction']
    restart()
    ai.texts = ['納得！【会話終了】']
    assert _say(student_client, key).get_json()['is_done'] is True
    # 話している弱点も忘れない
    assert core.chat_sessions[key]['instruction'].split('【今回の役割')[1] == before.split('【今回の役割')[1]
    gap = _one('SELECT status, review_count, next_review FROM knowledge_gaps WHERE id = ?', gap_id)
    assert gap['status'] == 'resolved' and gap['review_count'] == 1 and gap['next_review'] > core.today_jst_str()


def test_assignment_is_submitted_after_a_restart(student_client, teacher_client, ai):
    sid = _me(student_client)
    teacher_client.post('/api/dashboard/assignments', json={'student_id': sid, 'subject': '物理', 'unit': '音'})
    aid = student_client.get('/api/assignments').get_json()['assignments'][0]['id']
    key = _start(student_client, assignment_id=aid)
    restart()
    ai.texts = ['納得！【会話終了】']
    _say(student_client, key)
    assert _one('SELECT status FROM assignments WHERE id = ?', aid)['status'] == 'completed'


def test_resumed_review_keeps_the_link(student_client, ai):
    uid = _me(student_client)
    gap_id = _gap(uid)
    key = _start(student_client, gap_id=gap_id)
    _say(student_client, key)
    conv = _one('SELECT session_id FROM conversation_logs WHERE user_id = ? LIMIT 1', uid)['session_id']
    restart()
    assert student_client.post('/api/resume', json={'subject': '物理', 'date': core.today_jst_str(), 'session_id': conv}).status_code == 200
    assert core.chat_sessions[key]['gap_id'] == gap_id


def test_links_do_not_leak_into_other_conversations(student_client, ai):
    uid = _me(student_client)
    gap_id = _gap(uid)
    _start(student_client, gap_id=gap_id)
    key = _start(student_client)              # そのあとに始めた、ふつうの会話
    restart()
    ai.texts = ['納得！【会話終了】']
    _say(student_client, key)
    assert _one('SELECT status FROM knowledge_gaps WHERE id = ?', gap_id)['status'] == 'reviewing'


def test_deleted_or_someone_elses_gap_does_not_break_the_restore(student_client, ai):
    uid = _me(student_client)
    gap_id = _gap(uid)
    key = _start(student_client, gap_id=gap_id)
    with core.get_db() as conn:
        conn.execute('UPDATE knowledge_gaps SET user_id = ? WHERE id = ?', (uid + 1000, gap_id))
        conn.commit()
    restart()
    assert _say(student_client, key).status_code == 200
    assert core.chat_sessions[key]['gap_id'] is None and '復習モード' not in core.chat_sessions[key]['instruction']


def test_finish_is_recorded_even_if_the_complete_request_never_arrives(student_client, ai):
    uid = _me(student_client)
    gap_id = _gap(uid)
    key = _start(student_client, gap_id=gap_id)
    ai.texts = ['納得！【会話終了】']
    _say(student_client, key)                  # /api/complete は届かなかった
    assert _one('SELECT status FROM knowledge_gaps WHERE id = ?', gap_id)['status'] == 'resolved'
    student_client.post('/api/complete', json={'session_key': key})
    assert _one('SELECT review_count FROM knowledge_gaps WHERE id = ?', gap_id)['review_count'] == 1   # 二重に数えない


# ===== 送り直し =====
@pytest.mark.parametrize('after_restart', [False, True])
def test_resent_message_gets_the_lost_reply_and_is_recorded_once(student_client, ai, after_restart):
    uid = _me(student_client)
    key = _start(student_client)
    ai.texts = ['それって、どういうこと？']
    first = _say(student_client, key, message_id='m-1').get_json()       # 返事が生徒に届かなかった
    if after_restart:
        restart()
    asked = len(ai.asked)
    again = _say(student_client, key, message_id='m-1').get_json()
    assert again == first == {'reply': 'それって、どういうこと？', 'is_done': False, 'progress': 25}
    assert len(ai.asked) == asked                                         # AIも二度呼ばない
    assert [m for m in _messages(uid) if m[0] == 'user'] == [('user', '説明')]


@pytest.mark.parametrize('after_restart', [False, True])
def test_lost_final_reply_is_delivered_with_the_result(student_client, ai, monkeypatch, after_restart):
    analyzed = []
    monkeypatch.setattr(gap_analyzer, 'analyze_session', lambda *a, **k: analyzed.append(1) or {
        'topic': '慣性', 'understanding_score': 80, 'summary': 's', 'gaps': []})
    uid = _me(student_client)
    key = _start(student_client)
    ai.texts = ['納得！【会話終了】']
    _say(student_client, key, message_id='m-1')
    if after_restart:
        restart()
    assert _say(student_client, key, message_id='m-1').get_json() == {'reply': '納得！', 'is_done': True, 'progress': 100}
    assert student_client.post('/api/complete', json={'session_key': key}).get_json()['analysis']['topic'] == '慣性'
    # 終わったあとにまた送っても、分析は1回だけ・クリアも1回だけ
    assert _say(student_client, key, '別の文', message_id='m-2').status_code == 400
    assert student_client.post('/api/complete', json={'session_key': key}).status_code == 400
    assert analyzed == [1]
    assert _one('SELECT COUNT(*) AS n FROM session_logs WHERE user_id = ?', uid)['n'] == 1
    assert _one('SELECT sessions_count AS n FROM topic_progress WHERE user_id = ?', uid)['n'] == 1


def test_resend_waits_for_the_first_one_still_being_answered(app, student_client, ai):
    uid = _me(student_client)
    key = _start(student_client)
    entered, release = threading.Event(), threading.Event()
    ai.before = lambda: (entered.set(), release.wait(10))
    ai.texts = ['ほんとに？']
    cookie = student_client.get_cookie('session').value
    out = {}

    def send(name):
        c = app.app.test_client()
        c.set_cookie('session', cookie)
        out[name] = _say(c, key, message_id='m-1').get_json()
    first = threading.Thread(target=send, args=('first',))
    first.start()
    assert entered.wait(10)
    second = threading.Thread(target=send, args=('second',))   # 最初の返事を待たずに、送り直しが届く
    second.start()
    second.join(0.3)
    assert second.is_alive()
    release.set()
    first.join(10), second.join(10)
    assert out['first'] == out['second'] and out['first']['reply'] == 'ほんとに？'
    assert len([m for m in _messages(uid) if m[0] == 'user']) == 1


def test_waiting_too_long_is_told_as_busy(student_client, ai, monkeypatch):
    from blueprints import chat as chat_module
    monkeypatch.setattr(chat_module, 'SAME_CONVERSATION_WAIT', 0.05)
    key = _start(student_client)
    with core.chat_sessions[key]['lock']:
        assert _say(student_client, key, message_id='m-1').status_code == 503
    assert _say(student_client, key, message_id='m-1').status_code == 200    # 待ったあとは、ふつうに送れる


def test_failed_message_can_be_sent_again_with_the_same_number(student_client, ai):
    uid = _me(student_client)
    key = _start(student_client)

    def broken():
        raise RuntimeError('boom')
    ai.before = broken
    assert _say(student_client, key, message_id='m-1').status_code == 503
    ai.before = None
    assert _say(student_client, key, message_id='m-1').status_code == 200
    assert len([m for m in _messages(uid) if m[0] == 'user']) == 1


@pytest.mark.parametrize('ids', [('m-1', 'm-2'), (None, None), ('x' * 65, 'x' * 65), (5, 5), ('', '')])
def test_same_words_with_another_or_no_number_are_separate_messages(student_client, ai, ids):
    # 「わからない」を2回言うのは、ふつうのこと。番号を送ってこない更新前の画面も、今までどおり動く
    uid = _me(student_client)
    key = _start(student_client)
    for message_id in ids:
        assert _say(student_client, key, 'わからない', message_id=message_id).status_code == 200
    assert len([m for m in _messages(uid) if m[0] == 'user']) == 2


def test_number_from_an_earlier_conversation_is_not_reused(student_client, ai):
    uid = _me(student_client)
    for _ in range(2):
        key = _start(student_client)
        _say(student_client, key, message_id='m-1')
    assert len([m for m in _messages(uid) if m[0] == 'user']) == 2
