# -*- coding: utf-8 -*-
"""絵文字・長文・目に見えない文字を送っても、サーバーのエラーにならない"""
import json

import core
from test_restart_and_resend import _me, _say, _start, ai  # noqa: F401


def _post_raw(client, url, body):
    """\\ud83d のような「半分だけの絵文字」を、ブラウザが送るときと同じ形（JSONの中の \\u）で送る"""
    return client.post(url, data=json.dumps(body), content_type='application/json')


def _last_user_message(client):
    with core.get_db() as conn:
        return conn.execute("SELECT message FROM conversation_logs WHERE user_id = ? AND role = 'user' ORDER BY id DESC",
                            (_me(client),)).fetchone()['message']


def test_emoji_and_line_breaks_are_kept(student_client, ai):  # noqa: F811
    key = _start(student_client)
    text = '力は🍎にはたらく\n\tだから👨‍👩‍👧‍👦も落ちる'
    assert _say(student_client, key, text).status_code == 200
    assert _last_user_message(student_client) == text


def test_broken_emoji_and_null_characters_are_dropped(student_client, ai):  # noqa: F811
    """半分に切れた絵文字は記録できず、\\x00 は本番のPostgresが受け付けない"""
    key = _start(student_client)
    assert _post_raw(student_client, '/api/chat', {'session_key': key, 'message': '力\ud83dは\x00重力'}).status_code == 200
    assert _last_user_message(student_client) == '力は重力'
    assert _say(student_client, key, '続き').status_code == 200   # 会話も壊れていない


def test_broken_emoji_in_a_name_or_topic(student_client, ai):  # noqa: F811
    assert _post_raw(student_client, '/api/update-name', {'name': 'はな\ud83d\x00'}).status_code == 200
    assert student_client.get('/api/me').get_json()['name'] == 'はな'
    assert _post_raw(student_client, '/api/start', {'subject': '物理', 'topic': '浮力\udc00'}).status_code == 200


def test_too_long_message_is_refused_before_calling_the_ai(student_client, ai):  # noqa: F811
    """教科書を丸ごと貼るなど。AIの費用は、そのあとの返事のたびに文の長さだけかかる"""
    from blueprints.chat import MESSAGE_MAX_LENGTH
    key = _start(student_client)
    asked = len(ai.asked)
    resp = _say(student_client, key, 'あ' * (MESSAGE_MAX_LENGTH + 1))
    assert resp.status_code == 400 and str(MESSAGE_MAX_LENGTH) in resp.get_json()['error']
    assert len(ai.asked) == asked
    assert _say(student_client, key, 'あ' * MESSAGE_MAX_LENGTH).status_code == 200


def test_a_message_that_is_not_text_is_refused(student_client, ai):  # noqa: F811
    key = _start(student_client)
    for message in (['a'], {'a': 1}, 5, '', '   ', None):
        assert _say(student_client, key, message).status_code == 400
