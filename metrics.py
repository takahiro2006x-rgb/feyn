# -*- coding: utf-8 -*-
"""利用状況の計測と集計: イベントの記録、LP・AIの費用・テスター・利用状況・つまずきマップ。

ほかのファイルからは core を通して使う（core.py がまとめて読み込む）。
"""
from datetime import datetime, timedelta, timezone

import ai_config
from ai_clients import ALL_MODELS
from dates import _as_utc_datetime, to_jst_date, to_jst_str, today_jst
from db import get_db
from settings import AI_PROVIDER

# ========================================
# 利用状況の計測
# ========================================
# 記録するのは「何が起きたか」だけ。会話本文・名前・メールアドレスなど、個人を特定できる内容は入れない。
# user_id はアプリ内の番号で、アカウント削除のときに一緒に消す。
EVENT_TYPES = {
    'signup',                  # 生徒の新規登録
    'conversation_started',    # 会話を始めた（mode: normal / review / assignment / photo / topic）
    'conversation_turn',       # 生徒が1回返信した（turn: 何往復目か）
    'conversation_completed',  # Feynが納得して会話が終わった（turn: 何往復で終わったか）
    'life_blocked',            # 無料プランのライフ切れで始められなかった
    'subscription_started',    # 無料 → 有料になった
    'subscription_ended',      # 有料 → 無料に戻った（解約・支払い失敗など）
    # 紹介ページ（LP）の効果測定。誰が見た・押したかは記録しない（user_id は入れない）
    'lp_view',                 # LPが表示された（ログイン中の人は数えない）
    'lp_cta_click',            # LPの「無料で始める」が押された（mode: どのボタンか → LP_CTA_PLACES）
    'lp_contact_click',        # LPの先生向け「導入について相談する」が押された
}

# LPの「無料で始める」ボタンの場所（events.mode に入れる値）
LP_CTA_PLACES = {'header', 'hero', 'board', 'price', 'final', 'sticky'}


def compute_lp_metrics(days=30, now=None):
    """LPの表示回数と、ボタンごとのクリック回数（直近 days 日）。
    確認の例: py -c "import core; print(core.compute_lp_metrics())"
    """
    days = max(1, min(int(days), 365))
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=days)).strftime('%Y-%m-%d %H:%M:%S')   # DBの時刻はUTC
    with get_db() as conn:
        rows = conn.execute(
            "SELECT event_type, mode, COUNT(*) AS cnt FROM events "
            "WHERE event_type IN ('lp_view', 'lp_cta_click', 'lp_contact_click') AND created_at >= ? "
            'GROUP BY event_type, mode',
            (since,)
        ).fetchall()
    views = sum(r['cnt'] for r in rows if r['event_type'] == 'lp_view')
    clicks = {place: 0 for place in sorted(LP_CTA_PLACES)}
    for r in rows:
        if r['event_type'] == 'lp_cta_click' and r['mode'] in clicks:
            clicks[r['mode']] += r['cnt']
    total_clicks = sum(clicks.values())
    return {
        'days': days,
        'views': views,
        'cta_clicks': clicks,
        'cta_clicks_total': total_clicks,
        'cta_click_rate': round(total_clicks / views, 3) if views else None,
        'contact_clicks': sum(r['cnt'] for r in rows if r['event_type'] == 'lp_contact_click'),
    }


def compute_ai_costs(days=30, now=None):
    """運営の画面用: 直近 days 日のAIの使用量と概算の費用（円）を、提供元・モデルごとにまとめる。
    トークン数を記録し始める前の呼び出し（トークン数が NULL）は数えない。
    1会話あたりの費用 = その提供元の費用の合計 ÷ 記録のある会話の数（ヒント・答え・分析も含む）"""
    days = max(1, min(int(days), 365))
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=days)).strftime('%Y-%m-%d %H:%M:%S')   # DBの時刻はUTC
    with get_db() as conn:
        rows = conn.execute(
            'SELECT provider, model, COUNT(*) AS calls, SUM(input_tokens) AS input_tokens, '
            'SUM(output_tokens) AS output_tokens, SUM(cache_write_tokens) AS cache_write_tokens, '
            'SUM(cache_read_tokens) AS cache_read_tokens FROM api_calls '
            'WHERE success = 1 AND input_tokens IS NOT NULL AND created_at >= ? '
            'GROUP BY provider, model',
            (since,)
        ).fetchall()
        conv_rows = conn.execute(
            'SELECT provider, COUNT(DISTINCT conv_id) AS conversations FROM api_calls '
            'WHERE success = 1 AND input_tokens IS NOT NULL AND conv_id IS NOT NULL AND created_at >= ? '
            'GROUP BY provider',
            (since,)
        ).fetchall()
    conversations = {r['provider']: r['conversations'] for r in conv_rows}
    providers = {}
    for r in rows:
        name = r['provider'] or ai_config.provider_of_model(r['model'])
        p = providers.setdefault(name, {
            'provider': name, 'label': ai_config.PROVIDER_LABELS.get(name, name),
            'calls': 0, 'input_tokens': 0, 'output_tokens': 0, 'cache_read_tokens': 0, 'cost_yen': 0.0,
            'cost_complete': True, 'models': [],
        })
        cache_write = int(r['cache_write_tokens'] or 0)
        cache_read = int(r['cache_read_tokens'] or 0)
        cost = ai_config.estimate_cost_yen(r['model'], r['input_tokens'], r['output_tokens'],
                                           cache_write_tokens=cache_write, cache_read_tokens=cache_read)
        # 入力トークンは、キャッシュの書き込み・読み込みも含めた全部（画面では「うちキャッシュから」を別に出す）
        all_input = int(r['input_tokens'] or 0) + cache_write + cache_read
        p['calls'] += r['calls']
        p['input_tokens'] += all_input
        p['cache_read_tokens'] += cache_read
        p['output_tokens'] += int(r['output_tokens'] or 0)
        if cost is None:
            p['cost_complete'] = False   # 料金の分からないモデルがある（Groq など）
        else:
            p['cost_yen'] += cost
        p['models'].append({
            'model': r['model'], 'calls': r['calls'],
            'input_tokens': all_input, 'cache_read_tokens': cache_read, 'output_tokens': int(r['output_tokens'] or 0),
            'cost_yen': None if cost is None else round(cost, 2),
        })
    result = []
    for name, p in sorted(providers.items()):
        convs = conversations.get(name, 0)
        p['conversations'] = convs
        p['cost_yen'] = round(p['cost_yen'], 2)
        # 料金の分からないモデルが混ざっていたら、1会話あたりは出さない（少なく見えてしまうため）
        p['cost_per_conversation_yen'] = round(p['cost_yen'] / convs, 2) if convs and p['cost_complete'] else None
        p['models'].sort(key=lambda m: -m['calls'])
        result.append(p)
    return {
        'days': days,
        'current_provider': AI_PROVIDER,
        'current_label': ai_config.PROVIDER_LABELS.get(AI_PROVIDER, AI_PROVIDER),
        'current_models': ALL_MODELS,
        'yen_per_usd': ai_config.yen_per_usd(),
        'providers': result,
    }


def compute_testers(today=None):
    """運営の画面用: テスター（〜@feyn.test で登録した生徒）ごとの使い方と、全体の数字。会話の本文は含めない。
    - 会話を始めた回数・完了した回数・最後に使った日は、利用状況の記録（events）から数える
    - 「別の日に2回目」は、会話を始めた日（日本時間）が2日以上あるか
    - 18歳未満かは、生まれた年と月から計算する（分からなければ None）"""
    import emails
    import minors
    today = today or today_jst()
    with get_db() as conn:
        users = conn.execute(
            'SELECT id, name, email, role, birth_year, birth_month, created_at FROM users '
            "WHERE role = 'student' AND LOWER(email) LIKE ? ORDER BY id",
            ('%@' + emails.TESTER_DOMAIN,)
        ).fetchall()
        ids = [u['id'] for u in users]
        events = []
        if ids:
            placeholders = ','.join('?' * len(ids))
            events = conn.execute(
                f'SELECT user_id, event_type, created_at FROM events WHERE user_id IN ({placeholders}) '
                "AND event_type IN ('conversation_started', 'conversation_completed', 'conversation_turn')",
                ids
            ).fetchall()
    stats = {uid: {'started': 0, 'completed': 0, 'days': set(), 'last': None} for uid in ids}
    for e in events:
        s = stats[e['user_id']]
        when = _as_utc_datetime(e['created_at'])
        if e['event_type'] == 'conversation_started':
            s['started'] += 1
            day = to_jst_date(e['created_at'])
            if day:
                s['days'].add(day)
        elif e['event_type'] == 'conversation_completed':
            s['completed'] += 1
        if when and (s['last'] is None or when > s['last']):
            s['last'] = when
    testers = []
    for u in users:
        s = stats[u['id']]
        minor = (minors.is_minor(u['birth_year'], u['birth_month'], today) if u['birth_year'] else None)
        testers.append({
            'id': u['id'], 'name': u['name'], 'email': u['email'], 'minor': minor,
            'registered_at': to_jst_str(u['created_at']),
            'started': s['started'], 'completed': s['completed'],
            'last_active': to_jst_str(s['last']) if s['last'] else None,
            'returned_another_day': len(s['days']) >= 2,
        })
    return {
        'domain': emails.TESTER_DOMAIN,
        'summary': {
            'registered': len(testers),
            'minors': sum(1 for t in testers if t['minor']),
            'completed_any': sum(1 for t in testers if t['completed'] > 0),
            'returned_another_day': sum(1 for t in testers if t['returned_another_day']),
        },
        'testers': testers,
    }


def log_event(event_type, user_id=None, conv_id=None, subject=None, mode=None, turn=None):
    """利用状況のイベントを1件記録する。記録の失敗で本来の処理を止めないよう、例外は外に出さない。
    DBの接続を自分で開くので、with get_db() の中からは呼ばないこと（接続を二重に使わないため）"""
    if event_type not in EVENT_TYPES:
        return
    try:
        with get_db() as conn:
            conn.execute(
                'INSERT INTO events (event_type, user_id, conv_id, subject, mode, turn) VALUES (?, ?, ?, ?, ?, ?)',
                (event_type, user_id, conv_id, subject, mode, turn)
            )
            conn.commit()
    except Exception:
        pass


# ========================================
# 先生・運営アカウントが見られる生徒の範囲
# ========================================
# 集計・CSVの関数は school_id で範囲を受け取る:
#   - 整数: その組織の生徒だけ
#   - None: 全組織の生徒（運営アカウントだけが使う）
#   - NOBODY_SCHOOL_ID: だれも対象にしない（DEFAULT にいる先生。どの生徒も見えない）
NOBODY_SCHOOL_ID = -1


def school_condition(column, school_id):
    """範囲の条件を (' AND 列 = ?', [値]) の形で返す。全組織（None）なら条件なし"""
    if school_id is None:
        return '', []
    return f' AND {column} = ?', [school_id]


# 始めてからこの時間が経っていない会話は「まだ続いているかもしれない」ので、離脱の集計に入れない
IN_PROGRESS_HOURS = 1


def compute_usage_metrics(school_id, days=30, now=None):
    """先生ダッシュボード用に、組織の生徒の利用状況を集計する（直近 days 日）"""
    days = max(1, min(int(days), 365))
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=days)).strftime('%Y-%m-%d %H:%M:%S')   # DBの時刻はUTC
    in_progress_after = now - timedelta(hours=IN_PROGRESS_HOURS)

    cond_u, params = school_condition('u.school_id', school_id)
    cond, _ = school_condition('school_id', school_id)
    with get_db() as conn:
        rows = conn.execute(
            'SELECT e.event_type, e.user_id, e.conv_id, e.mode, e.turn, e.created_at FROM events e '
            'JOIN users u ON u.id = e.user_id '
            "WHERE u.role = 'student' AND e.created_at >= ?" + cond_u,
            [since] + params
        ).fetchall()
        plan_rows = conn.execute(
            "SELECT subscription_status, COUNT(*) AS cnt FROM users WHERE role = 'student'" + cond
            + ' GROUP BY subscription_status',
            params
        ).fetchall()

    started = {}          # conv_id -> 始めた時刻
    completed = {}        # conv_id -> 何往復で終わったか
    max_turn = {}         # conv_id -> 何往復目まで進んだか
    modes = {}
    active_users, blocked_users = set(), set()
    counts = {t: 0 for t in EVENT_TYPES}
    for r in rows:
        counts[r['event_type']] = counts.get(r['event_type'], 0) + 1
        conv_id = r['conv_id']
        if r['event_type'] == 'conversation_started':
            active_users.add(r['user_id'])
            modes[r['mode'] or 'normal'] = modes.get(r['mode'] or 'normal', 0) + 1
            if conv_id:
                started[conv_id] = _as_utc_datetime(r['created_at'])
        elif r['event_type'] == 'conversation_turn' and conv_id:
            max_turn[conv_id] = max(max_turn.get(conv_id, 0), r['turn'] or 0)
        elif r['event_type'] == 'conversation_completed' and conv_id:
            completed[conv_id] = r['turn'] or 0
        elif r['event_type'] == 'life_blocked':
            blocked_users.add(r['user_id'])

    # 離脱: 始めたが終わっていない会話を、何往復目で止まったかで分ける（始めたばかりの会話は除く）
    dropout = {'0': 0, '1': 0, '2': 0, '3+': 0}
    in_progress = 0
    for conv_id, started_at in started.items():
        if conv_id in completed:
            continue
        if started_at and started_at > in_progress_after:
            in_progress += 1
            continue
        turn = max_turn.get(conv_id, 0)
        dropout['3+' if turn >= 3 else str(turn)] += 1

    finished_started = [c for c in started if c in completed]
    completed_turns = list(completed.values())
    plans = {r['subscription_status']: r['cnt'] for r in plan_rows}
    return {
        'days':                days,
        'since':               to_jst_str(since)[:10],
        'active_students':     len(active_users),
        'started':             len(started),
        'completed':           len(finished_started),
        'completion_rate':     round(len(finished_started) / len(started) * 100) if started else None,
        'in_progress':         in_progress,
        'dropout_by_turn':     dropout,
        'avg_turns_to_complete': round(sum(completed_turns) / len(completed_turns), 1) if completed_turns else None,
        'started_by_mode':     modes,
        'signups':             counts['signup'],
        'subscriptions_started': counts['subscription_started'],
        'subscriptions_ended': counts['subscription_ended'],
        'life_blocked':        counts['life_blocked'],
        'life_blocked_students': len(blocked_users),
        'plans':               {'free': plans.get('free', 0), 'active': plans.get('active', 0)},
    }


# ========================================
# つまずきマップ（テーマごとに、何割の生徒の苦手ノートに入っているか）
# ========================================
STUMBLE_MAP_LIMIT = 20


def compute_stumble_map(school_id, limit=STUMBLE_MAP_LIMIT):
    """組織の生徒について、苦手ノートに「未解決」で残っているテーマを、生徒の割合が高い順に返す。
    テーマ名は会話の分析時に既存の名前へそろえているので、それを単元のまとまりとして扱う"""
    cond_u, params = school_condition('u.school_id', school_id)
    cond, _ = school_condition('school_id', school_id)
    joined = "JOIN users u ON u.id = {col} WHERE u.role = 'student'" + cond_u
    with get_db() as conn:
        total = conn.execute(
            "SELECT COUNT(*) AS cnt FROM users WHERE role = 'student'" + cond, params
        ).fetchone()['cnt']
        gap_rows = conn.execute(
            'SELECT g.subject, g.topic, COUNT(DISTINCT g.user_id) AS students FROM knowledge_gaps g '
            + joined.format(col='g.user_id') + " AND g.status != 'resolved' GROUP BY g.subject, g.topic",
            params
        ).fetchall()
        studied_rows = conn.execute(
            'SELECT t.subject, t.topic, COUNT(DISTINCT t.user_id) AS students FROM topic_progress t '
            + joined.format(col='t.user_id') + ' GROUP BY t.subject, t.topic',
            params
        ).fetchall()

    studied = {(r['subject'], r['topic']): r['students'] for r in studied_rows}
    topics = []
    for r in gap_rows:
        topics.append({
            'subject':  r['subject'],
            'topic':    r['topic'],
            'students': r['students'],
            'studied':  max(studied.get((r['subject'], r['topic']), 0), r['students']),
            'rate':     round(r['students'] / total * 100) if total else 0,
        })
    topics.sort(key=lambda t: (-t['students'], t['subject'], t['topic']))
    return {'total_students': total, 'topics': topics[:limit], 'more': max(0, len(topics) - limit)}
