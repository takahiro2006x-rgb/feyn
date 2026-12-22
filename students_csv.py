# -*- coding: utf-8 -*-
"""先生がダウンロードする生徒一覧の CSV。

ほかのファイルからは core を通して使う（core.py がまとめて読み込む）。
"""
from dates import _as_utc_datetime, to_jst_str
from db import get_db
from metrics import school_condition
from settings import SUBJECTS

# ========================================
# 先生向けCSV出力（生徒ごとの進捗・クリア数。会話本文は含めない）
# ========================================
CSV_FORMULA_PREFIXES = ('=', '+', '-', '@', '\t', '\r')


def csv_safe(value):
    """Excelで開いたときに、=や+で始まる文字（ニックネームなど）が数式として実行されないようにする"""
    if value is None:
        return ''
    text = str(value)
    if text.startswith(CSV_FORMULA_PREFIXES):
        return "'" + text
    return text


def build_students_csv_rows(school_id, with_school_name=False):
    """組織の生徒ごとに1行の、CSV用の行（見出し行を含む）を返す。
    with_school_name=True（運営アカウント用）なら、先頭に「組織」の列を付ける"""
    cond_u, params = school_condition('u.school_id', school_id)
    student_filter = "JOIN users u ON u.id = {col} WHERE u.role = 'student'" + cond_u
    with get_db() as conn:
        students = conn.execute(
            'SELECT u.id, u.name, u.email, u.created_at, u.last_login, u.subscription_status, '
            'sc.name AS school_name, sc.join_code AS school_join_code FROM users u '
            'LEFT JOIN schools sc ON sc.id = u.school_id '
            "WHERE u.role = 'student'" + cond_u + ' ORDER BY u.id',
            params
        ).fetchall()
        clears = conn.execute(
            'SELECT s.user_id, s.subject, COUNT(*) AS cnt, MAX(s.completed_at) AS last_at FROM session_logs s '
            + student_filter.format(col='s.user_id') + ' GROUP BY s.user_id, s.subject',
            params
        ).fetchall()
        topics = conn.execute(
            'SELECT t.user_id, AVG(t.understanding) AS avg_understanding, COUNT(*) AS cnt FROM topic_progress t '
            + student_filter.format(col='t.user_id') + ' GROUP BY t.user_id',
            params
        ).fetchall()
        gaps = conn.execute(
            'SELECT g.user_id, g.status, COUNT(*) AS cnt FROM knowledge_gaps g '
            + student_filter.format(col='g.user_id') + ' GROUP BY g.user_id, g.status',
            params
        ).fetchall()
        assignments = conn.execute(
            'SELECT a.student_id, a.status, COUNT(*) AS cnt FROM assignments a '
            + student_filter.format(col='a.student_id') + ' GROUP BY a.student_id, a.status',
            params
        ).fetchall()

    clears_by = {}
    last_by = {}
    for r in clears:
        clears_by.setdefault(r['user_id'], {})[r['subject']] = r['cnt']
        last = _as_utc_datetime(r['last_at'])
        if last and (r['user_id'] not in last_by or last > last_by[r['user_id']]):
            last_by[r['user_id']] = last
    topics_by = {r['user_id']: r for r in topics}
    gaps_by = {}
    for r in gaps:
        key = 'resolved' if r['status'] == 'resolved' else 'open'
        gaps_by.setdefault(r['user_id'], {'open': 0, 'resolved': 0})[key] += r['cnt']
    assign_by = {}
    for r in assignments:
        key = 'completed' if r['status'] == 'completed' else 'open'
        assign_by.setdefault(r['student_id'], {'open': 0, 'completed': 0})[key] += r['cnt']

    header = (['生徒ID', 'ニックネーム', 'メールアドレス', 'プラン', '登録日時', '最終ログイン', '最終学習',
               '総クリア数'] + [f'{s}クリア数' for s in SUBJECTS]
              + ['理解度の平均(0-100)', '学習したテーマ数', '苦手（未解決）', '苦手（解決済み）',
                 '課題（未完了）', '課題（完了）'])
    if with_school_name:
        header = ['組織'] + header
    rows = [header]
    for st in students:
        sid = st['id']
        per_subject = clears_by.get(sid, {})
        topic = topics_by.get(sid)
        # round() は 70.5 を 70 にする（偶数への丸め）ので、一般的な四捨五入にする
        avg = int(float(topic['avg_understanding']) + 0.5) if topic and topic['avg_understanding'] is not None else ''
        g = gaps_by.get(sid, {'open': 0, 'resolved': 0})
        a = assign_by.get(sid, {'open': 0, 'completed': 0})
        last = last_by.get(sid)
        school_cells = []
        if with_school_name:
            school_cells = ['（どこにも入っていない）' if st['school_join_code'] == 'DEFAULT'
                            else csv_safe(st['school_name'])]
        rows.append(school_cells + [
            sid, csv_safe(st['name']), csv_safe(st['email']),
            '有料' if st['subscription_status'] == 'active' else '無料',
            to_jst_str(st['created_at']) or '', to_jst_str(st['last_login']) or '',
            to_jst_str(last) or '',
            sum(per_subject.values()),
        ] + [per_subject.get(s, 0) for s in SUBJECTS] + [
            avg, topic['cnt'] if topic else 0, g['open'], g['resolved'], a['open'], a['completed'],
        ])
    return rows
