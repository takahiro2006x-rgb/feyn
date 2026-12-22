"""AIの返事の太字の記号（**…**）を外す"""
import pytest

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


@pytest.mark.parametrize('text, shown', [
    ('Feynとして、最初の発言をします。\nねえ、傾きって何？', 'ねえ、傾きって何？'),
    ('なんでそうなるの？\n\n【進行メモ（アプリから。相手には見えていないので、触れない）】相手の返事は2回目。', 'なんでそうなるの？'),
    ('Feynとしては、そこが分からないんだよね。\nなんで？', 'Feynとしては、そこが分からないんだよね。\nなんで？'),
])
def test_backstage_words_are_not_shown(text, shown):
    assert tutoring.plain(text) == shown
