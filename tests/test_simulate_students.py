# -*- coding: utf-8 -*-
"""生徒役もAIにして会話を流すスクリプト（scripts/simulate_students.py）のテスト。本物のAPIは呼ばない"""
import importlib.util
import json
import os
from types import SimpleNamespace

import pytest

import tutoring
from test_compare_providers import cp  # noqa: F401  （scripts/ を読み込めるようにする）

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location('simulate_students', os.path.join(ROOT, 'scripts', 'simulate_students.py'))
sim = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sim)

CASE = {'title': '電磁誘導', 'subject': '物理', 'difficulty': '大学受験', 'unit': '電磁誘導', 'type': 'wrong', 'belief': '磁束が大きいほど電流も大きい'}


def _chats(finish_at):
    """Feyn は finish_at 回目の返事を聞いたら終わる。送られた文を sent に残す"""
    sent = []

    def create(model, instruction):
        is_feyn = 'Feyn' in instruction and '生徒役' in instruction

        class Chat:
            n = 0

            def send_message(self, text, image=None):
                self.n += 1
                if is_feyn:
                    sent.append(text)
                done = is_feyn and self.n == finish_at + 1
                return SimpleNamespace(text='わかった、ありがとう！【会話終了】' if done else 'なんでそうなるの？', usage=(1000, 100))
        return Chat()
    return create, sent


def test_conversation_runs_like_the_app_until_feyn_is_convinced():
    create, sent = _chats(3)
    result = sim.run_case(CASE, create)
    assert result['error'] is None and result['finished'] and result['replies'] == 3
    assert sent[1:] == [tutoring.with_progress_note('なんでそうなるの？', t) for t in (1, 2, 3)]
    assert result['usd'] == pytest.approx((7 * 1000 * 0.10 + 7 * 100 * 0.50) / 1e6)
    text = sim.render([result], '試し')
    assert '3回で納得' in text and '勘違い: 磁束が大きいほど' in text


def test_conversation_stops_at_the_limit():
    create, _ = _chats(99)
    result = sim.run_case(CASE, create)
    assert not result['finished'] and result['replies'] == sim.MAX_REPLIES


def test_every_student_type_has_an_instruction():
    for kind in sim.STUDENT_TYPES:
        text = sim.student_instruction({**CASE, 'type': kind})
        assert '高校生' in text and '電磁誘導' in text and '{' not in text


def test_ledger_stops_before_the_budget(tmp_path):
    path = str(tmp_path / 'ledger.jsonl')
    first = sim.Ledger(path, 0.03)
    assert first.reserve() and first.reserve() and not first.reserve()      # 進行中の分も数える
    first.record('a', 0.01)
    first.record('b', 0.012)
    assert not sim.Ledger(path, 0.03).reserve()                            # 次に流すときも、前の分を足す
    assert sim.Ledger(path, 0.05).reserve()
    assert [json.loads(line)['label'] for line in open(path, encoding='utf-8')] == ['a', 'b']
