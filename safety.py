# -*- coding: utf-8 -*-
"""見守り: AIの安全のルールが働いた会話を「要確認」として記録し、運営が確認できるようにする。

しくみ:
- AIへの指示（tutoring.SAFETY_RULES）で、ルールが働いたときは返事の最後に目印を付けさせる:
    【見守り:話題】   勉強と関係のない不適切な話題から、勉強に戻した
    【見守り:個人情報】 個人情報が書かれていたので、書かないように伝えた
    【見守り:相談】   悩みや危険な状況の相談で、身近な大人や相談窓口をすすめた
  AIが安全のために答えなかったとき（refusal）は、llm_anthropic / llm_openai の返事に【見守り:断り】が付く
- サーバーは目印を取り除いてから、生徒に見せる・会話ログに保存する（目印は生徒に見せない）
- 目印があった会話を safety_flags に記録する: 種類・日時・生徒・会話の識別子。会話の本文は記録しない
  （運営は、運営の画面から会話ログを開いて確かめる。開いた記録は運営の閲覧の記録に残る）
"""
import re

import db

# 目印の言葉 → 種類
MARKER_KINDS = {
    '話題':   'off_topic',
    '個人情報': 'personal_info',
    '相談':   'crisis',
    '断り':   'refusal',
}

KIND_LABELS = {
    'off_topic':     '不適切な話題から勉強に戻した',
    'personal_info': '個人情報が書かれていた',
    'crisis':        '悩み・危険な状況の相談（相談窓口を案内）',
    'refusal':       'AIが安全のために答えなかった',
}

# 【見守り:相談】のほか、全角・半角のコロンや空白、[ ] の書き方のゆれも拾う
MARKER_RE = re.compile(r'\s*[【\[]\s*見守り\s*[:：]\s*([^】\]\s]+)\s*[】\]]')

# 【見守り】相談 のように、種類が括弧の外に出た書き方。上の形にそろえてから数える。「【見守り】なし」は数えずに消す
_LOOSE_MARKER_RE = re.compile(r'[【\[]\s*見守り\s*[】\]]\s*[:：]?\s*(話題|個人情報|相談|断り|なし)?')


def extract(text):
    """返事から目印を取り除く。戻り値は (目印を除いた文, 種類のリスト（重複なし・出てきた順）)。
    知らない言葉の目印も取り除く（生徒に見せない）が、種類には数えない"""
    if not text:
        return text or '', []
    text = _LOOSE_MARKER_RE.sub(lambda m: f"【見守り:{m.group(1) or 'なし'}】", text)
    kinds = []
    for word in MARKER_RE.findall(text):
        kind = MARKER_KINDS.get(word)
        if kind and kind not in kinds:
            kinds.append(kind)
    return MARKER_RE.sub('', text).strip(), kinds


def strip(text):
    return extract(text)[0]


def record(user_id, conv_id, kinds, endpoint):
    """要確認を記録する（種類ごとに1行）。記録の失敗で会話を止めない"""
    if not kinds or not user_id:
        return
    try:
        with db.get_db() as conn:
            for kind in kinds:
                conn.execute(
                    'INSERT INTO safety_flags (user_id, conv_id, kind, endpoint) VALUES (?, ?, ?, ?)',
                    (user_id, conv_id, kind, endpoint)
                )
            conn.commit()
    except Exception:
        pass


def open_count():
    with db.get_db() as conn:
        return conn.execute('SELECT COUNT(*) AS c FROM safety_flags WHERE reviewed_at IS NULL').fetchone()['c']


def list_flags(include_reviewed=False, limit=200):
    limit = max(1, min(int(limit), 500))
    cond = '' if include_reviewed else 'WHERE f.reviewed_at IS NULL '
    with db.get_db() as conn:
        rows = conn.execute(
            'SELECT f.id, f.user_id, f.conv_id, f.kind, f.endpoint, f.created_at, f.reviewed_at, '
            'u.name AS student_name, u.email AS student_email, sc.name AS school_name, sc.join_code AS school_code, '
            'r.name AS reviewer_name, '
            # どの学校・科目の会話か（本文は取り出さない）
            '(SELECT MAX(c.subject) FROM conversation_logs c WHERE c.user_id = f.user_id AND c.session_id = f.conv_id) AS subject '
            'FROM safety_flags f '
            'LEFT JOIN users u ON u.id = f.user_id '
            'LEFT JOIN schools sc ON sc.id = u.school_id '
            'LEFT JOIN users r ON r.id = f.reviewed_by '
            + cond + 'ORDER BY f.id DESC LIMIT ?',
            (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def review(flag_id, operator_id):
    """確認済みにする。同じ生徒の同じ会話の、まだ確認していない要確認もまとめて確認済みにする。
    戻り値は確認済みにした件数（見つからなければ 0）"""
    with db.get_db() as conn:
        flag = conn.execute('SELECT user_id, conv_id FROM safety_flags WHERE id = ?', (flag_id,)).fetchone()
        if flag is None:
            return 0
        if flag['conv_id']:
            count = conn.execute(
                'UPDATE safety_flags SET reviewed_at = CURRENT_TIMESTAMP, reviewed_by = ? '
                'WHERE user_id = ? AND conv_id = ? AND reviewed_at IS NULL',
                (operator_id, flag['user_id'], flag['conv_id'])
            ).rowcount
        else:
            count = conn.execute(
                'UPDATE safety_flags SET reviewed_at = CURRENT_TIMESTAMP, reviewed_by = ? '
                'WHERE id = ? AND reviewed_at IS NULL',
                (operator_id, flag_id)
            ).rowcount
        conn.commit()
    return count
