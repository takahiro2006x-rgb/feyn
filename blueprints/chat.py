# -*- coding: utf-8 -*-
"""チュータリングの本体API（開始・対話・再開・完了・ヒント・答え）"""
import base64
import re
import threading
import time
import uuid
from datetime import timedelta

from flask import Blueprint, jsonify, request, session

import core
import curriculum
import gap_analyzer
import llm
import minors
import safety
import tutoring

chat_bp = Blueprint('chat', __name__)

RELOAD_MESSAGE = '画面を読み込み直して、選び直してください。'

# 1回に送れる説明の長さ。ふつうの説明は数百文字。教科書を丸ごと貼るような長文は、
# そのあとの返事のたびにAIの費用がかかり続けるので止める
MESSAGE_MAX_LENGTH = 5000

# ===== 会話の鍵（session_key） =====
# 「ユーザー_科目_会話のID」。会話ごとに違う鍵にして、同じ科目を2つのタブで開いても会話が混ざらないようにする。
# （更新前の画面が持っている「ユーザー_科目」だけの鍵では、その日の最後の会話を続ける）
_CONV_KEY_RE = re.compile(r'(.+)_([0-9a-f]{12})')
# 1人あたり、メモリに置いておく会話の数。はみ出した会話は、続きが届いたときに記録から戻す
SESSIONS_PER_USER = 5


def _session_key(user_id, subject, conv_id):
    return f'{user_id}_{subject}_{conv_id}' if conv_id else f'{user_id}_{subject}'


def _remember_session(session_key, sess):
    """会話をメモリに置く。同じ人の古い会話は、増えすぎないように下ろす"""
    core.chat_sessions.pop(session_key, None)   # 入れ直して、一番新しい会話として並べる
    core.chat_sessions[session_key] = sess
    prefix = f"{session['user_id']}_"
    mine = [k for k in list(core.chat_sessions) if k.startswith(prefix)]
    for old in mine[:-SESSIONS_PER_USER]:
        core.chat_sessions.pop(old, None)


def _find_session(session_key):
    """鍵の会話を返す。メモリに無ければ（サーバーの再起動など）記録から戻す。他人の会話や無い会話なら None"""
    if not isinstance(session_key, str) or not session_key.startswith(f"{session['user_id']}_"):
        return None
    sess = core.chat_sessions.get(session_key)
    if sess is not None:
        return sess
    matched = _CONV_KEY_RE.fullmatch(session_key)
    base_key, conv_id = matched.groups() if matched else (session_key, None)
    restored = core.restore_chat_session(base_key, session['user_id'], session.get('user_name', '先生'), conv_id=conv_id)
    if restored is None:
        return None
    return core.chat_sessions.setdefault(session_key, restored)   # 同時に届いた送り直しと、同じ会話を使う


def _resolve_study(data, subject, unit, fixed):
    """送られてきた学校・目的・科目・単元を確かめ、(エラー, 試験の種類, 単元) を返す。
    どれも AI への指示に入るので、一覧（curriculum.py）にあるものだけを受け付ける。

    fixed: 復習・課題なら True（科目と単元はサーバーの記録から決まっている。学校も科目から決まる）"""
    if subject not in curriculum.SUBJECTS and not fixed:
        return f'その科目は選べません。{RELOAD_MESSAGE}', None, None
    stage = data.get('school_stage')
    purpose = data.get('study_purpose')

    if stage is None:
        # 学校を送らない、更新前の画面を開いたままの人。試験の種類の文字だけが届く
        difficulty = data.get('difficulty') or '大学受験'
        if difficulty not in curriculum.DIFFICULTIES + ('定期テスト',):
            return f'その試験の種類は選べません。{RELOAD_MESSAGE}', None, None
        purpose = curriculum.PERIODIC if '定期テスト' in difficulty else curriculum.EXAM
        if curriculum.stage_of(subject) != curriculum.HIGH or purpose == curriculum.PERIODIC:
            difficulty = curriculum.difficulty_for(curriculum.stage_of(subject), purpose)
        return None, difficulty, unit if fixed else tutoring.clean_topic(unit)

    if stage not in curriculum.STAGES:
        return f'その学校は選べません。{RELOAD_MESSAGE}', None, None
    if fixed:
        stage = curriculum.stage_of(subject)
    elif subject not in curriculum.STAGES[stage]['subjects']:
        return f'その科目は選べません。{RELOAD_MESSAGE}', None, None
    elif unit and not curriculum.is_known_unit(subject, unit):
        return f'その単元は選べません。{RELOAD_MESSAGE}', None, None
    return None, curriculum.difficulty_for(stage, purpose), unit


@chat_bp.route('/api/start', methods=['POST'])
def start():
    if not session.get('user_id'):
        return jsonify({'error': 'ログインしてください'}), 401

    # 生まれた年と月をまだ聞いていない生徒は、先に答えてもらう（18歳未満なら保護者の同意も）
    with core.get_db() as conn:
        me = conn.execute('SELECT role, birth_year, birth_month FROM users WHERE id = ?', (session['user_id'],)).fetchone()
    if minors.needs_birth_info(me):
        return jsonify({'error': '始める前に、生まれた年と月を教えてください。', 'birth_required': True}), 403
    # 18歳未満を受け付けていない間（ALLOW_MINORS=false）は、18歳未満の生徒は新しい会話を始められない
    # （ログインと学習の記録を見ることはできる）
    if not core.ALLOW_MINORS and minors.is_minor_user(me, core.today_jst()):
        return jsonify({'error': minors.MINORS_CLOSED_MESSAGE, 'minors_closed': True}), 403

    data          = request.get_json() or {}
    subject       = data.get('subject', '物理')
    teacher_name  = data.get('teacher_name', session.get('user_name', '先生'))
    unit          = (data.get('unit') or '').strip() or None
    gap_id        = data.get('gap_id')
    assignment_id = data.get('assignment_id')
    photo_b64     = data.get('photo')
    photo_mime    = data.get('photo_mime', 'image/jpeg')
    raw_topic     = data.get('topic')

    # テーマ指定モード: 生徒が「説明したいこと」を自分で入力して始める（写真・復習・課題とは同時に使わない）
    topic = None
    if raw_topic is not None and not (photo_b64 or gap_id or assignment_id):
        topic = tutoring.clean_topic(raw_topic)
        if topic is None:
            return jsonify({'error': f'説明したいことを、{tutoring.TOPIC_MAX_LENGTH}文字以内で入力してください。'}), 400

    # 写真モード: 自分が今解いている問題の写真をアップロードして、それについて質問してもらう
    photo_bytes = None
    if photo_b64:
        if photo_mime not in ('image/jpeg', 'image/png', 'image/webp', 'image/heic', 'image/heif'):
            return jsonify({'error': '対応していない画像形式です。写真（jpg/png等）を選んでください。'}), 400
        # Claude・OpenAI は HEIC（iPhoneの写真の形式）を読めない
        if core.AI_PROVIDER != 'gemini' and photo_mime in ('image/heic', 'image/heif'):
            return jsonify({'error': 'この形式（HEIC）の写真は使えません。JPEGかPNGの写真を選んでください。'}), 400
        try:
            photo_bytes = base64.b64decode(photo_b64)
        except Exception:
            return jsonify({'error': '画像の読み込みに失敗しました。もう一度試してください。'}), 400
        if len(photo_bytes) > 8 * 1024 * 1024:
            return jsonify({'error': '画像サイズが大きすぎます（8MBまで）。'}), 400

    # 復習モード: 過去に特定した知識ギャップを狙い撃ちする
    # （解決済みでも忘却曲線の「復習どき」に再挑戦できるよう、statusでは弾かない）
    gap = None
    if gap_id:
        with core.get_db() as conn:
            gap = conn.execute(
                'SELECT * FROM knowledge_gaps WHERE id = ? AND user_id = ?',
                (gap_id, session['user_id'])
            ).fetchone()
        if gap is None:
            return jsonify({'error': 'この復習項目は見つかりません'}), 404
        subject = gap['subject']
        unit    = gap['topic']  # 復習モードでは会話ログの見出しに「何を復習したか」が分かるようにする

    # 課題モード: 先生が指定した科目・単元で開始する
    assignment = None
    if assignment_id:
        with core.get_db() as conn:
            assignment = conn.execute(
                "SELECT * FROM assignments WHERE id = ? AND student_id = ? AND status = 'open'",
                (assignment_id, session['user_id'])
            ).fetchone()
        if assignment is None:
            return jsonify({'error': 'この課題は見つかりません（すでに完了しているかもしれません）'}), 404
        subject = assignment['subject']
        unit    = assignment['unit']

    study_error, difficulty, unit = _resolve_study(data, subject, unit, fixed=bool(gap or assignment))
    if study_error:
        return jsonify({'error': study_error}), 400
    stage = curriculum.stage_of(subject)
    # 中学生は全員18歳未満なので、18歳未満を受け付けていない間は、復習や課題からでも中学の会話は始められない
    if stage not in curriculum.available_stages(core.ALLOW_MINORS):
        return jsonify({'error': '中学の内容は、今はまだ選べません。'}), 403
    # 会話ログの見出しに、何を説明したかが出るようにする
    if photo_bytes:
        unit = tutoring.PHOTO_UNIT
    elif topic:
        unit = topic
    # 大学は科目も単元も無いので、テーマか写真が無いと、何を質問すればよいか決まらない
    if stage == curriculum.UNIVERSITY and not unit:
        return jsonify({'error': '説明したいことを入力してください。'}), 400

    if photo_bytes:
        instruction = tutoring.build_photo_instruction(subject, difficulty, teacher_name)
        kickoff     = tutoring.build_photo_kickoff()
    elif gap:
        instruction = tutoring.build_review_instruction(subject, difficulty, teacher_name, gap)
        kickoff     = tutoring.build_review_kickoff(gap)
    elif topic:
        instruction = tutoring.build_topic_instruction(subject, difficulty, teacher_name, topic)
        kickoff     = tutoring.build_topic_kickoff(topic)
    else:
        instruction = tutoring.build_instruction(subject, difficulty, teacher_name, unit=unit)
        kickoff     = tutoring.build_kickoff(subject, unit=unit, difficulty=difficulty)

    # 入力のチェックがすべて通ってから、AIを呼ぶ直前にライフを消費する
    limit_error = core.check_and_consume_life(session['user_id'])
    if limit_error:
        core.log_event('life_blocked', session['user_id'], subject=subject)
        return jsonify({'error': limit_error, 'upgrade_required': core.BILLING_ENABLED}), 403

    # 写真モードは画像を読める必要があるため、画像非対応のGroqにはフォールバックしない
    models_to_try = core.vision_models() if photo_bytes else core.ALL_MODELS
    # 同じ科目でも「今回の会話」を後から識別できるよう、開始ごとに新しいIDを振る（AIの呼び出しの記録にも付ける）
    conv_id = uuid.uuid4().hex[:12]

    response   = None
    used_model = None
    quota_only = True
    for model in models_to_try:
        try:
            chat = core.create_chat(model, instruction)
            if photo_bytes:
                response = chat.send_message(kickoff, image=(photo_bytes, photo_mime))
            else:
                response = chat.send_message(kickoff)
            used_model = model
            core.log_api_call(model, 'start', True, usage=llm.usage_of(response), conv_id=conv_id)
            break
        except Exception as e:
            core.log_api_call(model, 'start', False, conv_id=conv_id, error=e)
            kind = llm.classify_error(e)
            # 枠切れ(429)・過負荷(503)・モデルが見つからない(404)はモデル単位の問題なので次のモデルで再挑戦する
            if kind == llm.ERROR_QUOTA:
                continue
            if kind in (llm.ERROR_OVERLOADED, llm.ERROR_NOT_FOUND):
                quota_only = False
                continue
            # それ以外の想定外のエラーは、他のモデルを試さずに打ち切る
            quota_only = False
            break

    if response is None:
        # 会話を始められなかったので、消費したライフを返す
        core.refund_life(session['user_id'])
        if quota_only:
            return jsonify({'error': '本日のAPI利用上限に達しました。'}), 429
        return jsonify({'error': 'AIサーバーが混み合っています。少し待ってからもう一度試してください。'}), 503

    session_key = _session_key(session['user_id'], subject, conv_id)
    _remember_session(session_key, {
        'chat':        chat,
        'model':       used_model,
        'instruction': instruction,
        'turns':       0,
        'subject':     subject,
        'difficulty':  difficulty,
        'conv_id':     conv_id,
        'unit':        unit,
        # 完了時にブラウザから送られた値ではなく、ここで確認済みの値を使う
        'gap_id':        gap['id'] if gap else None,
        'assignment_id': assignment['id'] if assignment else None,
        'done':          False,  # Feynが【会話終了】を出したらTrueになる
        'user_turns':    0,      # 生徒が返信した回数（turns と違って3で止めない。利用状況の計測用）
        'lock':          threading.Lock(),  # 同じ会話の発言を1つずつ処理する（/api/chat）
    })

    # 見守りの目印（【見守り:…】）は生徒に見せず、要確認として記録する
    reply, flags = safety.extract(tutoring.plain(response.text or ''))
    safety.record(session['user_id'], conv_id, flags, 'start')
    today = core.today_jst_str()
    with core.get_db() as conn:
        if gap:
            conn.execute(
                "UPDATE knowledge_gaps SET status = 'reviewing' WHERE id = ?", (gap['id'],)
            )
        conn.execute(
            'INSERT INTO conversation_logs (user_id, subject, difficulty, role, message, session_date, session_id, unit, '
            'gap_id, assignment_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (session['user_id'], subject, difficulty, 'feyn', reply, today, conv_id, unit,
             gap['id'] if gap else None, assignment['id'] if assignment else None)
        )
        conn.commit()

    mode = ('photo' if photo_bytes else 'review' if gap else 'assignment' if assignment
            else 'topic' if topic else 'normal')
    core.log_event('conversation_started', session['user_id'], conv_id=conv_id, subject=subject, mode=mode)
    return jsonify({'reply': reply, 'session_key': session_key, 'subject': subject})


# 送り直しが、まだ返事を待っている最初の送信に追いついたときに、終わるのを待つ秒数。
# サーバーが同時に処理できるのは8つ（gunicorn.conf.py）なので、長くふさがない
SAME_CONVERSATION_WAIT = 20
MESSAGE_ID_MAX_LENGTH = 64


def _already_answered(sess, user_id, message_id):
    """同じ番号の発言にもう返事をしていれば、その返事（通信が切れて生徒に届かなかったもの）。まだなら None"""
    if not (message_id and sess.get('conv_id')):
        return None
    with core.get_db() as conn:
        rows = conn.execute(
            'SELECT message, message_id FROM conversation_logs '
            "WHERE user_id = ? AND session_id = ? AND role = 'feyn' ORDER BY id",
            (user_id, sess['conv_id'])
        ).fetchall()
    reply = next((r['message'] for r in rows if r['message_id'] == message_id), None)
    if reply is None:
        return None
    # 会話を終わらせた返事なら、届いたときと同じように「終わった」と伝える
    is_done = bool(sess.get('done')) and rows[-1]['message_id'] == message_id
    return {'reply': reply, 'is_done': is_done, 'progress': 100 if is_done else sess['turns'] * 25}


def _record_finish(conn, sess, user_id):
    """Feynが納得したときの記録。完了・課題の提出・苦手の解決を、最後の返事と同時に残す
    （あとの /api/complete の通信が切れたり、その間にサーバーが再起動したりしても、記録が抜けないように）"""
    conn.execute(
        'INSERT INTO session_logs (user_id, subject, difficulty, session_id) VALUES (?, ?, ?, ?)',
        (user_id, sess.get('subject', ''), sess.get('difficulty', ''), sess.get('conv_id'))
    )
    if sess.get('assignment_id'):
        conn.execute(
            "UPDATE assignments SET status = 'completed', completed_at = CURRENT_TIMESTAMP "
            'WHERE id = ? AND student_id = ?',
            (sess['assignment_id'], user_id)
        )
    # 復習セッションの完了 = Feynが納得した = ギャップ解消とみなす。
    # 忘却曲線に沿って次の復習日を先送りしていく（1→3→7→14→30日）
    if sess.get('gap_id'):
        row = conn.execute(
            'SELECT review_count FROM knowledge_gaps WHERE id = ? AND user_id = ?', (sess['gap_id'], user_id)
        ).fetchone()
        if row:
            count    = row['review_count'] + 1
            interval = core.REVIEW_INTERVALS[min(count - 1, len(core.REVIEW_INTERVALS) - 1)]
            conn.execute(
                "UPDATE knowledge_gaps SET status = 'resolved', resolved_at = CURRENT_TIMESTAMP, "
                'review_count = ?, next_review = ? WHERE id = ? AND user_id = ?',
                (count, str(core.today_jst() + timedelta(days=interval)), sess['gap_id'], user_id)
            )


@chat_bp.route('/api/chat', methods=['POST'])
def chat():
    if not session.get('user_id'):
        return jsonify({'error': 'ログインしてください'}), 401

    data    = request.get_json() or {}
    message = data.get('message')
    # 発言の番号。送り直しのときは前と同じ番号が届く（更新前の画面は送ってこない）
    message_id  = data.get('message_id')
    if not isinstance(message_id, str) or not 0 < len(message_id) <= MESSAGE_ID_MAX_LENGTH:
        message_id = None

    if not isinstance(message, str) or not message.strip():
        return jsonify({'error': 'メッセージが空です'}), 400
    if len(message) > MESSAGE_MAX_LENGTH:
        return jsonify({'error': f'1回に送れるのは{MESSAGE_MAX_LENGTH}文字までです。短く分けて送ってください。'}), 400

    sess = _find_session(data.get('session_key'))
    if sess is None:
        return jsonify({'error': 'セッションが見つかりません。リロードしてください。'}), 400

    if not sess['lock'].acquire(timeout=SAME_CONVERSATION_WAIT):
        return jsonify({'error': 'AIサーバーが混み合っています。'}), 503
    try:
        return _answer(sess, message, message_id)
    finally:
        sess['lock'].release()


def _answer(sess, message, message_id):
    """生徒の発言を1つAIに送り、返事を記録して返す"""
    answered = _already_answered(sess, session['user_id'], message_id)
    if answered:
        return jsonify(answered)
    if sess.get('done'):
        return jsonify({'error': 'この会話はもう終わっています。新しい会話を始めてください。'}), 400

    today = core.today_jst_str()
    subject    = sess.get('subject', '')
    difficulty = sess.get('difficulty', '')
    conv_id    = sess.get('conv_id')
    unit       = sess.get('unit')

    retries = 0
    while True:
        try:
            # 何回目の返事かを、AIにだけ伝える（記録に残すのは、生徒が書いた message そのもの）
            response = sess['chat'].send_message(
                tutoring.with_progress_note(message, sess.get('user_turns', 0) + 1))
            core.log_api_call(sess['model'], 'chat', True, usage=llm.usage_of(response), conv_id=conv_id)
            break
        except Exception as e:
            core.log_api_call(sess['model'], 'chat', False, conv_id=conv_id, error=e)
            kind = llm.classify_error(e)

            # 過負荷はまず同じモデルで少し待って再試行する
            if kind == llm.ERROR_OVERLOADED and retries < 2:
                retries += 1
                time.sleep(2)
                continue

            # 枠切れ(429)・回復しない過負荷・モデルが見つからない(404)は、会話履歴を引き継いで次のモデルへ切り替える
            if kind in llm.RETRYABLE_ON_NEXT_MODEL:
                # 予備の一覧に無いモデル（一覧から外した古いモデルなど）で話していた場合は、先頭から試す
                idx = core.ALL_MODELS.index(sess['model']) if sess.get('model') in core.ALL_MODELS else -1
                if idx + 1 < len(core.ALL_MODELS):
                    next_model = core.ALL_MODELS[idx + 1]
                    sess['chat']  = core.create_chat(next_model, sess['instruction'], history=sess['chat'].get_history())
                    sess['model'] = next_model
                    retries = 0
                    continue
                if kind == llm.ERROR_QUOTA:
                    return jsonify({'error': '本日のAPI利用上限に達しました。'}), 429
            return jsonify({'error': 'AIサーバーが混み合っています。'}), 503

    reply, flags = safety.extract(tutoring.plain(response.text or ''))
    safety.record(session['user_id'], conv_id, flags, 'chat')
    is_done = '【会話終了】' in reply
    reply   = reply.replace('【会話終了】', '').strip()

    if not is_done:
        sess['turns'] = min(sess['turns'] + 1, 3)
    progress = 100 if is_done else sess['turns'] * 25

    # 「Feynが納得した」ことはサーバーだけが知っている。完了の記録はここで行い、
    # /api/complete はこの印が付いた会話にだけ、分析を行う。
    # chat_sessionsの後始末（pop）は/api/complete側で行う
    with core.get_db() as conn:
        if is_done:
            _record_finish(conn, sess, session['user_id'])
        conn.execute(
            'INSERT INTO conversation_logs (user_id, subject, difficulty, role, message, session_date, session_id, unit, '
            'message_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (session['user_id'], subject, difficulty, 'user', message, today, conv_id, unit, message_id)
        )
        conn.execute(
            'INSERT INTO conversation_logs (user_id, subject, difficulty, role, message, session_date, session_id, unit, '
            'message_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (session['user_id'], subject, difficulty, 'feyn', reply, today, conv_id, unit, message_id)
        )
        conn.commit()
    if is_done:
        sess['done'] = True

    # 利用状況の計測（本文は記録せず、何往復目か・終わったかだけ）
    sess['user_turns'] = sess.get('user_turns', 0) + 1
    core.log_event('conversation_turn', session['user_id'], conv_id=conv_id, subject=subject, turn=sess['user_turns'])
    if is_done:
        core.log_event('conversation_completed', session['user_id'], conv_id=conv_id, subject=subject,
                       turn=sess['user_turns'])

    return jsonify({'reply': reply, 'is_done': is_done, 'progress': progress})


@chat_bp.route('/api/resume', methods=['POST'])
def resume():
    if not session.get('user_id'):
        return jsonify({'error': 'ログインしてください'}), 401

    data         = request.get_json()
    subject      = data.get('subject', '')
    target_date  = data.get('date', '')
    conv_id      = data.get('session_id') or None
    teacher_name = session.get('user_name', '先生')

    if subject not in core.SUBJECTS or not target_date:
        return jsonify({'error': '再開する学習が見つかりません'}), 400

    with core.get_db() as conn:
        if conv_id:
            already_done = conn.execute(
                'SELECT 1 FROM session_logs WHERE user_id = ? AND session_id = ?',
                (session['user_id'], conv_id)
            ).fetchone()
        else:
            # session_idが無い過去データへの後方互換（日付+科目で判定）
            completed_rows = conn.execute(
                'SELECT completed_at FROM session_logs WHERE user_id = ? AND subject = ?',
                (session['user_id'], subject)
            ).fetchall()
            already_done = any(str(r['completed_at'])[:10] == target_date for r in completed_rows)
    if already_done:
        return jsonify({'error': 'この学習はすでに完了しています'}), 400

    restored = core.restore_chat_session(_session_key(session['user_id'], subject, None), session['user_id'], teacher_name,
                                          target_date=target_date, conv_id=conv_id)
    if restored is None:
        return jsonify({'error': '再開する学習が見つかりません'}), 404

    resolved_conv_id = restored.get('conv_id')
    session_key = _session_key(session['user_id'], subject, resolved_conv_id)
    _remember_session(session_key, restored)

    with core.get_db() as conn:
        if resolved_conv_id:
            rows = conn.execute(
                'SELECT role, message FROM conversation_logs '
                'WHERE user_id = ? AND subject = ? AND session_id = ? ORDER BY id',
                (session['user_id'], subject, resolved_conv_id)
            ).fetchall()
        else:
            rows = conn.execute(
                'SELECT role, message FROM conversation_logs '
                'WHERE user_id = ? AND subject = ? AND session_date = ? ORDER BY id',
                (session['user_id'], subject, target_date)
            ).fetchall()

    return jsonify({
        'session_key': session_key,
        'subject':     subject,
        'difficulty':  restored['difficulty'],
        'messages':    [{'role': r['role'], 'message': r['message']} for r in rows],
        'progress':    restored['turns'] * 25,
    })


@chat_bp.route('/api/complete', methods=['POST'])
def complete():
    if not session.get('user_id'):
        return jsonify({'error': 'ログインしてください'}), 401

    data        = request.get_json() or {}
    session_key = data.get('session_key') or ''

    # 他人のセッションキーを指定できないようにする
    if not session_key.startswith(f"{session['user_id']}_"):
        return jsonify({'error': 'セッションが見つかりません'}), 400

    # 科目・復習・課題などはブラウザから送られた値を信じず、サーバーが覚えている値を使う。
    # 先に取り出しておくことで、同じ会話の完了が二重に処理されることも防ぐ
    sess = core.chat_sessions.pop(session_key, None)
    if sess is None or not sess.get('done'):
        if sess is not None:
            core.chat_sessions.setdefault(session_key, sess)  # 途中の会話は消さずに戻す
        return jsonify({'error': 'この会話はまだ終わっていません'}), 400
    # 終わった会話にもう一度送られたときなど。同じ会話を2回分析すると、苦手や理解度が二重に付く
    if sess.get('analyzed'):
        return jsonify({'error': 'この会話の記録は、もう終わっています'}), 400

    subject    = sess.get('subject', '')
    difficulty = sess.get('difficulty', '')
    conv_id    = sess.get('conv_id')

    today = core.today_jst_str()
    with core.get_db() as conn:
        # 完了・課題の提出・苦手の解決は、Feynが納得した時点で /api/chat が書き込み済み（_record_finish）
        if conv_id:
            rows = conn.execute(
                'SELECT role, message FROM conversation_logs '
                'WHERE user_id = ? AND subject = ? AND session_id = ? ORDER BY id',
                (session['user_id'], subject, conv_id)
            ).fetchall()
        else:
            # conv_idが分からない場合（後方互換）は従来どおり日付+科目でまとめて取得する
            rows = conn.execute(
                'SELECT role, message FROM conversation_logs '
                'WHERE user_id = ? AND subject = ? AND session_date = ? ORDER BY id',
                (session['user_id'], subject, today)
            ).fetchall()
        topic_rows = conn.execute(
            'SELECT topic FROM topic_progress WHERE user_id = ? AND subject = ?',
            (session['user_id'], subject)
        ).fetchall()
        conn.commit()

    # 対話履歴からナレッジギャップを自動分析（失敗しても完了記録は成立させる）
    analysis = None
    try:
        analysis = gap_analyzer.analyze_session(
            core.client, core.ALL_MODELS, subject, difficulty,
            [{'role': r['role'], 'message': r['message']} for r in rows],
            existing_topics=[r['topic'] for r in topic_rows],
            on_attempt=lambda model, ok, usage=None, error=None: core.log_api_call(
                model, 'analysis', ok, usage=usage, conv_id=conv_id, error=error),
            groq_client=core.groq_client, groq_models=core.llm.GROQ_MODELS,
        )
        if analysis:
            core.save_analysis(session['user_id'], subject, analysis, today)
            # 会話ログの見出しに具体的なテーマを出せるよう、このセッションの分析結果を紐付けておく
            if conv_id and analysis.get('topic'):
                with core.get_db() as conn:
                    conn.execute(
                        'UPDATE session_logs SET topic = ? WHERE user_id = ? AND session_id = ?',
                        (analysis['topic'], session['user_id'], conv_id)
                    )
                    conn.commit()
    except Exception:
        # 分析失敗はクリア記録を妨げない（原因調査用にログだけ残す）
        import traceback; traceback.print_exc()
        analysis = None

    # labels: 結果画面で穴の種類（誤解・曖昧・前提不足）を日本語で出すため
    return jsonify({'ok': True, 'analysis': analysis, 'labels': tutoring.GAP_TYPE_LABELS})


def _open_session():
    """ヒント・答えを出す会話の (鍵, エラー応答)"""
    session_key = (request.get_json() or {}).get('session_key')
    sess = _find_session(session_key)
    if sess is None:
        return None, (jsonify({'error': 'セッションが見つかりません。リロードしてください。'}), 400)
    if sess.get('done'):
        return None, (jsonify({'error': 'この会話はもう終わっています。新しい会話を始めてください。'}), 400)
    return session_key, None


def _session_stage(session_key):
    sess = core.chat_sessions[session_key]
    return curriculum.stage_for(sess.get('subject', ''), sess.get('difficulty', ''))


# 「答えを見る」の説明を、だれに分かるように書くか
_REVEAL_LEVEL = {
    curriculum.MIDDLE: '中学生にも分かるように、中学で習う内容と言葉だけを使って',
    curriculum.HIGH: '高校生にも分かるように',
    curriculum.UNIVERSITY: 'その分野を学び始めた大学生にも分かるように',
}


@chat_bp.route('/api/hint', methods=['POST'])
def hint():
    if not session.get('user_id'):
        return jsonify({'error': 'ログインしてください'}), 401

    session_key, error = _open_session()
    if error:
        return error

    question = core.get_last_feyn_message(session_key)
    if not question:
        return jsonify({'error': 'ヒントを出せる質問がまだありません。'}), 400

    instruction = (
        'あなたは学習アプリの「ヒント係」です。以下は、キャラクター「Feyn」が生徒に投げた質問です。'
        '生徒はこの質問にどう答えればいいか困っています。'
        '答えそのものや説明は絶対に言わないでください。考えるきっかけになるキーワードを1〜2つだけ、'
        '短い言葉で提示してください（例:「浮力」「エネルギー保存」）。文章での説明はしないこと。\n'
        + tutoring.safety_rules(_session_stage(session_key))
    )
    conv_id = core.chat_sessions[session_key].get('conv_id')
    result = core.generate_once(instruction, f'Feynの質問: {question}', 'hint', conv_id=conv_id)
    if result is None:
        return jsonify({'error': 'ヒントを取得できませんでした。少し待ってからもう一度試してください。'}), 503
    result, flags = safety.extract(tutoring.plain(result))
    safety.record(session['user_id'], conv_id, flags, 'hint')
    return jsonify({'hint': result.strip()})


@chat_bp.route('/api/reveal', methods=['POST'])
def reveal():
    if not session.get('user_id'):
        return jsonify({'error': 'ログインしてください'}), 401

    session_key, error = _open_session()
    if error:
        return error

    subject  = core.chat_sessions[session_key].get('subject', '')
    stage    = _session_stage(session_key)
    question = core.get_last_feyn_message(session_key)
    if not question:
        return jsonify({'error': '答えを表示できる質問がまだありません。'}), 400

    instruction = (
        f'あなたは{curriculum.prompt_name(subject)}の先生です。キャラクターの演技はせず、素直な解説者として答えてください。'
        f'生徒からの質問に対して、{_REVEAL_LEVEL[stage]}3〜4文程度で簡潔に説明してください。'
        '数式を書くときは必ずLaTeX記法にして、インラインは $ で、独立した式は $$ で囲んでください。\n'
        + tutoring.safety_rules(stage)
    )
    conv_id = core.chat_sessions[session_key].get('conv_id')
    result = core.generate_once(instruction, f'次の質問に答えてください: {question}', 'reveal', conv_id=conv_id)
    if result is None:
        return jsonify({'error': '答えを取得できませんでした。少し待ってからもう一度試してください。'}), 503
    result, flags = safety.extract(tutoring.plain(result))
    safety.record(session['user_id'], conv_id, flags, 'reveal')
    return jsonify({'answer': result.strip()})
