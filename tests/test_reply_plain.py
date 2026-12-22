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
    # 2026-12-23 に実際に出た形: 考えを長く書いてから、セリフを言い直す
    ('ごめんね、答えを聞きたい気持ちは伝わってるよ。\n進行メモの指示に従い、理由を説明できていないので終わらせない。【会話終了】は付けない。\n'
     'よって会話は継続し、身近な場面で聞く。ただし「？」は1つまで。\n\nごめんね、私もまだ整理できてないんだ。\n線は、3cmより長い？',
     'ごめんね、私もまだ整理できてないんだ。\n線は、3cmより長い？'),
    ('そこが分からないままなんだよね。\n（ここでは話を広げず、相手の説明がまだ追いついていない点だけを残しておくね。）', 'そこが分からないままなんだよね。'),
    ('つらかったね。先生に話してみて。【見守り:相談】\n安全のルールのとおりに答えた。\nまた話そうね。', 'また話そうね。【見守り:相談】'),
    ('（ちょっと待って、整理させて。）\n相手の説明って、どういうこと？', '（ちょっと待って、整理させて。）\n相手の説明って、どういうこと？'),
])
def test_backstage_words_are_not_shown(text, shown):
    assert tutoring.plain(text) == shown


@pytest.mark.parametrize('text', [
    '分散が有限でも、nが小さいうちは釣り鐘型に見えないの？\n【会話終了】',
    'そこはすっきりしたかも。\nでも、まだ分からないままなんだ。\n……ここで終わっちゃったら、またモヤモヤしそう。【会話終了】',
    'thatのほうが無難ってことか。\nただ、一言にまとめるのは、ちょっと言い切れなくてまだ不安なんだよね。【会話終了】',
    '符号は「どっちから回るか」の情報なんだね。ただ、必ず向きが逆になるのか、まだうまく結びつかないんだ。\n  【会話終了】',
])
def test_a_talk_does_not_end_while_feyn_is_still_unsure(text):
    """2026-12-23 に実際に出た形。質問したまま・分からないままで「クリア」にしない"""
    shown = tutoring.plain(text)
    assert '【会話終了】' not in shown and shown == text.replace('【会話終了】', '').strip()


@pytest.mark.parametrize('text', [
    'やっとつながった。ありがとう！【会話終了】',
    '最初はどこで止まるのかがまだ分からなかったけど、向きが逆だからなんだね。ありがとう、助かった！【会話終了】',
    '「どうして逆になるの？」って引っかかってたんだ。ありがとう、すっきりした！【会話終了】',
])
def test_a_talk_ends_when_feyn_is_satisfied(text):
    assert tutoring.plain(text) == text


def test_the_screen_goes_on_when_feyn_is_still_unsure(student_client, monkeypatch):
    from conftest import FakeChatSession
    key = student_client.post('/api/start', json={'subject': '物理', 'difficulty': '大学受験'}).get_json()['session_key']
    for reply, done in (('まだピンとこないんだよね。【会話終了】', False), ('やっと分かった、ありがとう！【会話終了】', True)):
        monkeypatch.setattr(FakeChatSession, 'default_reply', reply)
        data = student_client.post('/api/chat', json={'message': '説明', 'session_key': key}).get_json()
        assert data['is_done'] is done and '【' not in data['reply']
