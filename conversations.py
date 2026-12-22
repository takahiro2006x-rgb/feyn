# -*- coding: utf-8 -*-
"""会話の状態と記録: メモリ上の会話、DBからの復元、学習のきろく、分析結果の保存。

ほかのファイルからは core を通して使う（core.py がまとめて読み込む）。
"""
import threading

import curriculum
import safety
import tutoring
from ai_clients import ALL_MODELS, create_chat
from dates import today_jst_str
from db import get_db
from settings import SUBJECTS

# --- チャットセッションを管理する辞書 ---
chat_sessions = {}


def get_last_feyn_message(session_key):
    """現在のセッションでFeynが直前に言った発言（＝今まさに答えるべき質問）を取り出す"""
    sess = chat_sessions.get(session_key)
    if not sess:
        return None
    history = sess['chat'].get_history()
    for h in reversed(history):
        if h['role'] == 'model':
            return safety.strip(h['message'])
    return None


# --- サーバー再起動などでメモリ上のセッションが消えた場合、DBの会話ログから復元する ---
# target_date を指定すると、当日以外（学習のきろくからの「続きから再開」）の会話も復元できる。
# conv_id を指定すると、同じ日付・科目に複数回分の会話があっても「その回」だけを取り出せる。
def restore_chat_session(session_key, user_id, teacher_name, target_date=None, conv_id=None):
    subject = session_key[len(f"{user_id}_"):]
    if subject not in SUBJECTS:
        return None

    target_date = target_date or today_jst_str()
    with get_db() as conn:
        if conv_id:
            rows = conn.execute(
                'SELECT role, message, difficulty, unit, gap_id, assignment_id FROM conversation_logs '
                'WHERE user_id = ? AND subject = ? AND session_id = ? ORDER BY id',
                (user_id, subject, conv_id)
            ).fetchall()
        else:
            # conv_id未指定（サーバー再起動時の自動復元など）の場合は、
            # その日付・科目の中で「一番最後に始まった回」だけを復元する
            latest = conn.execute(
                'SELECT session_id FROM conversation_logs '
                'WHERE user_id = ? AND subject = ? AND session_date = ? '
                'ORDER BY id DESC LIMIT 1',
                (user_id, subject, target_date)
            ).fetchone()
            latest_conv_id = latest['session_id'] if latest else None
            if latest_conv_id:
                rows = conn.execute(
                    'SELECT role, message, difficulty, unit, gap_id, assignment_id FROM conversation_logs '
                    'WHERE user_id = ? AND subject = ? AND session_id = ? ORDER BY id',
                    (user_id, subject, latest_conv_id)
                ).fetchall()
                conv_id = latest_conv_id
            else:
                # session_id が無い過去データ（マイグレーション前）への後方互換
                rows = conn.execute(
                    'SELECT role, message, difficulty, unit, gap_id, assignment_id FROM conversation_logs '
                    'WHERE user_id = ? AND subject = ? AND session_date = ? ORDER BY id',
                    (user_id, subject, target_date)
                ).fetchall()
    if not rows:
        return None

    difficulty = rows[-1]['difficulty']
    unit       = rows[-1]['unit']

    # 復習・課題の会話なら、そのつながりも戻す（終わったときに苦手の解決・課題の提出を記録するため）
    gap_id, assignment_id = rows[0]['gap_id'], rows[0]['assignment_id']
    gap = None
    if gap_id:
        with get_db() as conn:
            gap = conn.execute('SELECT * FROM knowledge_gaps WHERE id = ? AND user_id = ?', (gap_id, user_id)).fetchone()

    # 会話はuser発言から始まる必要があるため、/api/start で送る起点メッセージを先頭に補う
    kickoff = tutoring.build_review_kickoff(gap) if gap else tutoring.build_kickoff(subject, difficulty=difficulty)
    history = [{'role': 'user', 'message': kickoff}]
    for row in rows:
        history.append({
            'role':    'user' if row['role'] == 'user' else 'model',
            'message': row['message'],
        })

    # すでに完了記録がある会話なら「終わった会話」として復元する（続きの発言や二重の完了を受け付けない）
    done = analyzed = False
    if conv_id:
        with get_db() as conn:
            finished = conn.execute(
                'SELECT topic FROM session_logs WHERE user_id = ? AND session_id = ?', (user_id, conv_id)
            ).fetchone()
        done = finished is not None
        analyzed = bool(finished and finished['topic'])   # 会話のあとの分析まで終わっている

    if gap:
        instruction = tutoring.build_review_instruction(subject, difficulty, teacher_name, gap)
    elif curriculum.stage_of(subject) == curriculum.UNIVERSITY and unit and unit != tutoring.PHOTO_UNIT:
        # 大学は科目も単元も無いので、生徒が入力したテーマが分からないと何の話か伝わらない
        instruction = tutoring.build_topic_instruction(subject, difficulty, teacher_name, unit)
    else:
        instruction = tutoring.build_instruction(subject, difficulty, teacher_name)
    chat = create_chat(ALL_MODELS[0], instruction, history=history)
    user_turns = sum(1 for row in rows if row['role'] == 'user')
    turns = min(user_turns, 3)
    return {'chat': chat, 'model': ALL_MODELS[0], 'instruction': instruction, 'conv_id': conv_id,
            'turns': turns, 'user_turns': user_turns, 'subject': subject, 'difficulty': difficulty, 'unit': unit,
            'gap_id': gap['id'] if gap else None, 'assignment_id': assignment_id,
            'done': done, 'analyzed': analyzed, 'lock': threading.Lock()}


# ========================================
# 学習のきろく（会話ごとの一覧と、1つの会話の中身）
# ========================================
# 以前は全会話の全メッセージを毎回読み込んでいたので、使うほど重くなっていた。
# 一覧は「会話ごとの見出し」だけをページ単位で返し、中身は開いたときに1つずつ取りに行く。
#
# 会話の見分け方（key）:
#   - session_id がある会話（今の形式）: session_id そのもの
#   - session_id が無い過去データ: 「日付|科目」（同じ日・同じ科目をひとまとめにしていた頃の形式）
HISTORY_PAGE_SIZE = 20
_CONV_KEY_SQL = "COALESCE(NULLIF(session_id, ''), session_date || '|' || subject)"


def get_history_page(user_id, offset=0, limit=HISTORY_PAGE_SIZE):
    """学習のきろくの一覧（新しい順）。戻り値は {'sessions': [見出し...], 'has_more': bool}。
    Feynの最初の問いを見ただけで一度も返信していない会話は「学習」とみなさず除外する"""
    offset = max(0, int(offset))
    limit = max(1, min(int(limit), 100))
    with get_db() as conn:
        # SQLite・Postgresの両方で動くよう、まとめ方の式は内側で1回だけ作り、外側で GROUP BY する
        groups = conn.execute(
            'SELECT conv_key, MIN(id) AS first_id, COUNT(*) AS message_count '
            f'FROM (SELECT {_CONV_KEY_SQL} AS conv_key, id, role FROM conversation_logs WHERE user_id = ?) t '
            'GROUP BY conv_key '
            "HAVING SUM(CASE WHEN role = 'user' THEN 1 ELSE 0 END) > 0 "
            'ORDER BY MIN(id) DESC LIMIT ? OFFSET ?',
            (user_id, limit + 1, offset)
        ).fetchall()
        has_more = len(groups) > limit
        groups = groups[:limit]
        if not groups:
            return {'sessions': [], 'has_more': False}

        # 見出しに使う科目・難易度・単元は、その会話の最初の行から取る
        first_ids = [g['first_id'] for g in groups]
        placeholders = ','.join('?' * len(first_ids))
        first_rows = conn.execute(
            'SELECT id, subject, difficulty, unit, session_date, session_id FROM conversation_logs '
            f'WHERE id IN ({placeholders})',
            first_ids
        ).fetchall()
        first_by_id = {r['id']: r for r in first_rows}

        conv_ids = [r['session_id'] for r in first_rows if r['session_id']]
        completed_rows = []
        if conv_ids:
            placeholders = ','.join('?' * len(conv_ids))
            completed_rows = conn.execute(
                f'SELECT session_id, topic FROM session_logs WHERE user_id = ? AND session_id IN ({placeholders})',
                [user_id] + conv_ids
            ).fetchall()
        has_legacy = any(not r['session_id'] for r in first_rows)
        legacy_rows = conn.execute(
            'SELECT subject, completed_at FROM session_logs WHERE user_id = ? AND session_id IS NULL',
            (user_id,)
        ).fetchall() if has_legacy else []

    completed_conv_ids = {r['session_id'] for r in completed_rows}
    topic_by_conv_id = {r['session_id']: r['topic'] for r in completed_rows if r['topic']}
    # 過去データ（session_id無し）は日付×科目で完了を判定する
    completed_legacy_keys = {f"{str(r['completed_at'])[:10]}|{r['subject']}" for r in legacy_rows}

    sessions = []
    for g in groups:
        first = first_by_id[g['first_id']]
        conv_id = first['session_id'] or None
        sessions.append({
            'key':           g['conv_key'],
            'session_id':    conv_id,
            'date':          first['session_date'],
            'subject':       first['subject'],
            'difficulty':    first['difficulty'],
            'unit':          first['unit'],
            'topic':         topic_by_conv_id.get(conv_id) if conv_id else None,
            'message_count': g['message_count'],
            'completed':     (conv_id in completed_conv_ids) if conv_id else (g['conv_key'] in completed_legacy_keys),
        })
    return {'sessions': sessions, 'has_more': has_more}


def get_history_messages(user_id, key):
    """1つの会話の中身（古い順）。key は get_history_page が返した 'key'。見つからなければ空のリスト"""
    key = (key or '').strip()
    if not key:
        return []
    with get_db() as conn:
        if '|' in key:
            session_date, subject = key.split('|', 1)
            rows = conn.execute(
                'SELECT role, message FROM conversation_logs '
                "WHERE user_id = ? AND (session_id IS NULL OR session_id = '') "
                'AND session_date = ? AND subject = ? ORDER BY id',
                (user_id, session_date, subject)
            ).fetchall()
        else:
            rows = conn.execute(
                'SELECT role, message FROM conversation_logs WHERE user_id = ? AND session_id = ? ORDER BY id',
                (user_id, key)
            ).fetchall()
    return [{'role': r['role'], 'message': r['message']} for r in rows]


# ========================================
# セッション完了の記録 ＋ ナレッジギャップ自動分析
# ========================================
def save_analysis(user_id, subject, analysis, today):
    """分析結果を knowledge_gaps / topic_progress に保存する"""
    with get_db() as conn:
        for g in analysis['gaps']:
            # 同じ弱点が未解決のまま残っていれば重複登録しない
            dup = conn.execute(
                "SELECT id FROM knowledge_gaps WHERE user_id = ? AND subject = ? AND topic = ? AND gap_type = ? AND status != 'resolved'",
                (user_id, subject, analysis['topic'], g['gap_type'])
            ).fetchone()
            if dup:
                continue
            conn.execute(
                'INSERT INTO knowledge_gaps (user_id, subject, topic, gap_type, description, evidence, suggested_question, session_date) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                (user_id, subject, analysis['topic'], g['gap_type'],
                 g['description'], g.get('evidence', ''), g['suggested_question'], today)
            )
        conn.execute(
            'INSERT INTO topic_progress (user_id, subject, topic, understanding, sessions_count, last_studied) '
            'VALUES (?, ?, ?, ?, 1, ?) '
            'ON CONFLICT(user_id, subject, topic) '
            'DO UPDATE SET understanding = excluded.understanding, '
            # テーブル名を付けて書く。付けないとPostgresでは「更新前の値」と「入れようとした値」のどちらか
            # 曖昧だとしてエラーになり、同じ処理内の苦手の保存も取り消されてしまう（SQLiteは許すので気づきにくい）
            '              sessions_count = topic_progress.sessions_count + 1, '
            '              last_studied = excluded.last_studied',
            (user_id, subject, analysis['topic'], analysis['understanding_score'], today)
        )
        conn.commit()
