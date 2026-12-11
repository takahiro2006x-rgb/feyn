# -*- coding: utf-8 -*-
"""スマホでテスターの流れを通したときに見つけた問題の直し（2026-12-11）"""
import re

import pytest

PAGES = ['index.html', 'mypage.html', 'login.html', 'dashboard.html', 'student_detail.html',
         'tokushoho.html', 'privacy.html', 'terms.html']


def _style(path):
    return ''.join(re.findall(r'<style>(.*?)</style>', open(path, encoding='utf-8').read(), flags=re.S))


def _rule(style, selector):
    return re.search(re.escape(selector) + r'\s*\{([^}]*)\}', style).group(1)


def test_one_press_runs_one_step_of_the_form():
    """パスワードを忘れたときの1つ目（メールアドレス）を送ると、2つ目の検査まで続けて動き、
    「答えを入力してください」が先に出ていた"""
    html = open('login.html', encoding='utf-8').read()
    body = re.search(r'async function submit\(\) \{(.*?)\n    \}', html, flags=re.S).group(1)
    assert "else if (mode === 'forgot2')" in body and "else if (mode === 'forgot1')" in body


def test_login_screen_keeps_the_reset_message():
    html = open('login.html', encoding='utf-8').read()
    assert '新しいパスワードでログインしてください' in html


def test_login_links_are_easy_to_tap():
    style = _style('login.html')
    for selector in ('.toggle-link', '.link-btn', '.theme-toggle'):
        height = re.search(r'min-height:\s*(\d+)px', _rule(style, selector))
        assert height and int(height.group(1)) >= 44, selector


def test_theme_toggle_does_not_float_over_the_form():
    assert 'position: fixed' not in _rule(_style('login.html'), '.theme-toggle')


def test_result_card_opens_at_the_top():
    js = open('script.js', encoding='utf-8').read()
    body = re.search(r'function showResult\(result\) \{(.*?)\n\}', js, flags=re.S).group(1)
    assert 'focus({ preventScroll: true })' in body


@pytest.mark.parametrize('path', PAGES)
def test_pages_have_an_icon(path, client):
    html = open(path, encoding='utf-8').read()
    href = re.search(r'<link rel="icon" href="([^"]+)"', html).group(1)
    assert client.get(href).status_code == 200


def test_slow_notice_is_on_the_chat_screen_and_starts_hidden():
    """サーバーの起動待ち（1分近く）の間に出す案内。最初は隠れていて、script.js が API の返事が遅いときだけ出す"""
    html = open('index.html', encoding='utf-8').read()
    tag = re.search(r'<div class="slow-notice" id="slowNotice"([^>]*)>', html).group(1)
    assert 'hidden' in tag and 'role="status"' in tag
    js = open('script.js', encoding='utf-8').read()
    assert 'SLOW_NOTICE_MS = 8000' in js
    # API 以外（画像・CSSなど）の読み込みでは出さない
    assert "startsWith('/api/')" in js.split('// ===== PWA')[0]
    style = open('style.css', encoding='utf-8').read()
    assert '.slow-notice[hidden] { display: none; }' in style
    rule = re.search(r'\.slow-notice \{([^}]*)\}', style).group(1)
    assert '#' not in rule   # 色はトークンだけ


def test_signup_name_example_is_a_generic_name(client):
    """登録の名前の例は、だれにでも当てはまる一般的な名前にする（作った人の名前を出さない）"""
    html = client.get('/login').get_data(as_text=True)
    assert 'placeholder="例: たろう"' in html
    assert 'たかひろ' not in html
