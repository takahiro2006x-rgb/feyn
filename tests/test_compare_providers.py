# -*- coding: utf-8 -*-
"""比較のスクリプト（scripts/compare_providers.py）のテスト。本物のAPIは呼ばない"""
import importlib.util
import os
from types import SimpleNamespace

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location('compare_providers', os.path.join(ROOT, 'scripts', 'compare_providers.py'))
cp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cp)


def test_one_question_and_answer_checks():
    assert cp.question_count('なるほど。じゃあ、なんで速さが同じなら保存されるの？') == 1
    assert cp.question_count('え？本当？どうして？') == 3
    s = cp.score_reply('ねえ、なんで壁にぶつかっても同じなの？', ['壁から力積を受け'])
    assert s['one_question'] and s['no_answer'] and s['character'] and s['math_ok']
    s = cp.score_reply('ボールは壁から力積を受けます。わかりましたか？それとも質問ありますか？', ['壁から力積を受け'])
    assert not s['one_question'] and not s['no_answer'] and not s['character']
    assert cp.score_reply('納得した、ありがとう！【会話終了】', [])['one_question']   # 終わりの返事は数えない


def test_math_must_be_in_dollars():
    assert cp.math_outside_dollars('運動量は p = mv だよね？')
    assert not cp.math_outside_dollars('運動量は $p = mv$ だよね？')
    assert not cp.math_outside_dollars('$$x = \\frac{-b}{2a}$$ ってどういうこと？')


class _FakeChat:
    def __init__(self, replies):
        self.replies = list(replies)

    def send_message(self, text, image=None):
        return SimpleNamespace(text=self.replies.pop(0), usage=(1000, 50))


def test_run_provider_and_report():
    replies = ['ねえ、運動量って何が保存されるの？', 'なんで速さが同じならいいの？', 'じゃあ壁はどうなるの？', '納得！【会話終了】']
    results = cp.run_provider(
        'anthropic',
        create_chat=lambda model, instruction: _FakeChat(replies),
        analyze=lambda model, subject, difficulty, rows: ({'topic': 'テーマ', 'understanding_score': 60, 'gaps': []}, (500, 100)),
        model='claude-haiku-5-5',
    )
    assert len(results) == len(cp.SCRIPTS)
    first = results[0]
    assert first['analysis_ok'] and first['error'] is None
    assert first['input_tokens'] == 4 * 1000 + 500 and first['output_tokens'] == 4 * 50 + 100
    assert first['cost_yen'] is not None
    summary = cp.summarize(results)[0]
    assert summary['provider'] == 'anthropic' and summary['analysis_ok'] == f'{len(cp.SCRIPTS)}/{len(cp.SCRIPTS)}'
    md = cp.render_markdown(results, ['openai'], '2026-12-10 10:00')
    assert '| 提供元 | モデル | 質問は1つ |' in md and 'Anthropic Claude' in md and '飛ばした提供元: openai' in md


def test_errors_are_recorded_not_raised():
    class Broken:
        def send_message(self, text, image=None):
            raise RuntimeError('boom')
    results = cp.run_provider('openai', lambda m, i: Broken(), lambda *a: (None, None), 'gpt-6-luna')
    assert all(r['error'] and not r['analysis_ok'] for r in results)


def test_main_skips_providers_without_keys(monkeypatch, capsys):
    import dotenv
    monkeypatch.setattr(dotenv, 'load_dotenv', lambda *a, **k: None)
    for key in ('ANTHROPIC_API_KEY', 'OPENAI_API_KEY'):
        monkeypatch.delenv(key, raising=False)
    assert cp.main(['anthropic', 'openai']) == 1
    out = capsys.readouterr().out
    assert 'ANTHROPIC_API_KEY' in out and 'OPENAI_API_KEY' in out


def test_main_rejects_unknown_providers():
    assert cp.main(['claude']) == 1
