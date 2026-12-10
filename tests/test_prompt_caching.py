# -*- coding: utf-8 -*-
"""Claude のプロンプトキャッシュ: システムプロンプトに cache_control を付けて送り、キャッシュの分の費用も正しく数える"""
from types import SimpleNamespace

import pytest

import ai_config
import core
import llm_anthropic
import tutoring


class FakeMessages:
    def __init__(self, usage):
        self.calls = []
        self.usage = usage

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(stop_reason='end_turn', usage=self.usage,
                               content=[SimpleNamespace(type='text', text='なるほど、それってどういうこと？')])


def _usage(input_tokens=100, output_tokens=20, write=0, read=0):
    return SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens,
                           cache_creation_input_tokens=write, cache_read_input_tokens=read)


def test_system_prompt_is_sent_with_cache_control_and_unchanged():
    instruction = tutoring.build_instruction('物理', '大学受験', 'けんた', unit='力学')
    messages = FakeMessages(_usage())
    chat = llm_anthropic.AnthropicChatSession(SimpleNamespace(messages=messages), 'claude-haiku-5-5', instruction)
    chat.send_message('運動方程式について説明するね')
    chat.send_message('力は質量かける加速度だよ')
    for call in messages.calls:
        system = call['system']
        assert system == [{'type': 'text', 'text': instruction, 'cache_control': {'type': 'ephemeral'}}]
    # 会話の中身（messages）には印を付けない。2回目は1回目の会話をそのまま含む
    second = messages.calls[1]['messages']
    assert [m['role'] for m in second] == ['user', 'assistant', 'user']
    assert second[0]['content'] == '運動方程式について説明するね'
    assert all('cache_control' not in str(m) for m in second)


def test_usage_includes_cache_tokens():
    response = SimpleNamespace(usage=_usage(input_tokens=30, output_tokens=40, write=1500, read=0))
    assert llm_anthropic.usage_of(response) == (30, 40, 1500, 0)
    # 古いライブラリなどでキャッシュの項目が無いときは 0
    response = SimpleNamespace(usage=SimpleNamespace(input_tokens=30, output_tokens=40))
    assert llm_anthropic.usage_of(response) == (30, 40, 0, 0)


def test_cache_pricing():
    yen = ai_config.yen_per_usd({})
    # Haiku 5.5: 入力 $0.10 / 出力 $0.50（100万トークンあたり）。書き込み 1.25倍、読み込み 0.1倍
    cost = ai_config.estimate_cost_yen('claude-haiku-5-5', 1_000_000, 0, environ={},
                                       cache_write_tokens=1_000_000, cache_read_tokens=1_000_000)
    assert cost == pytest.approx((0.10 + 0.125 + 0.01) * yen)
    # Sonnet 5.5 の読み込みは 0.05倍
    cost = ai_config.estimate_cost_yen('claude-sonnet-5-5', 0, 0, environ={}, cache_read_tokens=1_000_000)
    assert cost == pytest.approx(2.00 * 0.05 * yen)
    # キャッシュを渡さなければ今までと同じ
    assert ai_config.estimate_cost_yen('claude-haiku-5-5', 1_000_000, 1_000_000, environ={}) == pytest.approx(0.60 * yen)


def test_operator_costs_count_cache_tokens(app):
    core.log_api_call('claude-haiku-5-5', 'chat', True, usage=(100, 50, 2000, 0), conv_id='c1')
    core.log_api_call('claude-haiku-5-5', 'chat', True, usage=(120, 60, 0, 2000), conv_id='c1')
    data = core.compute_ai_costs(days=30)
    anthropic = next(p for p in data['providers'] if p['provider'] == 'anthropic')
    # 入力トークンは、キャッシュの書き込み・読み込みも含めた全部
    assert anthropic['input_tokens'] == 100 + 2000 + 120 + 2000
    assert anthropic['cache_read_tokens'] == 2000
    expected = ai_config.estimate_cost_yen('claude-haiku-5-5', 220, 110, cache_write_tokens=2000, cache_read_tokens=2000)
    assert anthropic['cost_yen'] == pytest.approx(round(expected, 2))
    assert anthropic['cost_per_conversation_yen'] == pytest.approx(round(expected, 2))


def test_two_value_usage_still_works(app):
    """Gemini・OpenAI は今までどおり (入力, 出力) の2つ"""
    core.log_api_call('gemini-2.5-flash', 'chat', True, usage=(1000, 100), conv_id='g1')
    with core.get_db() as conn:
        row = conn.execute('SELECT input_tokens, output_tokens, cache_write_tokens, cache_read_tokens FROM api_calls').fetchone()
    assert (row['input_tokens'], row['output_tokens'], row['cache_write_tokens'], row['cache_read_tokens']) == (1000, 100, None, None)
