# -*- coding: utf-8 -*-
"""docs/DESIGN.md とのずれを直した所: アイコン・赤の塗り・押せる高さ・入力欄の名前"""
import json
import re
import struct

import pytest


def _css(path):
    src = open(path, encoding='utf-8').read()
    return src if path.endswith('.css') else ''.join(re.findall(r'<style>(.*?)</style>', src, flags=re.S))


def test_manifest_icons_exist_with_the_stated_size(client):
    icons = json.load(open('manifest.json', encoding='utf-8'))['icons']
    assert {i['purpose'] for i in icons} == {'any', 'maskable'}
    for icon in icons:
        png = client.get(icon['src']).data
        assert png[:8] == b'\x89PNG\r\n\x1a\n'
        assert '%dx%d' % struct.unpack('>II', png[16:24]) == icon['sizes']
        # 端末が切り抜くアイコンは、透明な所を持たない（色の種類 2 = 透明なし）
        if icon['purpose'] == 'maskable':
            assert png[25] in (2, 3) and b'tRNS' not in png, icon['src']


def test_iphone_icon_has_no_transparent_corner():
    png = open('icons/icon-180.png', 'rb').read()
    assert png[25] in (2, 3) and b'tRNS' not in png   # iPhone は透明な所を黒にする


def test_status_marks_are_not_filled_with_red():
    for path, selector in [('dashboard.html', r'\.count-badge\.total'), ('student_detail.html', r'\.status-badge')]:
        rule = re.search(selector + r' \{([^}]*)\}', _css(path)).group(1)
        assert 'background' in rule and 'var(--red' not in rule, path
    html = open('dashboard.html', encoding='utf-8').read()
    body = html[html.index('function stumbleColor'):]
    assert '--red' not in body[:body.index('\n    }')]


@pytest.mark.parametrize('path,selector', [
    ('style.css', '.subject'), ('style.css', '.help-btn'), ('dashboard.html', '.reset-pass-btn, .detail-btn, .assign-btn'),
    ('dashboard.html', '.header-right .btn'), ('student_detail.html', '.header-right .btn'), ('student_detail.html', '.tab-btn'),
])
def test_buttons_on_phones_are_44px_high(path, selector):
    css = _css(path)
    phone = css[css.index('@media (max-width'):]
    assert re.search(r'(?m)^\s*' + re.escape(selector) + r' \{[^}]*min-height: 44px', phone), selector


def test_every_field_on_the_login_page_has_a_name():
    html = open('login.html', encoding='utf-8').read()
    fields = [f for f in re.findall(r'<(?:input|select)\b[^>]*>', html) if 'type="hidden"' not in f]
    assert len(fields) >= 10
    labels = set(re.findall(r'<label[^>]*\bfor="([^"]+)"', html))
    for f in fields:
        fid = re.search(r'id="([^"]+)"', f).group(1)
        inside = re.search(r'<label[^>]*>(?:(?!</label>).)*id="' + fid + '"', html, flags=re.S)
        assert fid in labels or 'aria-label=' in f or inside, fid


@pytest.mark.parametrize('path', ['dashboard.html', 'student_detail.html'])
def test_header_link_buttons_center_their_text(path):
    """「← アプリへ戻る」はリンクなので、中央ぞろえを後ろの指定で消すと文字が上に寄る"""
    rule = re.search(r'\n    \.btn \{([^}]*)\}', _css(path)).group(1)
    assert re.findall(r'display: ([\w-]+)', rule) == ['inline-flex'] and 'align-items: center' in rule
