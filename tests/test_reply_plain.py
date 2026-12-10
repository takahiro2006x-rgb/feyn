"""AIの返事の太字の記号（**…**）を外す"""
import tutoring


def test_bold_markers_are_removed():
    assert tutoring.plain('じゃあ、**ぶつかる前の運動量**はいくつ？') == 'じゃあ、ぶつかる前の運動量はいくつ？'
    assert tutoring.plain('**A**と**B**') == 'AとB'


def test_other_text_is_kept():
    for text in ('', '$2\\times3$ は？', '* ひとつだけ', 'a ** b', '**閉じていない'):
        assert tutoring.plain(text) == text
    assert tutoring.plain(None) == ''


def test_reply_shown_without_bold(student_client, monkeypatch):
    from conftest import FakeChatSession
    monkeypatch.setattr(FakeChatSession, 'default_reply', 'じゃあ、**全体の運動量**はいくつ？')
    resp = student_client.post('/api/start', json={'subject': '物理', 'difficulty': '大学受験'})
    assert resp.get_json()['reply'] == 'じゃあ、全体の運動量はいくつ？'
    key = resp.get_json()['session_key']
    reply = student_client.post('/api/chat', json={'message': '外から力がはたらかないから', 'session_key': key}).get_json()['reply']
    assert '**' not in reply


def test_prompt_asks_for_one_question_and_no_marks():
    assert '発言の最後の1文だけを質問にする' in tutoring.SOCRATIC_RULES
    assert '** や #' in tutoring.SOCRATIC_RULES
