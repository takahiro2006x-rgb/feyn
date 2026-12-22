# -*- coding: utf-8 -*-
"""アプリの設定: 環境変数の読み込み・公開の範囲・先生コード・科目の一覧・Stripe のキー。

ほかのファイルからは core を通して使う（core.py がまとめて読み込む）。
"""
import os
import re

from dotenv import load_dotenv

import ai_config
import curriculum

load_dotenv()

# --- 使うAIの提供元と、公開の範囲（どちらも ai_config.py）。組み合わせが間違っていたら、ここで起動を止める ---
# AI_PROVIDER: gemini（初期値）/ anthropic / openai
# ALLOW_MINORS: 18歳未満が使えるか（初期値 false）。gemini と一緒に true にはできない
# BILLING_ENABLED: 有料プランの案内・申し込みを出すか（初期値 false）
AI_PROVIDER = ai_config.provider()
ALLOW_MINORS = ai_config.allow_minors()
BILLING_ENABLED = ai_config.billing_enabled()
ai_config.check_settings(AI_PROVIDER, ALLOW_MINORS)
ai_config.log_rejected_models(AI_PROVIDER)   # AI_MODELS_<提供元> に、ほかの提供元のモデル名があれば知らせる（使わない）

DEFAULT_TEACHER_CODE = 'FEYN_TEACHER_2024'
TEACHER_CODE = os.environ.get('TEACHER_CODE') or DEFAULT_TEACHER_CODE


def is_production():
    """Renderで動いているか（RenderはRENDER=trueを自動で設定する）"""
    return bool(os.environ.get('RENDER'))


def teacher_signup_enabled():
    """先生アカウントの新規登録を受け付けてよいか。
    先生コードの既定値はGitHubに公開されているので、本番で既定値のままだと誰でも先生になれて
    全生徒の会話やメールアドレスを見られてしまう。本番では独自の値が設定されているときだけ受け付ける"""
    return not is_production() or TEACHER_CODE != DEFAULT_TEACHER_CODE


# 「aiue@okaki」のようにドメインにドットが無いものは、Stripeなど外部サービスに拒否される
_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$')


def looks_like_email(value):
    return bool(value and _EMAIL_RE.match(value))


# 科目の一覧は curriculum.py の1か所にある（中学・高校・大学の全部）
SUBJECTS = curriculum.SUBJECTS

# 忘却曲線ベースの復習間隔（日）。復習に成功するたびに次の間隔へ進む
REVIEW_INTERVALS = [1, 3, 7, 14, 30]
SECURITY_QUESTIONS = [
    '小学校の名前は？',
    '初めて飼ったペットの名前は？',
    '好きな食べ物は？',
    '生まれた市区町村は？',
    '母親の旧姓は？',
]

# --- Stripe（課金） ---
import stripe  # noqa: E402
stripe.api_key = os.environ.get('STRIPE_SECRET_KEY')
STRIPE_PRICE_ID       = os.environ.get('STRIPE_PRICE_ID')
STRIPE_WEBHOOK_SECRET = os.environ.get('STRIPE_WEBHOOK_SECRET')
