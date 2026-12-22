# -*- coding: utf-8 -*-
"""AIの呼び出し: クライアント、使うモデルの順番、呼び出しの記録、1回だけの応答。

ほかのファイルからは core を通して使う（core.py がまとめて読み込む）。
"""
import logging
import os
from datetime import datetime, timedelta, timezone

import ai_config
import llm
from dates import JST, _as_utc
from db import get_db
from settings import AI_PROVIDER

_ai_logger = logging.getLogger('feyn.ai')


# --- Gemini クライアント ---
from google import genai  # noqa: E402

client = genai.Client(api_key=os.environ.get('GEMINI_API_KEY'))

# 無料枠の利用上限（429）はモデルごとに別カウントのため、
# 上限に達したら次のモデルへ自動で切り替える。
# gemini-2.0-flash / 2.0-flash-lite は提供終了日（最短 2026-06-01）を過ぎたので外した。
# 提供終了の予定は https://ai.google.dev/gemini-api/docs/deprecations で確認できる
# 並びは ai_config.DEFAULT_MODELS['gemini']（AI_MODELS_GEMINI で差し替えられる）
GEMINI_MODELS = ai_config.models_for('gemini')

# --- 使うAIの提供元（環境変数 AI_PROVIDER: gemini / anthropic / openai。初期値は gemini） ---
# 提供元ごとのモデルの並びは ai_config.py（AI_MODELS_<提供元> で差し替えられる）
PROVIDER_MODELS = GEMINI_MODELS if AI_PROVIDER == 'gemini' else ai_config.models_for(AI_PROVIDER)

# --- Groq クライアント（任意。GROQ_API_KEY未設定なら使わない） ---
# Groq は AI_PROVIDER=gemini のときだけ、最後の予備として使う。
# Anthropic・OpenAI に切り替えたとき（未成年に公開するとき）は使わない（未成年向けの条件がはっきりしないため）。
# そのときの切り替えは、同じ提供元のモデルの間だけで行う
_groq_api_key = os.environ.get('GROQ_API_KEY')
groq_client = None
if _groq_api_key and AI_PROVIDER == 'gemini':
    import groq
    groq_client = groq.Groq(api_key=_groq_api_key)


def model_chain(provider_name, groq_available):
    """使う順のモデルの一覧。Groq を足すのは gemini のときだけ（同じ提供元の中で切り替える）"""
    models = GEMINI_MODELS if provider_name == 'gemini' else ai_config.models_for(provider_name)
    if provider_name == 'gemini' and groq_available:
        models = models + llm.GROQ_MODELS
    return list(models)


# 使う順のモデルの一覧（全部の会話・ヒント・答え・分析で、この順に試す）
ALL_MODELS = model_chain(AI_PROVIDER, groq_client is not None)


def vision_models():
    """写真モードで使えるモデル（画像を読めない Groq は除く）"""
    return [m for m in ALL_MODELS if m not in llm.GROQ_MODELS]


def create_chat(model, instruction, history=None):
    return llm.create_chat(client, groq_client, model, instruction, history=history)


PROVIDER_NAMES = {'anthropic': 'Anthropic', 'openai': 'OpenAI', 'gemini': 'Google（Gemini）', 'groq': 'Groq'}


def log_api_call(model, endpoint, success, usage=None, conv_id=None, error=None):
    """AIの呼び出しを1回記録する（成否・提供元・入力と出力のトークン数・どの会話か）。
    運営の画面で、使用量と提供元ごとの概算の費用を見るために使う。usage は (入力, 出力)。
    error（失敗したときの例外）を渡すと、エラーの種類も記録する。クレジット切れはログにも分かる形で出す"""
    # usage は (入力, 出力) か、Claude なら (入力, 出力, キャッシュの書き込み, キャッシュの読み込み)
    input_tokens, output_tokens, cache_write, cache_read = (list(usage or ()) + [None] * 4)[:4]
    provider = ai_config.provider_of_model(model)
    error_kind = llm.classify_error(error) if (error is not None and not success) else None
    if error_kind == llm.ERROR_CREDIT:
        _ai_logger.error('%s のクレジット切れ（残高不足）: model=%s endpoint=%s。コンソールで残高を確かめ、クレジットを買い足してください',
                         PROVIDER_NAMES.get(provider, provider), model, endpoint)
    try:
        with get_db() as conn:
            conn.execute(
                'INSERT INTO api_calls (model, endpoint, success, provider, input_tokens, output_tokens, conv_id, error_kind, '
                'cache_write_tokens, cache_read_tokens) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (model, endpoint, 1 if success else 0, provider,
                 input_tokens, output_tokens, conv_id, error_kind, cache_write, cache_read)
            )
            conn.commit()
    except Exception:
        pass  # 記録の失敗が本来の処理を止めないようにする


def recent_credit_errors(hours=24):
    """直近 hours 時間のクレジット切れのエラー（運営の画面の知らせ用）。{'count', 'last_at', 'providers'}"""
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    with get_db() as conn:
        rows = conn.execute(
            "SELECT provider, created_at FROM api_calls WHERE error_kind = ? ORDER BY id DESC LIMIT 500",
            (llm.ERROR_CREDIT,)
        ).fetchall()
    recent = [r for r in rows if _as_utc(r['created_at']) and _as_utc(r['created_at']) >= since]
    return {
        'count': len(recent),
        'last_at': _as_utc(recent[0]['created_at']).astimezone(JST).isoformat() if recent else None,  # 日本時間
        'providers': sorted({PROVIDER_NAMES.get(r['provider'], r['provider']) for r in recent}),
        'hours': hours,
    }


def generate_once(instruction, message, endpoint_name, conv_id=None):
    """ヒント・答え表示など、1回だけの単発応答をフォールバックチェーンで取得する
    （メインの対話セッションの履歴には残さない）"""
    for model in ALL_MODELS:
        try:
            chat = create_chat(model, instruction)
            response = chat.send_message(message)
            log_api_call(model, endpoint_name, True, usage=llm.usage_of(response), conv_id=conv_id)
            return response.text or ''
        except Exception as e:
            log_api_call(model, endpoint_name, False, conv_id=conv_id, error=e)
            if llm.classify_error(e) in llm.RETRYABLE_ON_NEXT_MODEL:
                continue
            break
    return None
