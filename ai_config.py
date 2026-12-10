# -*- coding: utf-8 -*-
"""どのAIの提供元・モデルを使うかの設定（APIのライブラリは読み込まない）。

- 環境変数 AI_PROVIDER で提供元を選ぶ: gemini（初期値）/ anthropic / openai
- 提供元ごとのモデルの一覧（1番目から順に使い、使えなければ次へ）は DEFAULT_MODELS。
  環境変数 AI_MODELS_GEMINI / AI_MODELS_ANTHROPIC / AI_MODELS_OPENAI（カンマ区切り）で並びごと差し替えられる
- Groq（予備）は AI_PROVIDER=gemini のときだけ使う（core.py）。未成年向けの条件がはっきりしないため
- 料金（概算の費用の計算用）は PRICES_USD_PER_MTOK。為替は AI_YEN_PER_USD（初期値 150）

モデル名と料金は、各社の公式ドキュメントで 2026-12-10 に確認した:
  - Anthropic: claude-haiku-5-5（$0.10 / $0.50。入力10万トークン以下）、claude-sonnet-5-5（$2 / $10）
    https://platform.claude.com/docs/en/about-claude/pricing
  - OpenAI: gpt-6-luna（$0.10 / $0.50）、gpt-6.1-terra（$1 / $5）
    https://developers.openai.com/api/docs/models ・ https://developers.openai.com/api/docs/pricing
  - Gemini: gemini-2.5-flash（$0.30 / $2.50。2026-12-01 からは gemini-3.5-flash-lite に自動で転送）、
    gemini-2.5-flash-lite（$0.10 / $0.40） https://aistudio.google.com/docs/pricing
"""
import logging
import os

PROVIDERS = ('gemini', 'anthropic', 'openai')
DEFAULT_PROVIDER = 'gemini'

# 1番目が「安くて速い」モデル。2番目以降は、1番目が使えないとき（枠切れ・過負荷・提供終了）の予備
DEFAULT_MODELS = {
    'gemini':    ['gemini-2.5-flash', 'gemini-2.5-flash-lite'],
    'anthropic': ['claude-haiku-5-5', 'claude-sonnet-5-5'],
    'openai':    ['gpt-6-luna', 'gpt-6.1-terra'],
}

API_KEY_ENV = {
    'gemini':    'GEMINI_API_KEY',
    'anthropic': 'ANTHROPIC_API_KEY',
    'openai':    'OPENAI_API_KEY',
}

PROVIDER_LABELS = {
    'gemini':    'Google Gemini',
    'anthropic': 'Anthropic Claude',
    'openai':    'OpenAI',
    'groq':      'Groq（予備）',
}

# 100万トークンあたりの料金（米ドル）: (入力, 出力)。分からないものは入れない（費用は「不明」と表示する）
PRICES_USD_PER_MTOK = {
    'gemini-2.5-flash':      (0.30, 2.50),
    'gemini-2.5-flash-lite': (0.10, 0.40),
    'gemini-3.5-flash-lite': (0.30, 2.50),
    'claude-haiku-5-5':      (0.10, 0.50),
    'claude-sonnet-5-5':     (2.00, 10.00),
    'gpt-6-luna':            (0.10, 0.50),
    'gpt-6.1-terra':         (1.00, 5.00),
}


class ConfigError(RuntimeError):
    """AI_PROVIDER などの設定が正しくない（起動時に気づけるよう、黙って別の提供元に切り替えない）"""


def provider(environ=None):
    """使う提供元。未設定なら gemini。知らない値なら ConfigError"""
    environ = os.environ if environ is None else environ
    value = (environ.get('AI_PROVIDER') or DEFAULT_PROVIDER).strip().lower()
    if value not in PROVIDERS:
        raise ConfigError(
            f'AI_PROVIDER の値が正しくありません: {value!r}（gemini / anthropic / openai のどれか）')
    return value


def _override_models(name, environ):
    """AI_MODELS_<提供元> に書かれたモデル名（書かれていなければ空のリスト）"""
    override = (environ.get(f'AI_MODELS_{name.upper()}') or '').strip()
    return [m.strip() for m in override.split(',') if m.strip()]


def models_for(name, environ=None):
    """提供元のモデルの一覧（使う順）。AI_MODELS_<提供元> があれば、それで並びごと差し替える。
    ただし、ほかの提供元のモデル名（例: AI_MODELS_ANTHROPIC に gemini-…）は使わない。
    会話が思っていない提供元に送られないようにするため（rejected_models・log_rejected_models で知らせる）。
    使えるモデルが1つも残らなければ、既定の並びを使う"""
    environ = os.environ if environ is None else environ
    kept = [m for m in _override_models(name, environ) if provider_of_model(m) == name]
    return kept or list(DEFAULT_MODELS[name])


def rejected_models(name, environ=None):
    """AI_MODELS_<提供元> に書かれているが、その提供元のモデルではないので使わないモデル名"""
    environ = os.environ if environ is None else environ
    return [m for m in _override_models(name, environ) if provider_of_model(m) != name]


def rejected_models_message(name, environ=None):
    rejected = rejected_models(name, environ)
    if not rejected:
        return None
    return (f'AI_MODELS_{name.upper()} に、{PROVIDER_LABELS.get(name, name)} ではないモデル名があるので使いません: '
            f'{", ".join(rejected)}（会話がほかの提供元に送られないようにするため）。'
            f'使うモデル: {", ".join(models_for(name, environ))}')


def log_rejected_models(name, environ=None):
    """起動時に1回呼ぶ。使わないモデル名があればログで知らせる"""
    message = rejected_models_message(name, environ)
    if message:
        logging.getLogger('feyn').warning(message)
    return message


def provider_of_model(model):
    """モデル名から提供元を決める（llm.create_chat の振り分けと、費用の集計に使う）"""
    name = (model or '').lower()
    if name.startswith('claude'):
        return 'anthropic'
    if name.startswith(('gpt-', 'o1', 'o3', 'o4', 'chatgpt')):
        return 'openai'
    if name.startswith('gemini'):
        return 'gemini'
    if name.startswith(('llama', 'mixtral', 'gemma', 'qwen', 'deepseek')):
        return 'groq'
    return 'unknown'


def has_api_key(name, environ=None):
    environ = os.environ if environ is None else environ
    return bool((environ.get(API_KEY_ENV[name]) or '').strip())


def yen_per_usd(environ=None):
    environ = os.environ if environ is None else environ
    try:
        return float(environ.get('AI_YEN_PER_USD') or 150)
    except ValueError:
        return 150.0


# プロンプトキャッシュの料金（入力の料金に掛ける倍率。書き込みは5分のキャッシュ）。2026-12-11 に Claude API の資料で確認:
#   書き込み 1.25倍、読み込み 0.1倍（Claude Sonnet 5.5 は 0.05倍）
#   Anthropic の返事の usage では、input_tokens にキャッシュの分は含まれず、
#   cache_creation_input_tokens（書き込み）・cache_read_input_tokens（読み込み）として別に返ってくる
CACHE_WRITE_MULTIPLIER = 1.25
CACHE_READ_MULTIPLIER = {'claude-sonnet-5-5': 0.05}
DEFAULT_CACHE_READ_MULTIPLIER = 0.1


def estimate_cost_yen(model, input_tokens, output_tokens, environ=None, cache_write_tokens=0, cache_read_tokens=0):
    """トークン数から概算の費用（円）。料金の分からないモデルは None。
    input_tokens はキャッシュを使わなかった入力。キャッシュの書き込み・読み込みは別に渡す"""
    price = PRICES_USD_PER_MTOK.get(model)
    if price is None:
        return None
    read_multiplier = CACHE_READ_MULTIPLIER.get(model, DEFAULT_CACHE_READ_MULTIPLIER)
    usd = ((input_tokens or 0) * price[0]
           + (cache_write_tokens or 0) * price[0] * CACHE_WRITE_MULTIPLIER
           + (cache_read_tokens or 0) * price[0] * read_multiplier
           + (output_tokens or 0) * price[1]) / 1_000_000
    return usd * yen_per_usd(environ)


# ========================================
# 公開の範囲（テスター向けの安全装置）
# ========================================
# ALLOW_MINORS: 18歳未満が使えるか（初期値 false）。Gemini は規約上18歳未満向けに使えないので、
#   AI_PROVIDER=gemini のまま true にすると起動しない（check_settings）
# BILLING_ENABLED: 有料プランの案内・申し込みを出すか（初期値 false）。Webhook など裏の処理は動かしたまま

_TRUE = {'1', 'true', 'yes', 'on'}


def flag(name, environ=None, default=False):
    environ = os.environ if environ is None else environ
    raw = environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    return str(raw).strip().lower() in _TRUE


def allow_minors(environ=None):
    return flag('ALLOW_MINORS', environ)


def billing_enabled(environ=None):
    return flag('BILLING_ENABLED', environ)


def check_settings(provider_name, minors_allowed):
    """設定の組み合わせの間違いを、起動の時点で止める（理由をログにも出す）"""
    if minors_allowed and provider_name == 'gemini':
        message = ('ALLOW_MINORS=true と AI_PROVIDER=gemini は一緒に使えません。'
                   'Gemini は規約上、18歳未満が使うサービスで使えないためです。'
                   'AI_PROVIDER を anthropic か openai にするか、ALLOW_MINORS を false にしてください。')
        logging.getLogger('feyn').error(message)
        raise ConfigError(message)
