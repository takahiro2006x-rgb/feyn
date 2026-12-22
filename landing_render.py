# -*- coding: utf-8 -*-
"""LP（landing.html）を返すときの差し替え。DBにもAIにも触れないので、公開前チェックのスクリプトからも使える。

- 相談ボタンの送り先は環境変数 CONTACT_EMAIL。
  未設定・ダミー（example.com など）・形がおかしいときは None → LPには「準備中」の文のまま出す
"""
import html
import os
import re
from urllib.parse import quote

ROOT = os.path.dirname(os.path.abspath(__file__))
LANDING_PATH = os.path.join(ROOT, 'landing.html')

_CONTACT_EMAIL_RE = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+')
# 例示用・テスト用のドメイン（RFC 2606 / 6761）
_DUMMY_DOMAIN_RE = re.compile(
    r'(?:^|\.)(?:example\.(?:com|net|org)|[^.]+\.(?:example|test|invalid|localhost))$|^(?:example|test|invalid|localhost)$')

CONTACT_START = '<!-- CONTACT:START'
CONTACT_END = '<!-- CONTACT:END -->'
CONTACT_SUBJECT = quote('Feynの導入について')
CONTACT_BUTTON = (
    '<p class="teacher-note">導入の方法は、まずはご相談ください。</p>\n'
    '          <div class="cta teacher-cta">\n'
    '            <a href="mailto:{email}?subject={subject}" class="btn btn-lg" id="contactBtn" data-track-contact>導入について相談する</a>\n'
    '            <span class="micro">メールが開きます</span>\n'
    '          </div>'
)


def contact_email():
    value = (os.environ.get('CONTACT_EMAIL') or '').strip()
    if not _CONTACT_EMAIL_RE.fullmatch(value):
        return None
    if _DUMMY_DOMAIN_RE.search(value.rsplit('@', 1)[1].lower()):
        return None
    return value


BILLING_BLOCK = re.compile(
    r'<!-- BILLING:START.*?-->(?P<on>.*?)(?:<!-- BILLING:ELSE -->(?P<off>.*?))?<!-- BILLING:END -->', re.S)


def apply_billing(page, enabled):
    """有料プランの案内（BILLING:START〜END）を設定に合わせて出し分ける。
    出すとき（BILLING_ENABLED=true）は START〜ELSE の中身、出さないときは ELSE〜END の中身（無ければ何も）にする"""
    if enabled:
        return BILLING_BLOCK.sub(lambda m: m.group('on'), page)
    return BILLING_BLOCK.sub(lambda m: m.group('off') or '', page)


# 「会話の内容は外部のAIサービス（…）に送られます」の（…）に入れる名前。AI_PROVIDER に合わせる
AI_SERVICE_NAMES = {
    'gemini':    'Google Gemini、Groq',
    'anthropic': 'Anthropic の Claude',
    'openai':    'OpenAI',
}
AI_SERVICE_BLOCK = re.compile(r'<!-- AI_SERVICE:START -->.*?<!-- AI_SERVICE:END -->', re.S)


# プライバシーポリシー・利用規約の「現在は、18歳以上の方のみ…」など、18歳以上だけの間に出す文。ALLOW_MINORS に合わせる
ADULTS_ONLY_BLOCK = re.compile(
    r'<!-- ADULTS_ONLY:START -->(?P<off>.*?)(?:<!-- ADULTS_ONLY:ELSE -->(?P<on>.*?))?<!-- ADULTS_ONLY:END -->', re.S)


def apply_minors(page, allowed):
    """ALLOW_MINORS=false（18歳以上だけ）なら START〜ELSE の中身、true なら ELSE〜END の中身（無ければ何も）にする"""
    if allowed:
        return ADULTS_ONLY_BLOCK.sub(lambda m: m.group('on') or '', page)
    return ADULTS_ONLY_BLOCK.sub(lambda m: m.group('off'), page)


def render_legal(filename, allow_minors=None):
    """プライバシーポリシー・利用規約のHTML（privacy.html・terms.html）を、ALLOW_MINORS に合わせて出し分ける。
    省いたときは環境変数 ALLOW_MINORS を読む"""
    import ai_config
    if allow_minors is None:
        allow_minors = ai_config.allow_minors()
    with open(os.path.join(ROOT, filename), encoding='utf-8') as f:
        return apply_minors(f.read(), allow_minors)


def render_landing(billing_enabled=None, ai_provider=None, allow_minors=None):
    """LPのHTML。相談の欄（CONTACT:START〜END）・有料プランの案内（BILLING:START〜END）・
    送り先のAIサービスの名前（AI_SERVICE:START〜END）を設定に合わせて差し替える。
    「中学」の科目の案内は、18歳未満を受け付けているとき（ALLOW_MINORS=true）だけ出す（ADULTS_ONLY:START〜END）。
    省いた設定は、環境変数（BILLING_ENABLED・AI_PROVIDER・ALLOW_MINORS）を読む"""
    import ai_config
    if billing_enabled is None:
        billing_enabled = ai_config.billing_enabled()
    if ai_provider is None:
        ai_provider = ai_config.provider()
    if allow_minors is None:
        allow_minors = ai_config.allow_minors()
    with open(LANDING_PATH, encoding='utf-8') as f:
        page = apply_minors(apply_billing(f.read(), billing_enabled), allow_minors)
    name = html.escape(AI_SERVICE_NAMES.get(ai_provider, '外部のAIサービス'))
    page = AI_SERVICE_BLOCK.sub(lambda m: name, page)
    email = contact_email()
    start, end = page.find(CONTACT_START), page.find(CONTACT_END)
    if email and start != -1 and end != -1:
        button = CONTACT_BUTTON.format(email=html.escape(email, quote=True), subject=CONTACT_SUBJECT)
        page = page[:start] + button + page[end + len(CONTACT_END):]
    return page
