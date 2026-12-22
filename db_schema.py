# -*- coding: utf-8 -*-
"""DBの用意: テーブル・列・インデックスの作成、RLS、デフォルト組織。

ほかのファイルからは core を通して使う（core.py がまとめて読み込む）。
"""
import logging

import db
from db import get_db


def init_db():
    pk = db.PK
    with get_db() as conn:
        # 1. まず全テーブルを作成する（ALTER TABLEより先に必ず存在させる）
        conn.execute(f'''
            CREATE TABLE IF NOT EXISTS users (
                id {pk},
                email TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'student',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        conn.execute(f'''
            CREATE TABLE IF NOT EXISTS conversation_logs (
                id {pk},
                user_id INTEGER NOT NULL,
                subject TEXT NOT NULL,
                difficulty TEXT NOT NULL,
                role TEXT NOT NULL,
                message TEXT NOT NULL,
                session_date TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        conn.execute(f'''
            CREATE TABLE IF NOT EXISTS session_logs (
                id {pk},
                user_id INTEGER NOT NULL,
                subject TEXT NOT NULL,
                difficulty TEXT NOT NULL,
                completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        conn.execute(f'''
            CREATE TABLE IF NOT EXISTS knowledge_gaps (
                id {pk},
                user_id INTEGER NOT NULL,
                subject TEXT NOT NULL,
                topic TEXT NOT NULL,
                gap_type TEXT NOT NULL,
                description TEXT NOT NULL,
                evidence TEXT,
                suggested_question TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                session_date TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                resolved_at TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        conn.execute(f'''
            CREATE TABLE IF NOT EXISTS topic_progress (
                id {pk},
                user_id INTEGER NOT NULL,
                subject TEXT NOT NULL,
                topic TEXT NOT NULL,
                understanding INTEGER NOT NULL DEFAULT 0,
                sessions_count INTEGER NOT NULL DEFAULT 0,
                last_studied TEXT,
                UNIQUE(user_id, subject, topic),
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        # Gemini無料枠の使用量を先生ダッシュボードで確認できるようにするための記録
        conn.execute(f'''
            CREATE TABLE IF NOT EXISTS api_calls (
                id {pk},
                model TEXT NOT NULL,
                endpoint TEXT NOT NULL,
                success INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        # 先生が生徒に出す課題（科目・単元を指定して出題する）
        conn.execute(f'''
            CREATE TABLE IF NOT EXISTS assignments (
                id {pk},
                teacher_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                subject TEXT NOT NULL,
                unit TEXT,
                status TEXT NOT NULL DEFAULT 'open',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                completed_at TIMESTAMP,
                FOREIGN KEY (teacher_id) REFERENCES users(id),
                FOREIGN KEY (student_id) REFERENCES users(id)
            )
        ''')
        # クラス分け（塾・組織）の下地。招待コードで先生・生徒を束ねる想定だが、
        # 実際に複数の先生が使うようになるまでは全員を1つのデフォルト組織に入れておく
        conn.execute(f'''
            CREATE TABLE IF NOT EXISTS schools (
                id {pk},
                name TEXT NOT NULL,
                join_code TEXT NOT NULL UNIQUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # 利用状況の計測（会話の開始・完了・何往復目で離脱したか・有料化など）。
        # 会話本文・名前・メールなど、個人を特定できる内容は入れない（log_event を参照）
        conn.execute(f'''
            CREATE TABLE IF NOT EXISTS events (
                id {pk},
                event_type TEXT NOT NULL,
                user_id INTEGER,
                conv_id TEXT,
                subject TEXT,
                mode TEXT,
                turn INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # 運営アカウントが生徒のデータを見た記録（いつ・誰が・どの生徒の・何を）。会話の本文は入れない。
        # 生徒がアカウントを削除しても、監査のための記録として残す（番号だけで、名前・メールは持たない）
        conn.execute(f'''
            CREATE TABLE IF NOT EXISTS operator_access_logs (
                id {pk},
                operator_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                student_id INTEGER,
                school_id INTEGER,
                target TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # 見守り: AIの安全のルールが働いた会話（要確認）。種類・日時・生徒・会話の識別子だけで、本文は入れない（safety.py）
        conn.execute(f'''
            CREATE TABLE IF NOT EXISTS safety_flags (
                id {pk},
                user_id INTEGER NOT NULL,
                conv_id TEXT,
                kind TEXT NOT NULL,
                endpoint TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                reviewed_at TIMESTAMP,
                reviewed_by INTEGER
            )
        ''')

        # 2. 全テーブルが存在する状態で、あとから追加したカラムをマイグレーションする
        db.add_column_if_missing(conn, 'users', "role TEXT NOT NULL DEFAULT 'student'")
        db.add_column_if_missing(conn, 'users', 'security_question TEXT')
        db.add_column_if_missing(conn, 'users', 'security_answer_hash TEXT')
        db.add_column_if_missing(conn, 'knowledge_gaps', 'review_count INTEGER NOT NULL DEFAULT 0')
        db.add_column_if_missing(conn, 'knowledge_gaps', 'next_review TEXT')
        db.add_column_if_missing(conn, 'users', 'last_login TIMESTAMP')
        # 利用規約・プライバシーポリシーに同意した日時と版（2026-12-11 から。それより前の登録は NULL）
        db.add_column_if_missing(conn, 'users', 'terms_agreed_at TIMESTAMP')
        db.add_column_if_missing(conn, 'users', 'terms_version TEXT')
        db.add_column_if_missing(conn, 'users', 'school_id INTEGER')
        # 同じ科目でも「会話を始めた回」ごとに区別するための識別子（過去データはNULLのまま=日付+科目でまとめる）
        db.add_column_if_missing(conn, 'conversation_logs', 'session_id TEXT')
        db.add_column_if_missing(conn, 'session_logs', 'session_id TEXT')
        # 会話ログの見出しに単元を表示できるようにする（過去データはNULL＝単元表示なし）
        db.add_column_if_missing(conn, 'conversation_logs', 'unit TEXT')
        # どの復習・課題の会話か（会話の最初の行にだけ入れる）。サーバーが再起動しても、つながりを失わないため
        db.add_column_if_missing(conn, 'conversation_logs', 'gap_id INTEGER')
        db.add_column_if_missing(conn, 'conversation_logs', 'assignment_id INTEGER')
        # 画面が付けた発言の番号（生徒の発言と、それへの返事の両方に入れる）。通信が切れて送り直されたとき、同じ発言だと分かるように
        db.add_column_if_missing(conn, 'conversation_logs', 'message_id TEXT')
        # 会話ログの見出しに「単元」だけでなく、分析で分かった具体的なテーマも出せるようにする
        db.add_column_if_missing(conn, 'session_logs', 'topic TEXT')
        # 課金（Stripe）関連
        db.add_column_if_missing(conn, 'users', "subscription_status TEXT NOT NULL DEFAULT 'free'")
        db.add_column_if_missing(conn, 'users', 'stripe_customer_id TEXT')
        db.add_column_if_missing(conn, 'users', 'stripe_subscription_id TEXT')
        # 無料プランのライフ制（3個スタート、0になると2時間ごとに1回復）
        db.add_column_if_missing(conn, 'users', 'lives INTEGER NOT NULL DEFAULT 3')
        db.add_column_if_missing(conn, 'users', 'last_life_lost_at TIMESTAMP')
        # 初回の使い方ガイドを見終わったか（1=表示済み・不要）。DEFAULT 1なので既存ユーザーには出さず、
        # 新規登録した生徒だけsignup時に0で入れる
        db.add_column_if_missing(conn, 'users', 'onboarded INTEGER NOT NULL DEFAULT 1')
        # 解約を予約済みの有料会員が「いつまで有料か」を表示するための日付（YYYY-MM-DD。予約なしはNULL）
        db.add_column_if_missing(conn, 'users', 'subscription_cancel_at TEXT')
        # 塾・学校ごとの先生コード（生徒の参加コードは join_code）。DEFAULT 組織はNULLのまま
        db.add_column_if_missing(conn, 'schools', 'teacher_code TEXT')
        # 運営アカウントの印（先生の role とは別）。普通の登録では付かず、scripts/orgs.py で付ける
        db.add_column_if_missing(conn, 'users', 'is_operator INTEGER NOT NULL DEFAULT 0')
        # AIの呼び出しの記録に、提供元・トークン数・どの会話かを足す（運営の画面で概算の費用を出すため）。
        # 以前の記録は NULL のまま（費用の集計には入らない）
        db.add_column_if_missing(conn, 'api_calls', 'provider TEXT')
        db.add_column_if_missing(conn, 'api_calls', 'input_tokens INTEGER')
        db.add_column_if_missing(conn, 'api_calls', 'output_tokens INTEGER')
        db.add_column_if_missing(conn, 'api_calls', 'conv_id TEXT')
        # 失敗したときのエラーの種類（llm.classify_error。クレジット切れを運営の画面で知らせるため）
        db.add_column_if_missing(conn, 'api_calls', 'error_kind TEXT')
        # Claude のプロンプトキャッシュの書き込み・読み込みのトークン数（費用の計算用。input_tokens には含まれない）
        db.add_column_if_missing(conn, 'api_calls', 'cache_write_tokens INTEGER')
        db.add_column_if_missing(conn, 'api_calls', 'cache_read_tokens INTEGER')
        # 未成年の確認: 生まれた年と月（日は聞かない。年齢は保存せず毎回計算する）と、保護者の同意（18歳未満のとき）。
        # 既存のユーザーは NULL のまま。次のログインのときに一度だけ聞く（minors.py）
        db.add_column_if_missing(conn, 'users', 'birth_year INTEGER')
        db.add_column_if_missing(conn, 'users', 'birth_month INTEGER')
        db.add_column_if_missing(conn, 'users', 'guardian_consent INTEGER NOT NULL DEFAULT 0')
        db.add_column_if_missing(conn, 'users', 'guardian_consent_at TIMESTAMP')
        # 今どこで何のために勉強しているか（curriculum.py の middle/high/university と exam/periodic）。まだ選んでいなければ空
        db.add_column_if_missing(conn, 'users', 'school_stage TEXT')
        db.add_column_if_missing(conn, 'users', 'study_purpose TEXT')

        # 3. よく使う検索のためのインデックス（追加のみ。IF NOT EXISTS なので何度実行しても安全）
        for index_sql in INDEXES:
            conn.execute(index_sql)

        conn.commit()

    # 4. Postgres（Supabase）のときは、public の全テーブルで RLS をオンにする（db.enable_row_level_security）。
    #    テーブル作成とは別の接続でする: 失敗しても（持ち主でないなど）、上で作ったテーブルは残し、アプリは起動する
    enable_rls()


def enable_rls():
    try:
        with get_db() as conn:
            enabled = db.enable_row_level_security(conn)
        if enabled:
            logging.getLogger('feyn').warning('RLS がオフだったテーブルで、RLS をオンにしました: %s', ', '.join(enabled))
        return enabled
    except Exception as e:
        logging.getLogger('feyn').error('RLS をオンにできませんでした（アプリは動かし続けます。'
                                        'Supabase の Security Advisor で確かめてください）: %s', e)
        return None


# よく使う検索のためのインデックス。SQLite・Postgresの両方で同じ書き方が使える
INDEXES = [
    # 会話ログ: 1つの会話の取得（session_id）・学習のきろくの一覧（user_idで絞って会話ごとにまとめる）
    'CREATE INDEX IF NOT EXISTS idx_conversation_logs_user_session ON conversation_logs (user_id, session_id)',
    # 会話ログ: session_id が無い過去データ・再起動後の復元（日付×科目で探す）
    'CREATE INDEX IF NOT EXISTS idx_conversation_logs_user_subject_date ON conversation_logs (user_id, subject, session_date)',
    # 完了記録: 連続学習日数・クリア数・完了済みかの確認
    'CREATE INDEX IF NOT EXISTS idx_session_logs_user_session ON session_logs (user_id, session_id)',
    # 苦手ノート: 本人の一覧・復習どきの件数・重複チェック
    'CREATE INDEX IF NOT EXISTS idx_knowledge_gaps_user_subject_topic ON knowledge_gaps (user_id, subject, topic)',
    # 課題: 生徒の未完了の課題・先生の提出一覧
    'CREATE INDEX IF NOT EXISTS idx_assignments_student_status ON assignments (student_id, status)',
    'CREATE INDEX IF NOT EXISTS idx_assignments_teacher_status ON assignments (teacher_id, status)',
    # 先生ダッシュボード: 組織の生徒一覧
    'CREATE INDEX IF NOT EXISTS idx_users_school_role ON users (school_id, role)',
    # 利用状況の計測: 期間での集計・本人のデータ削除
    'CREATE INDEX IF NOT EXISTS idx_events_created ON events (created_at)',
    'CREATE INDEX IF NOT EXISTS idx_events_user ON events (user_id)',
    # AIの呼び出しの記録: 期間での費用の集計
    'CREATE INDEX IF NOT EXISTS idx_api_calls_created ON api_calls (created_at)',
    # 見守り: まだ確認していない要確認の数・一覧
    'CREATE INDEX IF NOT EXISTS idx_safety_flags_reviewed ON safety_flags (reviewed_at)',
    # 先生コードは組織ごとに1つ（NULL は何個あってもよい）
    'CREATE UNIQUE INDEX IF NOT EXISTS idx_schools_teacher_code ON schools (teacher_code)',
]


def ensure_default_school():
    """デフォルト組織を用意し、まだどの組織にも属していないユーザーを入れる（既存の挙動を維持するため）"""
    with get_db() as conn:
        row = conn.execute("SELECT id FROM schools WHERE join_code = 'DEFAULT'").fetchone()
        if row is None:
            conn.execute("INSERT INTO schools (name, join_code) VALUES (?, ?)", ('デフォルト', 'DEFAULT'))
            conn.commit()
            row = conn.execute("SELECT id FROM schools WHERE join_code = 'DEFAULT'").fetchone()
        default_id = row['id']
        conn.execute('UPDATE users SET school_id = ? WHERE school_id IS NULL', (default_id,))
        conn.commit()
        return default_id


def default_school_id():
    """デフォルト組織のIDを返す。呼び出しごとに毎回確認するため、モジュール変数のキャッシュと違い
    テスト等でDBが切り替わっても古い値を参照し続ける心配がない。"""
    return ensure_default_school()
