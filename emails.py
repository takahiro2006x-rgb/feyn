# -*- coding: utf-8 -*-
"""メールアドレスの判定。

- 登録のメールアドレスは「ログインID」としてだけ使い、形は「@ が入っていればよい」にしている（blueprints/auth.py）
- テスターは「インスタのユーザー名@feyn.test」で登録する（TESTER_DOMAIN）
- 将来メールを送る機能を入れるときは、is_undeliverable() が True のアドレスを送信先から外す。
  .test・.invalid・.example・.localhost は、インターネットで使われない予約済みの名前（RFC 2606・RFC 6761）なので、
  そこへ送っても届かない
"""
TESTER_DOMAIN = 'feyn.test'
RESERVED_TLDS = {'test', 'invalid', 'example', 'localhost'}
# 例示用に予約されたドメイン（RFC 2606）。これも届かない
EXAMPLE_DOMAINS = {'example.com', 'example.net', 'example.org'}


def domain_of(email):
    if not email or '@' not in email:
        return ''
    return email.rsplit('@', 1)[1].strip().lower().rstrip('.')


def is_undeliverable(email):
    """実在しない（メールを送っても届かない）アドレスか。予約済みの名前・ドメインの無いアドレスは True"""
    domain = domain_of(email)
    if not domain or ('.' not in domain and domain != 'localhost'):
        return True
    if domain in EXAMPLE_DOMAINS or any(domain.endswith('.' + d) for d in EXAMPLE_DOMAINS):
        return True
    tld = domain.rsplit('.', 1)[-1]
    return tld in RESERVED_TLDS


def is_tester(email):
    """テスター用のアカウント（〜@feyn.test）か"""
    return domain_of(email) == TESTER_DOMAIN
