# -*- coding: utf-8 -*-
"""アプリ全体で共有するものの窓口。中身は役割ごとのファイルにあり、ここでまとめて読み込む。

  settings.py       設定（環境変数・公開の範囲・先生コード・科目・Stripe のキー）
  dates.py          日付・時刻（日本時間）
  db_schema.py      DBの用意（テーブル・列・インデックス・RLS・デフォルト組織）
  ai_clients.py     AIの呼び出し（クライアント・モデルの順番・呼び出しの記録）
  metrics.py        利用状況の計測と集計
  students_csv.py   生徒一覧の CSV
  account_data.py   アカウント削除
  lives.py          無料プランのライフ制
  conversations.py  会話の状態・復元・学習のきろく・分析結果の保存

Flaskのルート定義は持たない。blueprints/ 配下の各Blueprintと app.py は、今までどおり core を import して使う。
読み込む順番には意味がある: 設定の確認 → DBの用意 → AIのクライアント。
"""
import ai_config  # noqa: F401
import llm  # noqa: F401
from db import get_db  # noqa: F401
from settings import (  # noqa: E402,F401
    AI_PROVIDER, ALLOW_MINORS, BILLING_ENABLED, DEFAULT_TEACHER_CODE, TEACHER_CODE, is_production,
    teacher_signup_enabled, _EMAIL_RE, looks_like_email, SUBJECTS, REVIEW_INTERVALS, SECURITY_QUESTIONS,
    STRIPE_PRICE_ID, STRIPE_WEBHOOK_SECRET,
)
from settings import stripe  # noqa: E402,F401
from dates import (  # noqa: E402,F401
    JST, today_jst, today_jst_str, _as_utc_datetime, to_jst_date, to_jst_str, _as_utc,
)
from db_schema import (  # noqa: E402,F401
    init_db, enable_rls, INDEXES, ensure_default_school, default_school_id,
)

init_db()

from ai_clients import (  # noqa: E402,F401
    client, GEMINI_MODELS, PROVIDER_MODELS, _groq_api_key, groq_client, model_chain, ALL_MODELS,
    vision_models, create_chat, PROVIDER_NAMES, log_api_call, recent_credit_errors, generate_once, _ai_logger,
)
from metrics import (  # noqa: E402,F401
    EVENT_TYPES, LP_CTA_PLACES, compute_lp_metrics, compute_ai_costs, compute_testers, log_event,
    NOBODY_SCHOOL_ID, school_condition, IN_PROGRESS_HOURS, compute_usage_metrics, STUMBLE_MAP_LIMIT,
    compute_stumble_map,
)
from students_csv import (  # noqa: E402,F401
    CSV_FORMULA_PREFIXES, csv_safe, build_students_csv_rows,
)
from lives import (  # noqa: E402,F401
    MAX_LIVES, LIFE_RECOVERY_HOURS, _lives_anchor, _recover_lives, _lives_lock, check_and_consume_life,
    refund_life, get_lives_status,
)
from conversations import (  # noqa: E402,F401
    chat_sessions, get_last_feyn_message, restore_chat_session, HISTORY_PAGE_SIZE, _CONV_KEY_SQL,
    get_history_page, get_history_messages, save_analysis,
)
from account_data import (  # noqa: E402,F401
    USER_DATA_TABLES, delete_user_data,
)
