# -*- coding: utf-8 -*-
"""未成年の利用者の扱い（生まれた年と月から年齢を計算し、18歳未満には保護者の同意を求める）。

- 生まれた「日」は聞かない。年齢は保存せず、毎回、生まれた年と月から計算する
- 誕生日が月のどこかは分からないので、安全側に倒して「誕生月が終わるまでは、まだその歳になっていない」とみなす
  例: 2008年12月生まれ → 2026年12月中は17歳（18歳未満）、2027年1月から18歳
- 日付は日本時間（core.today_jst）で数える
"""
ADULT_AGE = 18
MIN_AGE = 6          # これより下は入力の間違いとみなす（小学生以上を想定）
MAX_AGE = 100


def age_in_years(birth_year, birth_month, today):
    """満年齢（誕生月の間は、まだ誕生日が来ていないものとして数える）"""
    age = today.year - birth_year
    if today.month <= birth_month:
        age -= 1
    return age


def is_minor(birth_year, birth_month, today):
    return age_in_years(birth_year, birth_month, today) < ADULT_AGE


def parse_birth(year, month, today):
    """入力された生まれた年と月を確かめる。正しければ (年, 月)、だめなら ValueError（画面に出す文）"""
    try:
        birth_year, birth_month = int(year), int(month)
    except (TypeError, ValueError):
        raise ValueError('生まれた年と月を選んでください')
    if not 1 <= birth_month <= 12:
        raise ValueError('生まれた月を選んでください')
    if (birth_year, birth_month) > (today.year, today.month):
        raise ValueError('生まれた年と月を確認してください')
    age = age_in_years(birth_year, birth_month, today)
    if age < MIN_AGE or age > MAX_AGE:
        raise ValueError('生まれた年と月を確認してください')
    return birth_year, birth_month


def needs_birth_info(user_row):
    """生まれた年と月をまだ聞いていない生徒か（先生アカウントには聞かない）"""
    return bool(user_row) and user_row['role'] == 'student' and not user_row['birth_year']


def guardian_ok(birth_year, birth_month, guardian_consent, today):
    """18歳未満なら保護者の同意が必要。同意が必要なのに無ければ False"""
    return (not is_minor(birth_year, birth_month, today)) or bool(guardian_consent)



# 18歳未満を受け付けていないとき（ALLOW_MINORS=false）の案内
MINORS_CLOSED_MESSAGE = '現在は18歳以上の方のみご利用いただけます。準備ができしだい、18歳未満の方にもご案内します'


def is_minor_user(user_row, today):
    """登録済みの利用者が18歳未満か（生まれた年と月が分からなければ False。先生は False）"""
    if not user_row or user_row['role'] != 'student' or not user_row['birth_year']:
        return False
    return is_minor(user_row['birth_year'], user_row['birth_month'], today)
