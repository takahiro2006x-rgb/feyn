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
