# -*- coding: utf-8 -*-
"""認証API（signup/login/logout/パスワードリセット/自分の情報取得）"""
from flask import Blueprint, current_app, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

import core
import curriculum
import db
import minors
import ratelimit
import schools

auth_bp = Blueprint('auth', __name__)

# 利用規約・プライバシーポリシーの版（同意した版として users.terms_version に残す。内容を大きく変えたら上げる）
TERMS_VERSION = '2026-12-11'
TERMS_REQUIRED_MESSAGE = '利用規約とプライバシーポリシーへの同意が必要です。チェックを入れてください'

GUARDIAN_REQUIRED_MESSAGE = ('18歳未満の方は、保護者の方の同意が必要です。'
                             '保護者の方と一緒に利用規約とプライバシーポリシーを読んで、チェックを入れてください')


def _truthy(value):
    return value in (True, 1, '1', 'true', 'on', 'yes')


def _birth_and_consent(data):
    """生まれた年と月・保護者の同意を確かめる。
    戻り値: (エラー応答 or None, 年, 月, 同意したか)。18歳未満で同意が無ければエラー"""
    today = core.today_jst()
    try:
        birth_year, birth_month = minors.parse_birth(data.get('birth_year'), data.get('birth_month'), today)
    except ValueError as e:
        return (jsonify({'error': str(e), 'birth_required': True}), 400), None, None, False
    consent = _truthy(data.get('guardian_consent'))
    if not minors.guardian_ok(birth_year, birth_month, consent, today):
        return (jsonify({'error': GUARDIAN_REQUIRED_MESSAGE, 'guardian_required': True}), 400), None, None, False
    # 同意を記録するのは18歳未満のときだけ（18歳以上のチェックは記録しない）
    return None, birth_year, birth_month, consent and minors.is_minor(birth_year, birth_month, today)


def _too_many_attempts(scope, account=None):
    """失敗が続いて制限中ならエラー応答を返す（問題なければNone）"""
    wait = ratelimit.check(scope, ratelimit.client_ip(), account)
    if wait:
        return jsonify({'error': ratelimit.wait_message(wait)}), 429
    return None


@auth_bp.route('/api/signup', methods=['POST'])
def signup():
    data         = request.get_json()
    email        = data.get('email', '').strip().lower()
    name         = data.get('name', '').strip()
    password     = data.get('password', '')
    teacher_code = data.get('teacher_code', '').strip()
    # 塾・学校から受け取った「参加コード」（生徒だけ。空なら DEFAULT に入る）
    join_code    = (data.get('join_code') or '').strip()

    security_question = data.get('security_question', '').strip()
    security_answer   = data.get('security_answer', '').strip().lower()

    if not email or not name or not password:
        return jsonify({'error': 'すべての項目を入力してください'}), 400
    # メールは確認用ではなくログインIDとして使うだけなので、友達に試してもらうときに本物を入れるのを
    # ためらわれないよう、わざと形のチェックを緩くしている（Stripeに渡すときだけ別途チェックする）
    if '@' not in email:
        return jsonify({'error': '正しいメールアドレスを入力してください'}), 400
    if len(name) > 20:
        return jsonify({'error': 'ニックネームは20文字以内にしてください'}), 400
    if len(password) < 8:
        return jsonify({'error': 'パスワードは8文字以上にしてください'}), 400
    # 先生コード: 塾・学校ごとのコード（scripts/orgs.py で発行）なら、その組織の先生になる。
    # 以前からある共通の TEACHER_CODE（環境変数）でも登録できるが、その先生は DEFAULT に入り、
    # 組織の先生コードを入れるまで、どの生徒も見えない
    role, school_id = 'student', None
    if teacher_code:
        # 先生コードの総当たりを防ぐため、間違いが続いたら一定時間受け付けない
        blocked = _too_many_attempts('teacher-code')
        if blocked:
            return blocked
        school = schools.find_by_teacher_code(teacher_code)
        if school:
            role, school_id = 'teacher', school['id']
        elif teacher_code == core.TEACHER_CODE:
            if not core.teacher_signup_enabled():
                # 本番でTEACHER_CODEが既定値のまま。設定漏れに気づけるようログに残す
                current_app.logger.error('TEACHER_CODE is not set (or is the public default); teacher signup is disabled')
                return jsonify({'error': '先生アカウントの登録は現在受け付けていません'}), 503
            role = 'teacher'
        else:
            ratelimit.record_failure('teacher-code', ratelimit.client_ip())
            return jsonify({'error': '先生コードが正しくありません'}), 400
    elif join_code:
        blocked = _too_many_attempts('join-code')
        if blocked:
            return blocked
        school = schools.find_by_join_code(join_code)
        if not school:
            ratelimit.record_failure('join-code', ratelimit.client_ip())
            return jsonify({'error': '参加コードが正しくありません。塾・学校から受け取ったコードを確認してください'}), 400
        school_id = school['id']
    if not security_question or security_question not in core.SECURITY_QUESTIONS:
        return jsonify({'error': '秘密の質問を選んでください'}), 400
    if not security_answer:
        return jsonify({'error': '秘密の質問の答えを入力してください'}), 400

    # 利用規約・プライバシーポリシー（米国の Render・Anthropic で処理されることを含む）への同意。生徒も先生も必要
    if data.get('agree_terms') is not True:
        return jsonify({'error': TERMS_REQUIRED_MESSAGE, 'terms_required': True}), 400

    # 生徒は、生まれた年と月を聞く（18歳未満なら保護者の同意が必要）。先生アカウントには聞かない
    birth_year = birth_month = None
    consent = False
    if role == 'student':
        # 18歳未満を受け付けていない間（ALLOW_MINORS=false）は、18歳未満の方は登録できない
        try:
            by, bm = minors.parse_birth(data.get('birth_year'), data.get('birth_month'), core.today_jst())
            if not core.ALLOW_MINORS and minors.is_minor(by, bm, core.today_jst()):
                return jsonify({'error': minors.MINORS_CLOSED_MESSAGE, 'minors_closed': True}), 403
        except ValueError:
            pass   # 入力の間違いは、下の _birth_and_consent が案内する
        error, birth_year, birth_month, consent = _birth_and_consent(data)
        if error:
            return error

    school_id = school_id or core.default_school_id()

    try:
        with core.get_db() as conn:
            conn.execute(
                'INSERT INTO users (email, name, password_hash, role, security_question, security_answer_hash, last_login, '
                'school_id, onboarded, birth_year, birth_month, guardian_consent, guardian_consent_at, '
                'terms_agreed_at, terms_version) '
                'VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?, ?, ?, ?, ?, '
                'CASE WHEN ? = 1 THEN CURRENT_TIMESTAMP ELSE NULL END, CURRENT_TIMESTAMP, ?)',
                (email, name, generate_password_hash(password), role,
                 security_question, generate_password_hash(security_answer), school_id,
                 # 使い方ガイドは生徒にだけ出す（先生は最初から表示済み扱い）
                 0 if role == 'student' else 1,
                 birth_year, birth_month, 1 if consent else 0, 1 if consent else 0, TERMS_VERSION)
            )
            conn.commit()
            user = conn.execute('SELECT id FROM users WHERE email = ?', (email,)).fetchone()
            session.permanent      = True
            session['user_id']    = user['id']
            session['user_name']  = name
            session['user_role']  = role
            session['school_id']  = school_id
        if role == 'student':
            core.log_event('signup', user['id'])
        return jsonify({'ok': True, 'name': name, 'role': role})
    except db.IntegrityError:
        return jsonify({'error': 'そのメールアドレスはすでに登録されています'}), 409


@auth_bp.route('/api/login', methods=['POST'])
def login():
    data     = request.get_json()
    email    = data.get('email', '').strip().lower()
    password = data.get('password', '')

    blocked = _too_many_attempts('login', email)
    if blocked:
        return blocked

    with core.get_db() as conn:
        user = conn.execute('SELECT * FROM users WHERE email = ?', (email,)).fetchone()

    if not user or not check_password_hash(user['password_hash'], password):
        ratelimit.record_failure('login', ratelimit.client_ip(), email)
        return jsonify({'error': 'メールアドレスまたはパスワードが違います'}), 401

    ratelimit.record_success('login', ratelimit.client_ip(), email)
    with core.get_db() as conn:
        conn.execute('UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE id = ?', (user['id'],))
        conn.commit()

    session.permanent     = True
    session['user_id']    = user['id']
    session['user_name']  = user['name']
    session['user_role']  = user['role']
    session['school_id']  = user['school_id'] or core.default_school_id()
    return jsonify({'ok': True, 'name': user['name'], 'role': user['role']})


@auth_bp.route('/api/update-name', methods=['POST'])
def update_name():
    if not session.get('user_id'):
        return jsonify({'error': 'ログインしてください'}), 401

    data = request.get_json()
    name = data.get('name', '').strip()

    if not name:
        return jsonify({'error': 'ニックネームを入力してください'}), 400
    if len(name) > 20:
        return jsonify({'error': 'ニックネームは20文字以内にしてください'}), 400

    with core.get_db() as conn:
        conn.execute('UPDATE users SET name = ? WHERE id = ?', (name, session['user_id']))
        conn.commit()
    session['user_name'] = name
    return jsonify({'ok': True})


@auth_bp.route('/api/set-security-question', methods=['POST'])
def set_security_question():
    if not session.get('user_id'):
        return jsonify({'error': 'ログインしてください'}), 401

    data              = request.get_json()
    security_question = data.get('security_question', '').strip()
    security_answer   = data.get('security_answer', '').strip().lower()

    if not security_question or security_question not in core.SECURITY_QUESTIONS:
        return jsonify({'error': '秘密の質問を選んでください'}), 400
    if not security_answer:
        return jsonify({'error': '答えを入力してください'}), 400

    with core.get_db() as conn:
        conn.execute(
            'UPDATE users SET security_question = ?, security_answer_hash = ? WHERE id = ?',
            (security_question, generate_password_hash(security_answer), session['user_id'])
        )
        conn.commit()
    return jsonify({'ok': True})


@auth_bp.route('/api/security-question', methods=['POST'])
def security_question_api():
    data  = request.get_json()
    email = data.get('email', '').strip().lower()
    with core.get_db() as conn:
        user = conn.execute(
            'SELECT security_question FROM users WHERE email = ?', (email,)
        ).fetchone()
    # 登録済みメールアドレスかどうかを外部から判別できないよう、エラーは同一メッセージにする
    if not user or not user['security_question']:
        return jsonify({'error': 'このメールアドレスではリセットできません。メールアドレスを確認するか、先生に相談してください'}), 404
    return jsonify({'question': user['security_question']})


@auth_bp.route('/api/reset-password', methods=['POST'])
def reset_password():
    data         = request.get_json()
    email        = data.get('email', '').strip().lower()
    answer       = data.get('answer', '').strip().lower()
    new_password = data.get('new_password', '')

    if len(new_password) < 8:
        return jsonify({'error': 'パスワードは8文字以上にしてください'}), 400

    # 秘密の質問の答えを総当たりで当てられないよう、間違いが続いたら一定時間受け付けない
    blocked = _too_many_attempts('reset', email)
    if blocked:
        return blocked

    with core.get_db() as conn:
        user = conn.execute('SELECT * FROM users WHERE email = ?', (email,)).fetchone()

    if not user or not user['security_answer_hash']:
        return jsonify({'error': 'このメールアドレスではリセットできません。メールアドレスを確認するか、先生に相談してください'}), 404
    if not check_password_hash(user['security_answer_hash'], answer):
        ratelimit.record_failure('reset', ratelimit.client_ip(), email)
        return jsonify({'error': '答えが正しくありません'}), 401
    ratelimit.record_success('reset', ratelimit.client_ip(), email)

    with core.get_db() as conn:
        conn.execute(
            'UPDATE users SET password_hash = ? WHERE email = ?',
            (generate_password_hash(new_password), email)
        )
        conn.commit()
    return jsonify({'ok': True})


@auth_bp.route('/api/profile/birth', methods=['POST'])
def set_birth():
    """このしくみより前に登録した生徒に、生まれた年と月を一度だけ聞く（18歳未満なら保護者の同意も）。
    一度登録したら、ここからは変えられない（あとで年齢をずらして同意を外すことができないように）"""
    if not session.get('user_id'):
        return jsonify({'error': 'ログインしてください'}), 401
    with core.get_db() as conn:
        user = conn.execute('SELECT role, birth_year FROM users WHERE id = ?', (session['user_id'],)).fetchone()
    if not user:
        return jsonify({'error': 'アカウントが見つかりません'}), 404
    if user['role'] != 'student':
        return jsonify({'error': '先生アカウントでは登録しません'}), 400
    if user['birth_year']:
        return jsonify({'error': '生まれた年と月は、すでに登録されています'}), 409

    error, birth_year, birth_month, consent = _birth_and_consent(request.get_json(silent=True) or {})
    if error:
        return error
    with core.get_db() as conn:
        conn.execute(
            'UPDATE users SET birth_year = ?, birth_month = ?, guardian_consent = ?, '
            'guardian_consent_at = CASE WHEN ? = 1 THEN CURRENT_TIMESTAMP ELSE NULL END '
            'WHERE id = ? AND birth_year IS NULL',
            (birth_year, birth_month, 1 if consent else 0, 1 if consent else 0, session['user_id'])
        )
        conn.commit()
    return jsonify({'ok': True})


def _study_choice(user):
    """保存してある学校と目的。まだ選んでいない・今は選べない学校なら (None, None)（画面でもう一度聞く）"""
    stage = user['school_stage'] if user else None
    if stage not in curriculum.available_stages(core.ALLOW_MINORS):
        return None, None
    if not curriculum.STAGES[stage]['purposes']:
        return stage, None
    purpose = user['study_purpose']
    return stage, purpose if purpose in curriculum.PURPOSE_LABELS else curriculum.EXAM


@auth_bp.route('/api/profile/study', methods=['POST'])
def set_study():
    """今どこで（中学・高校・大学）何のために（受験・定期テスト）勉強しているかを保存する。何度でも変えられる"""
    if not session.get('user_id'):
        return jsonify({'error': 'ログインしてください'}), 401
    data = request.get_json(silent=True) or {}
    stage, purpose = data.get('school_stage'), data.get('study_purpose')
    if stage not in curriculum.available_stages(core.ALLOW_MINORS):
        return jsonify({'error': 'その学校は選べません'}), 400
    purposes = curriculum.STAGES[stage]['purposes']
    if not purposes:
        purpose = None      # 大学には目的を聞かない
    elif purpose not in purposes:
        return jsonify({'error': '受験か定期テストを選んでください'}), 400
    with core.get_db() as conn:
        conn.execute('UPDATE users SET school_stage = ?, study_purpose = ? WHERE id = ?',
                     (stage, purpose, session['user_id']))
        conn.commit()
    return jsonify({'ok': True, 'school_stage': stage, 'study_purpose': purpose})


@auth_bp.route('/api/onboarding/complete', methods=['POST'])
def complete_onboarding():
    """初回の使い方ガイドを見終わった（またはスキップした）ことを記録する"""
    if not session.get('user_id'):
        return jsonify({'error': 'ログインしてください'}), 401

    with core.get_db() as conn:
        conn.execute('UPDATE users SET onboarded = 1 WHERE id = ?', (session['user_id'],))
        conn.commit()
    return jsonify({'ok': True})


# Stripeの契約がこの状態なら、まだ請求が続く（または続きうる）ので削除させない
_LIVE_SUBSCRIPTION_STATUSES = {'active', 'trialing', 'past_due', 'unpaid', 'incomplete', 'paused'}


def _subscription_blocks_deletion(user):
    """有料プランの契約が残っていれば、削除を止める理由（文章）を返す。問題なければNone"""
    if user['subscription_status'] == 'active':
        return ('有料プランの契約中はアカウントを削除できません。'
                '先に「プランを管理する」から解約し、有料期間が終わってから削除してください。')
    if not user['stripe_subscription_id']:
        return None
    # アプリ上は無料でも、支払いが滞っているだけでStripeの契約が残っていることがある。Stripeに確かめる
    try:
        sub = core.stripe.Subscription.retrieve(user['stripe_subscription_id'])
        status = sub['status']
    except Exception:
        current_app.logger.exception('Stripe subscription lookup failed before account deletion')
        return '契約状況を確認できませんでした。少し時間をおいてから、もう一度お試しください。'
    if status in _LIVE_SUBSCRIPTION_STATUSES:
        return ('有料プランの契約が残っています。先に「プランを管理する」から解約してから、'
                'アカウントを削除してください。')
    return None


@auth_bp.route('/api/account/delete', methods=['POST'])
def delete_account():
    """本人のアカウントと学習データを削除する（パスワードの再入力が必要。先生アカウントは今回は対象外）"""
    if not session.get('user_id'):
        return jsonify({'error': 'ログインしてください'}), 401

    data     = request.get_json() or {}
    password = data.get('password', '')
    user_id  = session['user_id']

    with core.get_db() as conn:
        user = conn.execute(
            'SELECT id, email, role, password_hash, subscription_status, stripe_subscription_id FROM users WHERE id = ?',
            (user_id,)
        ).fetchone()
    if not user:
        session.clear()
        return jsonify({'error': 'アカウントが見つかりません'}), 404
    if user['role'] != 'student':
        return jsonify({'error': '先生アカウントの削除には、まだ対応していません'}), 403

    # パスワードの総当たりを防ぐため、間違いが続いたら一定時間受け付けない
    blocked = _too_many_attempts('delete-account', user['email'])
    if blocked:
        return blocked
    if not check_password_hash(user['password_hash'], password):
        ratelimit.record_failure('delete-account', ratelimit.client_ip(), user['email'])
        return jsonify({'error': 'パスワードが違います'}), 401
    ratelimit.record_success('delete-account', ratelimit.client_ip(), user['email'])

    reason = _subscription_blocks_deletion(user)
    if reason:
        return jsonify({'error': reason, 'subscription_active': True}), 409

    core.delete_user_data(user_id)
    session.clear()
    return jsonify({'ok': True})


@auth_bp.route('/api/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({'ok': True})


@auth_bp.route('/api/me')
def me():
    if not session.get('user_id'):
        return jsonify({'error': 'ログインしていません'}), 401
    today = core.today_jst_str()
    with core.get_db() as conn:
        user = conn.execute(
            'SELECT role, birth_year, birth_month, security_question, subscription_status, onboarded, subscription_cancel_at, '
            'school_stage, study_purpose '
            'FROM users WHERE id = ?',
            (session['user_id'],)
        ).fetchone()
        rows = conn.execute(
            'SELECT subject, COUNT(*) as cnt FROM session_logs WHERE user_id = ? GROUP BY subject',
            (session['user_id'],)
        ).fetchall()
        due = conn.execute(
            "SELECT COUNT(*) as cnt FROM knowledge_gaps "
            "WHERE user_id = ? AND ((status = 'resolved' AND next_review IS NOT NULL AND next_review <= ?) OR status = 'open')",
            (session['user_id'], today)
        ).fetchone()['cnt']
        open_assignments = conn.execute(
            "SELECT COUNT(*) as cnt FROM assignments WHERE student_id = ? AND status = 'open'",
            (session['user_id'],)
        ).fetchone()['cnt']
    subject_clears = {row['subject']: row['cnt'] for row in rows}
    school_stage, study_purpose = _study_choice(user)
    return jsonify({
        'id':                    session['user_id'],
        'name':                  session['user_name'],
        'role':                  session.get('user_role', 'student'),
        'has_security_question': bool(user and user['security_question']),
        'show_onboarding':       bool(user and user['onboarded'] == 0),
        # 生まれた年と月をまだ聞いていない生徒（このしくみより前に登録した人）。画面で一度だけ聞く
        'needs_birth_info':      minors.needs_birth_info(user),
        # 18歳未満を受け付けていない間の、18歳未満の生徒（新しい会話は始められない）
        'minors_closed':         (not core.ALLOW_MINORS) and minors.is_minor_user(user, core.today_jst()),
        # 今どこで何のために勉強しているか（まだ選んでいなければ None。チャット画面で聞く）
        'school_stage':          school_stage,
        'study_purpose':         study_purpose,
        'billing_enabled':       core.BILLING_ENABLED,
        'total_clears':          sum(subject_clears.values()),
        'subject_clears':        subject_clears,
        'due_reviews':           due,
        'open_assignments':      open_assignments,
        'subscription_status':   user['subscription_status'] if user else 'free',
        # 解約を予約済みなら、その日（YYYY-MM-DD）まで有料。予約なし・無料プランはNone
        'subscription_cancel_at': (user['subscription_cancel_at']
                                   if user and user['subscription_status'] == 'active' else None),
        'lives_status':          core.get_lives_status(session['user_id']),
    })
