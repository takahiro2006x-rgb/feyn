# -*- coding: utf-8 -*-
"""AIの提供元の切り替え（Gemini / Anthropic / OpenAI）のテスト。外部のAPIは呼ばない（偽のクライアント）。

- 設定（AI_PROVIDER・モデルの並び・料金）
- Anthropic・OpenAI で、会話・ヒント・答え・会話後の分析（JSON）・写真モード・テーマ指定モードが同じように動く
- 予備の切り替えは同じ提供元の中だけ（Groq に流れない）
- トークン数が api_calls に記録される
"""
import json
from types import SimpleNamespace

import pytest

import ai_config
import core
import gap_analyzer
import llm
import llm_anthropic
import llm_openai

# conftest の app フィクスチャが偽物に置き換える前の、本物の関数
REAL_CREATE_CHAT = llm.create_chat
REAL_ANALYZE = gap_analyzer.analyze_session

ANALYSIS = {
    'topic': '運動量保存則', 'understanding_score': 62, 'summary': '概ね説明できている',
    'gaps': [{'gap_type': 'vague', 'description': '外力の扱いがあいまい', 'evidence': 'なんとなく',
              'suggested_question': '外力がはたらくとどうなる？'}],
}


class _Status(Exception):
    def __init__(self, status_code, message='error'):
        super().__init__(message)
        self.status_code = status_code


# ---------- 偽のクライアント ----------

class FakeAnthropic:
    """client.messages.create(...) を記録し、決まった返事を返す"""

    def __init__(self, reply='ねえ、なんでそうなるの？', fail_models=(), refuse=False):
        self.calls = []
        self.reply = reply
        self.fail_models = set(fail_models)
        self.refuse = refuse
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        if kw['model'] in self.fail_models:
            raise _Status(529, 'overloaded_error')
        is_json = 'format' in (kw.get('output_config') or {})
        text = json.dumps(ANALYSIS, ensure_ascii=False) if is_json else self.reply
        return SimpleNamespace(
            stop_reason='refusal' if self.refuse else 'end_turn',
            content=[SimpleNamespace(type='thinking', thinking=''), SimpleNamespace(type='text', text=text)],
            usage=SimpleNamespace(input_tokens=1200, output_tokens=80),
        )


class FakeOpenAI:
    def __init__(self, reply='ねえ、なんでそうなるの？', fail_models=(), refuse=False):
        self.calls = []
        self.reply = reply
        self.fail_models = set(fail_models)
        self.refuse = refuse
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        if kw['model'] in self.fail_models:
            raise _Status(503, 'UNAVAILABLE')
        is_json = 'response_format' in kw
        text = json.dumps(ANALYSIS, ensure_ascii=False) if is_json else self.reply
        message = SimpleNamespace(content=None if self.refuse else text, refusal='no' if self.refuse else None)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)],
                               usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=60))


@pytest.fixture
def use_provider(monkeypatch, app):
    """AI_PROVIDER を切り替えたのと同じ状態にする（会話・分析は本物の振り分けを通す）"""
    def setup(name, fake):
        monkeypatch.setattr(core, 'AI_PROVIDER', name)
        monkeypatch.setattr(core, 'PROVIDER_MODELS', ai_config.models_for(name))
        monkeypatch.setattr(core, 'ALL_MODELS', core.model_chain(name, groq_available=True))
        monkeypatch.setattr(llm, 'create_chat', REAL_CREATE_CHAT)
        monkeypatch.setattr(gap_analyzer, 'analyze_session', REAL_ANALYZE)
        module = llm_anthropic if name == 'anthropic' else llm_openai
        monkeypatch.setattr(module, 'get_client', lambda: fake)
        return fake
    return setup


def _start(client, **body):
    return client.post('/api/start', json={'subject': '物理', 'difficulty': '大学受験', **body})


def _api_calls():
    with core.get_db() as conn:
        return [dict(r) for r in conn.execute(
            'SELECT model, endpoint, success, provider, input_tokens, output_tokens, conv_id FROM api_calls ORDER BY id')]


# ---------- 設定 ----------

def test_provider_defaults_to_gemini_and_rejects_unknown_values():
    assert ai_config.provider({}) == 'gemini'
    assert ai_config.provider({'AI_PROVIDER': ' Anthropic '}) == 'anthropic'
    assert ai_config.provider({'AI_PROVIDER': 'openai'}) == 'openai'
    with pytest.raises(ai_config.ConfigError):
        ai_config.provider({'AI_PROVIDER': 'claude'})


def test_model_lists_put_the_cheap_fast_model_first_and_can_be_overridden():
    assert ai_config.models_for('anthropic', {})[0] == 'claude-haiku-5-5'
    assert ai_config.models_for('openai', {})[0] == 'gpt-6-luna'
    assert ai_config.models_for('gemini', {})[0] == 'gemini-2.5-flash'
    env = {'AI_MODELS_ANTHROPIC': 'claude-sonnet-5-5, claude-haiku-5-5'}
    assert ai_config.models_for('anthropic', env) == ['claude-sonnet-5-5', 'claude-haiku-5-5']


def test_groq_is_a_backup_only_for_gemini():
    assert core.model_chain('gemini', True)[-1] in llm.GROQ_MODELS
    for name in ('anthropic', 'openai'):
        chain = core.model_chain(name, True)
        assert chain == ai_config.models_for(name)
        assert not set(chain) & set(llm.GROQ_MODELS)


@pytest.mark.parametrize('model, provider', [
    ('claude-haiku-5-5', 'anthropic'), ('gpt-6-luna', 'openai'), ('gemini-2.5-flash', 'gemini'),
    ('llama-3.3-70b-versatile', 'groq'), ('mystery', 'unknown'),
])
def test_provider_of_model(model, provider):
    assert ai_config.provider_of_model(model) == provider


def test_cost_estimate_in_yen():
    # Haiku 5.5: $0.10 / $0.50 per 1M → 12,000 in + 1,500 out = $0.00195 → 0.2925円（1ドル150円）
    assert ai_config.estimate_cost_yen('claude-haiku-5-5', 12000, 1500, {}) == pytest.approx(0.2925)
    assert ai_config.estimate_cost_yen('llama-3.3-70b-versatile', 1000, 1000, {}) is None


def test_json_schema_conversion_is_strict():
    schema = llm.to_json_schema(gap_analyzer.ANALYSIS_SCHEMA)
    assert schema['type'] == 'object' and schema['additionalProperties'] is False
    assert set(schema['required']) == {'topic', 'understanding_score', 'summary', 'gaps'}
    item = schema['properties']['gaps']['items']
    assert item['additionalProperties'] is False and 'evidence' in item['required']
    assert item['properties']['gap_type']['enum'] == list(gap_analyzer.GAP_TYPES)


def test_overloaded_529_moves_to_the_next_model():
    assert llm.classify_error(_Status(529, 'overloaded_error')) == llm.ERROR_OVERLOADED


def test_gemini_usage_counts_thinking_as_output():
    resp = SimpleNamespace(usage_metadata=SimpleNamespace(
        prompt_token_count=100, candidates_token_count=20, thoughts_token_count=5))
    assert llm.gemini_usage(resp) == (100, 25)
    assert llm.usage_of(SimpleNamespace(text='x')) == (None, None)


# ---------- 会話の流れ（提供元ごと） ----------

FAKES = {'anthropic': FakeAnthropic, 'openai': FakeOpenAI}


def _instruction_of(name, call):
    if name == 'anthropic':
        system = call['system']
        # プロンプトキャッシュの印を付けたブロックの形（[{type: text, text: ..., cache_control: ...}]）でも読む
        if isinstance(system, list):
            return ''.join(block.get('text', '') for block in system)
        return system
    return call['messages'][0]['content'] if call['messages'][0]['role'] == 'system' else ''


@pytest.mark.parametrize('name', ['anthropic', 'openai'])
def test_full_conversation_hint_answer_and_analysis(student_client, use_provider, monkeypatch, name):
    fake = use_provider(name, FAKES[name]())
    resp = _start(student_client)
    assert resp.status_code == 200 and resp.get_json()['reply'] == 'ねえ、なんでそうなるの？'
    key = resp.get_json()['session_key']
    first = fake.calls[0]
    assert first['model'] == ai_config.models_for(name)[0]
    assert '物理を教わる生徒役' in _instruction_of(name, first)
    if name == 'anthropic':
        assert first['output_config'] == {'effort': 'low'} and 'temperature' not in first
    else:
        assert first['reasoning_effort'] == 'low'

    assert student_client.post('/api/chat', json={'message': '外から力がはたらかないから', 'session_key': key}).status_code == 200
    second = fake.calls[-1]
    roles = [m['role'] for m in second['messages'] if m['role'] != 'system']
    assert roles == ['user', 'assistant', 'user']          # それまでの会話を全部送る

    assert student_client.post('/api/hint', json={'session_key': key}).get_json()['hint']
    assert student_client.post('/api/reveal', json={'session_key': key}).get_json()['answer']

    fake.reply = 'なるほど、納得！【会話終了】'
    student_client.post('/api/chat', json={'message': 'だから全体で見ると保存される', 'session_key': key})
    done = student_client.post('/api/complete', json={'session_key': key}).get_json()
    assert done['analysis']['topic'] == '運動量保存則'
    json_call = fake.calls[-1]
    if name == 'anthropic':
        assert json_call['output_config']['format']['type'] == 'json_schema'
    else:
        assert json_call['response_format']['json_schema']['strict'] is True

    rows = _api_calls()
    assert {r['endpoint'] for r in rows} == {'start', 'chat', 'hint', 'reveal', 'analysis'}
    assert all(r['provider'] == name and r['input_tokens'] and r['output_tokens'] for r in rows)
    assert len({r['conv_id'] for r in rows}) == 1 and rows[0]['conv_id']


@pytest.mark.parametrize('name', ['anthropic', 'openai'])
def test_photo_mode_sends_the_image(student_client, use_provider, name):
    import base64
    fake = use_provider(name, FAKES[name]())
    png = base64.b64encode(b'\x89PNG fake').decode()
    assert _start(student_client, photo=png, photo_mime='image/png').status_code == 200
    content = fake.calls[0]['messages'][-1]['content']
    if name == 'anthropic':
        assert content[0]['type'] == 'image' and content[0]['source']['media_type'] == 'image/png'
    else:
        assert content[1]['type'] == 'image_url' and content[1]['image_url']['url'].startswith('data:image/png;base64,')


@pytest.mark.parametrize('name', ['anthropic', 'openai'])
def test_heic_photos_are_refused_for_claude_and_openai(student_client, use_provider, name):
    fake = use_provider(name, FAKES[name]())
    resp = _start(student_client, photo='aGVsbG8=', photo_mime='image/heic')
    assert resp.status_code == 400 and 'HEIC' in resp.get_json()['error']
    assert fake.calls == []


@pytest.mark.parametrize('name', ['anthropic', 'openai'])
def test_topic_mode_works(student_client, use_provider, name):
    fake = use_provider(name, FAKES[name]())
    assert _start(student_client, topic='三平方の定理').status_code == 200
    assert '「三平方の定理」を説明できるようになりたい' in _instruction_of(name, fake.calls[0])


@pytest.mark.parametrize('name', ['anthropic', 'openai'])
def test_fallback_stays_inside_the_same_provider(student_client, use_provider, monkeypatch, name):
    first, second = ai_config.models_for(name)[:2]
    fake = use_provider(name, FAKES[name](fail_models={first}))
    monkeypatch.setattr(core, 'groq_client', object())     # Groq のキーがあっても使わない
    resp = _start(student_client)
    assert resp.status_code == 200
    assert [c['model'] for c in fake.calls] == [first, second]
    assert not any(c['model'] in llm.GROQ_MODELS for c in fake.calls)


@pytest.mark.parametrize('name', ['anthropic', 'openai'])
def test_refusals_become_a_gentle_reply(student_client, use_provider, name):
    use_provider(name, FAKES[name](refuse=True))
    reply = _start(student_client).get_json()['reply']
    assert '勉強の話に戻ろう' in reply


def test_other_providers_model_names_are_not_used(caplog):
    """AI_MODELS_ANTHROPIC にまちがえて gemini などのモデル名を入れても、そのモデルには送らない"""
    import logging
    env = {'AI_MODELS_ANTHROPIC': 'gemini-2.5-flash, claude-sonnet-5-5, llama-3.3-70b'}
    assert ai_config.models_for('anthropic', env) == ['claude-sonnet-5-5']
    assert ai_config.rejected_models('anthropic', env) == ['gemini-2.5-flash', 'llama-3.3-70b']
    with caplog.at_level(logging.WARNING, logger='feyn'):
        message = ai_config.log_rejected_models('anthropic', env)
    assert 'gemini-2.5-flash' in caplog.text and 'AI_MODELS_ANTHROPIC' in message
    # 全部ちがう提供元なら、既定の並びに戻す
    env = {'AI_MODELS_ANTHROPIC': 'gpt-6-luna'}
    assert ai_config.models_for('anthropic', env) == ai_config.DEFAULT_MODELS['anthropic']
    # 正しい設定なら何も言わない
    assert ai_config.log_rejected_models('anthropic', {'AI_MODELS_ANTHROPIC': 'claude-haiku-5-5'}) is None
    assert ai_config.rejected_models('openai', {}) == []
