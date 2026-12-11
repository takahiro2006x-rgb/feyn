# -*- coding: utf-8 -*-
"""公開前チェック。デプロイの前に実行する。

  py scripts/check_before_deploy.py

LP・利用規約・プライバシーポリシー・特商法の表記を調べて、公開してはいけない状態のものを一覧にする。
1つでも「要対応」があれば終了コード1で終わる（「注意」だけなら0）。

要対応:
- 【 】で囲んだ、まだ埋まっていない所（【要確認】【事業者名】など）
- example.com などのダミーのメールアドレス・URL
- 「下書き」「雛形」の表記
- 設定の組み合わせの間違い: ALLOW_MINORS=true なのに AI_PROVIDER=gemini（このままだとアプリが起動しない）、
  AI_PROVIDER が知らない値、AI_MODELS_<提供元> にほかの提供元のモデル名がある（そのモデルは使われない）
- データベース（Supabase）の public のテーブルに、RLS がオフのものがある（DATABASE_URL があるときだけ調べる）
注意（失敗にはしない）:
- 相談の送り先（環境変数 CONTACT_EMAIL）が未設定で、LPの相談ボタンが「準備中」になっている
- ALLOW_MINORS=true なのに、その提供元のAPIキーがこの環境に無い（本番は Render の Environment を確かめる）
- AI_PROVIDER を gemini 以外にしたのに、その提供元のAPIキーがこの環境に無い（会話を始められない）
- 「使った人の声」が、まだ data-placeholder 付き（＝表示されない）のまま

- LPは、実際に配信するときと同じ処理（landing_render.render_landing）で作ってから調べる。
  そのため CONTACT_EMAIL は、このスクリプトを実行した環境（シェル・.env）の値を見る。
  本番の値は Render の Environment に設定されているかを別に確認すること。
- AIには触れない（アプリ本体は読み込まない）。DBは、DATABASE_URL があるときに RLS の状態を読むだけ（何も書き換えない）。
- pytest には入れていない（公開前の今は【要確認】が残っているのが正しい状態のため）。
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, '.env'))
except ImportError:
    pass

import ai_config  # noqa: E402
import landing_render  # noqa: E402

FILL_IN = re.compile(r'【[^】]{0,60}】')
DUMMY_ADDRESS = re.compile(
    r'[\w.+-]*@?[\w-]*\.?(?:example\.(?:com|net|org)|[\w-]+\.(?:test|invalid))\b', re.IGNORECASE)
DRAFT = re.compile(r'下書き|雛形')
COMMENT = re.compile(r'<!--.*?-->', re.DOTALL)
STYLE = re.compile(r'<style[^a-z-].*?</style>', re.DOTALL)
PLACEHOLDER_SECTION = re.compile(r'<(section|div|aside)\b[^>]*\bdata-placeholder\b[^>]*>.*?</\1>', re.DOTALL)


def _blank(match):
    """見えない部分を消すが、行番号がずれないよう改行は残す"""
    return '\n' * match.group(0).count('\n')


def pages():
    yield 'LP（/landing）', landing_render.render_landing()
    # 規約は、配信のときと同じ出し分け（ALLOW_MINORS）をしてから調べる
    yield '利用規約（/terms）', landing_render.render_legal('terms.html')
    yield 'プライバシーポリシー（/privacy）', landing_render.render_legal('privacy.html')
    with open(os.path.join(ROOT, 'tokushoho.html'), encoding='utf-8') as f:
        yield '特定商取引法の表記（/tokushoho）', f.read()


BILLING_PENDING = ('data-billing-pending', '有料プランは準備中')


def check(name, text, environ=None):
    errors, warnings = [], []
    # 有料プランを出す（BILLING_ENABLED=true）のに、規約・特商法の表記が「有料プランは準備中」のまま
    if ai_config.billing_enabled(os.environ if environ is None else environ) and any(m in text for m in BILLING_PENDING):
        errors.append('BILLING_ENABLED=true ですが、このページは「有料プランは準備中」のまま。'
                      '料金・自動更新・返金（特商法の表記は販売事業者・価格・支払い方法など）を書いてから有料プランを出す')
    if 'contact-pending' in text and 'id="contactBtn"' not in text:
        warnings.append('相談の送り先（CONTACT_EMAIL）が未設定、またはダミーのアドレス。LPの相談ボタンは「準備中」と表示される')
    for m in PLACEHOLDER_SECTION.finditer(text):
        if '【' in m.group(0):
            warnings.append('「使った人の声」が data-placeholder 付きのまま（中身が【要確認】のダミーなので表示されない）')
    # 利用者に見えない所（HTMLのコメント・CSS・表示されない声のセクション）は数えない
    visible = COMMENT.sub(_blank, text)
    visible = STYLE.sub(_blank, visible)   # CSS（コメントを含む）は画面に出ない
    visible = PLACEHOLDER_SECTION.sub(_blank, visible)
    for no, line in enumerate(visible.splitlines(), 1):
        plain = re.sub(r'<[^>]+>', '', line).strip()
        # アドレスはリンク（href）の中にも隠れるので、タグを消す前の行も調べる
        for label, pattern, src in [('未記入', FILL_IN, plain), ('ダミーのアドレス', DUMMY_ADDRESS, line),
                                    ('下書きの表記', DRAFT, plain)]:
            for m in pattern.finditer(src):
                errors.append(f'{no}行目 [{label}] {m.group(0)}　…{src[max(0, m.start() - 20):m.end() + 20].strip()}…')
    return errors, warnings


def check_settings(environ=None):
    """AI_PROVIDER・ALLOW_MINORS・BILLING_ENABLED の組み合わせを確かめる。戻り値は (要対応, 注意, いまの設定の説明)"""
    environ = os.environ if environ is None else environ
    errors, warnings = [], []
    try:
        provider = ai_config.provider(environ)
    except ai_config.ConfigError as e:
        return [str(e)], [], 'AI_PROVIDER の値が正しくありません'
    allow = ai_config.allow_minors(environ)
    billing = ai_config.billing_enabled(environ)
    try:
        ai_config.check_settings(provider, allow)
    except ai_config.ConfigError as e:
        errors.append(str(e))
    # AI_MODELS_<提供元> に、ほかの提供元のモデル名がある（アプリはそのモデルを使わないが、設定の間違い）
    rejected = ai_config.rejected_models_message(provider, environ)
    if rejected:
        errors.append(rejected)
    if allow and not ai_config.has_api_key(provider, environ):
        warnings.append(f'ALLOW_MINORS=true ですが、{ai_config.API_KEY_ENV[provider]} がこの環境にありません'
                        '（本番では Render の Environment に入っているかを確かめる）')
    elif provider != ai_config.DEFAULT_PROVIDER and not ai_config.has_api_key(provider, environ):
        # 提供元を切り替えたのにキーが無いと、起動はするが会話がすべて失敗する
        warnings.append(f'AI_PROVIDER={provider} ですが、{ai_config.API_KEY_ENV[provider]} がこの環境にありません'
                        '（このままだと会話を始められない。本番では Render の Environment を確かめる）')
    summary = (f'AI_PROVIDER={provider}・ALLOW_MINORS={"true" if allow else "false"}'
               f'（{"18歳未満も使える" if allow else "18歳以上だけ"}）・'
               f'BILLING_ENABLED={"true" if billing else "false"}（{"有料プランを出す" if billing else "有料プランを出さない"}）')
    return errors, warnings, summary


def _database_url(environ):
    url = (environ.get('DATABASE_URL') or '').strip()
    if len(url) >= 2 and url[0] == url[-1] and url[0] in ('"', "'"):
        url = url[1:-1].strip()
    return url


def check_database(environ=None, connect=None):
    """本番のデータベース（Supabase）で、RLS がオフの public のテーブルがないか。戻り値は (要対応, 注意, 説明)。
    DATABASE_URL がこの環境にないとき（手元の SQLite）は調べない。読むだけで、何も書き換えない"""
    environ = os.environ if environ is None else environ
    url = _database_url(environ)
    if not url.startswith(('postgres://', 'postgresql://')):
        return [], [], 'DATABASE_URL（Postgres）がこの環境にないので、調べていません（本番のDBを調べるときは DATABASE_URL を入れて実行する）'
    import db
    try:
        if connect is None:
            import psycopg2
            import psycopg2.extras
            conn = psycopg2.connect(url, connect_timeout=10)
            cursor_factory = psycopg2.extras.RealDictCursor
        else:
            conn, cursor_factory = connect(url), None
        try:
            cur = conn.cursor(cursor_factory=cursor_factory) if cursor_factory else conn.cursor()
            cur.execute(db.TABLES_WITHOUT_RLS_SQL)
            names = [row['tablename'] for row in cur.fetchall()]
        finally:
            conn.close()
    except Exception as e:
        return [], [f'データベースにつなげず、RLS を調べられませんでした（{type(e).__name__}）'], 'RLS: 調べられなかった'
    errors = [f'public.{name} の RLS がオフ（Supabase の自動のAPIから読み書きできてしまう。'
              'アプリを起動し直すとオンになる。すぐ直すなら SQL Editor で '
              f'ALTER TABLE public."{name}" ENABLE ROW LEVEL SECURITY;）' for name in names]
    return errors, [], 'RLS: public のテーブルをすべて調べた'


def main():
    total_errors = total_warnings = 0
    print('公開前チェック')
    print('=' * 60)
    errors, warnings, summary = check_settings()
    total_errors += len(errors)
    total_warnings += len(warnings)
    mark = 'OK' if not errors and not warnings else ('要対応' if errors else '注意')
    print(f'\n■ 設定（この環境の環境変数・.env）: {mark}')
    print(f'  {summary}')
    for e in errors:
        print(f'  ✗ {e}')
    for w in warnings:
        print(f'  △ {w}')
    errors, warnings, summary = check_database()
    total_errors += len(errors)
    total_warnings += len(warnings)
    mark = 'OK' if not errors and not warnings else ('要対応' if errors else '注意')
    if '調べていません' in summary:
        mark = '調べていない'
    print(f'\n■ データベース（RLS）: {mark}')
    print(f'  {summary}')
    for e in errors:
        print(f'  ✗ {e}')
    for w in warnings:
        print(f'  △ {w}')
    for name, text in pages():
        errors, warnings = check(name, text)
        total_errors += len(errors)
        total_warnings += len(warnings)
        mark = 'OK' if not errors and not warnings else ('要対応' if errors else '注意')
        print(f'\n■ {name}: {mark}（要対応 {len(errors)}件・注意 {len(warnings)}件）')
        for e in errors:
            print(f'  ✗ {e}')
        for w in warnings:
            print(f'  △ {w}')
    print('\n' + '=' * 60)
    if total_errors:
        print(f'要対応が {total_errors} 件あります。埋めてから公開してください（注意 {total_warnings} 件）。')
        return 1
    print(f'要対応はありません（注意 {total_warnings} 件）。')
    return 0


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
