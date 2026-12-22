# -*- coding: utf-8 -*-
"""無料プランのライフ制: 消費・返却・時間での回復。

ほかのファイルからは core を通して使う（core.py がまとめて読み込む）。
"""
import threading
from datetime import datetime, timedelta

from db import get_db
from settings import BILLING_ENABLED

# 無料プランの生徒のライフ制（先生アカウント・有料プランは対象外）
# 新しい会話を開始するたびに1つ消費、0になると一定時間ごとに1つ回復する
MAX_LIVES = 3
LIFE_RECOVERY_HOURS = 2


def _lives_anchor(value):
    """回復タイマーの起点を、datetime.now()と比べられるdatetime（サーバー時刻・タイムゾーンなし）にする。
    SQLiteは文字列、Postgresはdatetimeで返ってくるので両方に対応する
    （文字列だけを想定して fromisoformat すると、本番のPostgresでエラーになる）"""
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value))
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt


def _recover_lives(lives, last_life_lost_at):
    """満タンでない間だけ進んでいる回復タイマーから、経過時間分のライフを回復させる。
    戻り値は (回復後のライフ数, 更新後のタイマー起点（ISO文字列） or 満タンならNone)。"""
    if lives >= MAX_LIVES or not last_life_lost_at:
        return MAX_LIVES, None

    anchor = _lives_anchor(last_life_lost_at)
    recovered = int((datetime.now() - anchor).total_seconds() // (LIFE_RECOVERY_HOURS * 3600))
    if recovered <= 0:
        return lives, anchor.isoformat()

    new_lives = min(MAX_LIVES, lives + recovered)
    if new_lives >= MAX_LIVES:
        return new_lives, None
    # 消費した回復分だけタイマーの起点を進める（余り時間は次の回復に引き継ぐ）
    new_anchor = anchor + timedelta(hours=LIFE_RECOVERY_HOURS * recovered)
    return new_lives, new_anchor.isoformat()


# gunicornはスレッドで同時に処理するので、ライフの「読んで→減らす/戻す」が重ならないようにする
# （連打で同時に2回始めたときに、1つ分しか減らない・マイナスになる、といったずれを防ぐ）
_lives_lock = threading.Lock()


def check_and_consume_life(user_id):
    """無料プランの生徒のライフを確認し、残っていれば1つ消費する。
    先生アカウントや有料プランは対象外。ライフが無ければエラーメッセージを返す（Noneなら開始可）。"""
    with _lives_lock, get_db() as conn:
        user = conn.execute(
            'SELECT role, subscription_status, lives, last_life_lost_at FROM users WHERE id = ?',
            (user_id,)
        ).fetchone()
        if not user or user['role'] != 'student' or user['subscription_status'] == 'active':
            return None

        lives, last_life_lost_at = _recover_lives(user['lives'], user['last_life_lost_at'])

        if lives <= 0:
            anchor = _lives_anchor(last_life_lost_at)
            remaining = anchor + timedelta(hours=LIFE_RECOVERY_HOURS) - datetime.now()
            minutes_left = max(1, int(remaining.total_seconds() // 60) + 1)
            conn.execute('UPDATE users SET lives = ?, last_life_lost_at = ? WHERE id = ?',
                         (lives, last_life_lost_at, user_id))
            conn.commit()
            message = f'ライフがなくなりました。あと{minutes_left}分で1つ回復します。'
            if BILLING_ENABLED:   # 有料プランを出していない間は、有料プランをすすめない
                message += '今すぐ続けるには、有料プランにアップグレードしてください。'
            return message

        was_full = lives >= MAX_LIVES
        new_lives = lives - 1
        new_anchor = datetime.now().isoformat() if was_full else last_life_lost_at
        conn.execute('UPDATE users SET lives = ?, last_life_lost_at = ? WHERE id = ?',
                     (new_lives, new_anchor, user_id))
        conn.commit()
    return None


def refund_life(user_id):
    """check_and_consume_life で消費したライフを1つ戻す（AIの呼び出しに失敗して会話を始められなかったとき用）。
    消費の対象外（先生・有料プラン）なら何もしない"""
    with _lives_lock, get_db() as conn:
        user = conn.execute(
            'SELECT role, subscription_status, lives, last_life_lost_at FROM users WHERE id = ?',
            (user_id,)
        ).fetchone()
        if not user or user['role'] != 'student' or user['subscription_status'] == 'active':
            return
        lives, last_life_lost_at = _recover_lives(user['lives'], user['last_life_lost_at'])
        new_lives = min(MAX_LIVES, lives + 1)
        # 満タンに戻ったら回復タイマーも止める（消費前の状態に戻す）
        new_anchor = None if new_lives >= MAX_LIVES else last_life_lost_at
        conn.execute('UPDATE users SET lives = ?, last_life_lost_at = ? WHERE id = ?',
                     (new_lives, new_anchor, user_id))
        conn.commit()


def get_lives_status(user_id):
    """フロント表示用に、現在のライフ数と次に回復するまでの秒数を返す。
    先生・有料プランはNoneを返し、フロントは「無制限」表示に切り替える。"""
    with get_db() as conn:
        user = conn.execute(
            'SELECT role, subscription_status, lives, last_life_lost_at FROM users WHERE id = ?',
            (user_id,)
        ).fetchone()
    if not user or user['role'] != 'student' or user['subscription_status'] == 'active':
        return None

    lives, last_life_lost_at = _recover_lives(user['lives'], user['last_life_lost_at'])
    next_recovery_seconds = None
    if lives < MAX_LIVES and last_life_lost_at:
        anchor = _lives_anchor(last_life_lost_at)
        remaining = anchor + timedelta(hours=LIFE_RECOVERY_HOURS) - datetime.now()
        next_recovery_seconds = max(0, int(remaining.total_seconds()))

    return {
        'lives': lives,
        'max_lives': MAX_LIVES,
        'next_recovery_seconds': next_recovery_seconds,
    }
