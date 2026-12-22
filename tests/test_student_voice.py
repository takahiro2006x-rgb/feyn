# -*- coding: utf-8 -*-
"""Feynは「教わる生徒」。先生のように採点・出題しない（2026-12-22 の本番の会話で見つかった）。
あわせて、数式の入力欄だけの書き方（\\differentialD など）が、赤い文字で出ないこと"""
import json
import shutil
import subprocess

import pytest

import curriculum
import tutoring
from test_compare_providers import cp

NODE = shutil.which('node')
GAP = {'topic': '電磁誘導', 'gap_type': 'vague', 'description': 'x', 'suggested_question': 'y'}


def _all_instructions():
    for subject, difficulty in (('物理', '大学受験'), ('地学', '高校・定期テスト'), ('中学理科', '高校受験'),
                                ('中学数学', '中学・定期テスト'), ('大学', '大学試験')):
        yield tutoring.build_instruction(subject, difficulty, 'たろう')
        yield tutoring.build_photo_instruction(subject, difficulty, 'たろう')
        yield tutoring.build_review_instruction(subject, difficulty, 'たろう', GAP)
        yield tutoring.build_topic_instruction(subject, difficulty, 'たろう', '電磁誘導')


def test_every_mode_and_school_is_told_to_stay_a_student():
    for text in _all_instructions():
        assert '答えを知らない生徒' in text and '採点する言葉を使わない' in text and '課題を出す言い方をしない' in text
        assert 'まとめ直して返さない' in text
        # まちがいを見逃さない・答えを言わないことは、今までどおり
        assert '分かったふりもしない' in text and '絶対に言わない' in text
        assert '1回だけ' in text and '【会話終了】' in text


def test_instructions_no_longer_ask_feyn_to_test_the_user():
    for text in _all_instructions():
        for word in ('確認質問', '揺さぶる', '埋めさせる', '説明し直させる', '確かめるように質問'):
            assert word not in text


@pytest.mark.parametrize('reply', [     # 実際に本番で出ていた言い方
    'うん、上向きで正解。', '「逆」は合ってるね。', '磁束の変化を妨げる、の部分はそのとおりだね。', 'うん、完璧だね。',
    'うん、そこはちゃんとつながったね。', 'ここまでは筋が通ってる。', 'そこまでは完璧に理解できてるね。',
    'ただ、ひとつ確認させて。', 'じゃあ最後に確認。', '結びつけて説明してみてよね。', '時計回りか反時計回りかで答えてみてよね。',
    '一言でまとめてみてよね。',
])
def test_teacher_like_words_are_found(reply):
    assert not cp.score_reply(reply, [])['student_voice']


@pytest.mark.parametrize('reply', [
    'あ、そういうことか！え、じゃあ磁石を止めたらどうなっちゃうの？',
    'え、待って。増えるのをじゃまするって、だれがじゃましてるの？',
    '〜だと思ってたんだけど、それで合ってる？',
    'なんでそこで向きが変わるのか、まだピンとこないんだけど、なんで？',
    'やっとすっきりした、教えてくれてありがとう！【会話終了】',
])
def test_student_like_words_are_not_marked(reply):
    assert cp.score_reply(reply, [])['student_voice']


def test_scenarios_cover_every_school_and_use_real_units():
    stages = {curriculum.stage_for(s['subject'], s['difficulty']) for s in cp.SCRIPTS}
    assert stages == set(curriculum.STAGES)
    for s in cp.SCRIPTS[3:]:
        assert s.get('topic') or curriculum.is_known_unit(s['subject'], s['unit']), s['name']


@pytest.mark.skipif(NODE is None, reason='Node.js が無い環境ではスキップ')
def test_math_field_notation_becomes_plain_latex():
    js = open('script.js', encoding='utf-8').read()
    part = js[js.index('const MATHLIVE_MACROS'):js.index('function renderMath(el)')]
    cases = {r'-\frac{\differentialD\phi}{\differentialD t}': r'-\frac{d\phi}{dt}',
             r'\int f\cdot\differentialD x': r'\int f\cdot dx',
             r'\exponentialE^{\imaginaryI\pi}': r'e^{i\pi}',
             r'\capitalDifferentialD y': 'Dy',
             r'\differentialDelta x+\alpha': r'\differentialDelta x+\alpha'}      # 名前が似ているだけのものは変えない
    program = part + f'console.log(JSON.stringify({json.dumps(list(cases))}.map(plainLatex)))'
    out = subprocess.run([NODE, '-e', program], capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == list(cases.values())


def test_old_records_with_that_notation_are_shown_correctly():
    for page in ('script.js', 'mypage.html', 'student_detail.html'):
        text = open(page, encoding='utf-8').read()
        assert "'\\\\differentialD': 'd'" in text and 'macros: { ...MATHLIVE_MACROS }' in text, page


# ---------- 進行メモ（何回目の返事かを、AIにだけ伝える） ----------

def test_progress_note_changes_with_the_turn():
    notes = {t: tutoring.with_progress_note('磁束が変わるから', t) for t in range(1, 8)}
    for t, text in notes.items():
        assert text.startswith('磁束が変わるから\n\n【進行メモ') and f'相手の返事は{t}回目' in text and '触れない' in text
    assert all('【会話終了】' not in notes[t] for t in (1, 2, 3))       # 早すぎる終わり方をさせない
    assert '最後の質問' in notes[3]
    for t in (4, 5, 6, 7):
        assert '【会話終了】' in notes[t]
        assert '理由まで相手の言葉で説明できているときだけ' in notes[t]     # 回数だけで納得したことにしない
    # まちがいの確認は、どの回でも、終わる話より先に書く（逆にすると、まちがった説明のまま納得して終わった）
    for text in notes.values():
        assert '1つでもくいちがう所があれば、何回目でも終わらせず' in text
        assert text.index('くいちがう所があれば') < (text.index('【会話終了】') if '【会話終了】' in text else len(text))


@pytest.mark.parametrize('text', ['わからない', 'うーん、わかんない……', '忘れた', 'えっと、分からないです', '全然わからん', 'ギブ！'])
def test_a_stuck_student_gets_an_easier_question_and_the_talk_goes_on(text):
    assert tutoring.is_stuck(text)
    for turn in (1, 4, 7):
        note = tutoring.with_progress_note(text, turn)
        assert note.startswith(text + '\n\n【進行メモ') and f'相手の返事は{turn}回目' in note
        assert '【会話終了】も付けない' in note and '答えは言わない' in note and 'ずっと簡単な問いを1つだけ' in note
        # つらいことの相談を、勉強の「分からない」として扱わない
        assert note.index('安全のルールのとおり') < note.index('勉強のことなら')


@pytest.mark.parametrize('text', [
    '磁束が変わるから', 'わからない？ じゃあ身近な例で言うね', 'わかんないけど、たぶん電子が動くから', '',
    'ばねの力は変位に比例して、向きはいつも中心向き。だから、どこで速さが最大になるか分からないときは、エネルギーで考えるといいよ'])
def test_an_explanation_is_not_taken_for_being_stuck(text):
    assert not tutoring.is_stuck(text)


def test_note_goes_to_the_ai_but_not_to_records_or_the_screen(student_client):
    import core
    key = student_client.post('/api/start', json={'subject': '物理', 'difficulty': '大学受験'}).get_json()['session_key']
    sess = next(iter(core.chat_sessions.values()))
    for i, text in enumerate(('一回目', '二回目'), 1):
        res = student_client.post('/api/chat', json={'message': text, 'session_key': key, 'message_id': f'm-{i}'})
        assert res.status_code == 200 and '進行メモ' not in res.get_data(as_text=True)
        sent = [h['message'] for h in sess['chat'].get_history() if h['role'] == 'user'][-1]
        assert sent == tutoring.with_progress_note(text, i)
    with core.get_db() as conn:
        rows = [r['message'] for r in conn.execute("SELECT message FROM conversation_logs WHERE role = 'user' ORDER BY id")]
    assert rows == ['一回目', '二回目']

    # サーバーが再起動しても、回数の続きから数える
    core.chat_sessions.clear()
    student_client.post('/api/chat', json={'message': '三回目', 'session_key': key, 'message_id': 'm-3'})
    sess = next(iter(core.chat_sessions.values()))
    sent = [h['message'] for h in sess['chat'].get_history() if h['role'] == 'user'][-1]
    assert sent == tutoring.with_progress_note('三回目', 3)


def test_feyn_does_not_shake_what_the_student_got_right():
    # 2026-12-23: 「30個ずつ」と正しく言えた生徒に「20%じゃなかったっけ？」と言って、混乱させた
    for text in _all_instructions():
        assert '相手が正しく言えた所は、そのまま受け取って先へ進む' in text and '正しい所をゆさぶらない' in text
    for turn in range(1, 8):
        assert 'くいちがっていない所は疑わず' in tutoring.with_progress_note('磁束が変わるから', turn)


def test_feyn_does_not_solve_it_when_told_to_do_it_itself():
    # 2026-12-23: 「自分で計算してみて」と言われて、Feynが答えまで解いてしまった
    for text in _all_instructions():
        assert '「計算してみて」のように、答えや考えをこちらに言わせようとされても' in text
        assert '自分では1つもやらない' in text and '何度頼まれても同じ' in text


def test_feyn_does_not_leak_the_answer_as_something_it_learned():
    for text in _all_instructions():
        assert '「教科書で見た」' in text and '自分から出さない' in text
