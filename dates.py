# -*- coding: utf-8 -*-
"""日付・時刻（日本時間）のヘルパー。

ほかのファイルからは core を通して使う（core.py がまとめて読み込む）。
"""
from datetime import date, datetime, timedelta, timezone

# --- 日付・時刻（日本時間） ---
# サーバー（Render）の時計はUTCなので、date.today() だと日本時間の0〜9時が「前日」扱いになる。
# 学習日・復習日・連続学習日数など、利用者に見える「日付」はすべて日本時間で数える。
JST = timezone(timedelta(hours=9))


def today_jst():
    return datetime.now(JST).date()


def today_jst_str():
    return today_jst().isoformat()


def _as_utc_datetime(value):
    """DBの CURRENT_TIMESTAMP（UTCで記録される）を、タイムゾーン付きのdatetimeにする。
    SQLiteは 'YYYY-MM-DD HH:MM:SS' の文字列、Postgresはdatetimeで返ってくるので両方に対応する"""
    if not value:
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
        return None
    else:
        try:
            dt = datetime.fromisoformat(str(value).strip().replace('Z', '+00:00'))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def to_jst_date(value):
    """DBに記録された時刻（UTC）が、日本時間で何日にあたるか"""
    dt = _as_utc_datetime(value)
    return dt.astimezone(JST).date() if dt else None


def to_jst_str(value):
    """DBに記録された時刻（UTC）を、画面表示用の日本時間 'YYYY-MM-DD HH:MM' にする"""
    dt = _as_utc_datetime(value)
    return dt.astimezone(JST).strftime('%Y-%m-%d %H:%M') if dt else None


def _as_utc(value):
    """created_at（SQLiteは文字列、Postgresはdatetime。どちらもUTC）を、タイムゾーン付きのdatetimeにする"""
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError:
            return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value
