# -*- coding: utf-8 -*-
"""プライバシーポリシー・利用規約の「現在は、18歳以上の方のみ…」を、ALLOW_MINORS に合わせて出し分ける"""
import importlib.util
import os
import re

import pytest

import core
import landing_render

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADULTS_ONLY = '現在は、18歳以上の方のみご利用いただけます'
GUARDIAN = '18歳未満の方は、保護者の同意を得たうえで登録・利用してください'


def _article2_items(terms_html):
    """利用規約 第2条（利用登録）の箇条（<li> の中身）"""
    start = terms_html.index('第2条')
    ol = terms_html[terms_html.index('<ol>', start):terms_html.index('</ol>', start)]
    return re.findall(r'<li>(.*?)</li>', ol, re.S)


def test_adults_only_while_minors_are_closed(client, monkeypatch):
    monkeypatch.setattr(core, 'ALLOW_MINORS', False)
    privacy = client.get('/privacy').get_data(as_text=True)
    terms = client.get('/terms').get_data(as_text=True)
    for page in (privacy, terms):
        assert ADULTS_ONLY in page and GUARDIAN in page
        assert 'ADULTS_ONLY' not in page            # 出し分けの印は配信しない
    assert '将来は中学生・高校生などの未成年の方の利用も想定' in privacy
    assert '未成年の方も利用できます' not in privacy
    items = _article2_items(terms)
    assert len(items) == 6
    assert items[2].startswith('18歳未満の方への提供を始めたあとは、')


def test_minors_open(client, monkeypatch):
    monkeypatch.setattr(core, 'ALLOW_MINORS', True)
    privacy = client.get('/privacy').get_data(as_text=True)
    terms = client.get('/terms').get_data(as_text=True)
    for page in (privacy, terms):
        assert ADULTS_ONLY not in page
        assert '18歳未満の方への提供を始め' not in page   # 18歳以上だけの間を前提にした言い回しを残さない
        assert GUARDIAN in page                     # 保護者の同意の説明はそのまま
        assert 'ADULTS_ONLY' not in page
    assert '本サービスは、中学生・高校生などの未成年の方も利用できます' in privacy
    assert '将来は' not in privacy
    # 「18歳以上の方のみ」の箇条はまるごと消え、次の箇条が自然な文で始まる（空の箇条を残さない）
    items = _article2_items(terms)
    assert len(items) == 5
    assert items[1].startswith('<strong>18歳未満の方は、保護者の同意を得たうえで')
    assert all(item.strip() for item in items)


def test_render_reads_the_environment(monkeypatch):
    monkeypatch.setenv('ALLOW_MINORS', 'true')
    assert ADULTS_ONLY not in landing_render.render_legal('terms.html')
    monkeypatch.setenv('ALLOW_MINORS', 'false')
    assert ADULTS_ONLY in landing_render.render_legal('terms.html')


def test_block_without_else_shows_nothing_when_minors_are_open():
    page = 'a<!-- ADULTS_ONLY:START -->x<!-- ADULTS_ONLY:END -->b'
    assert landing_render.apply_minors(page, False) == 'axb'
    assert landing_render.apply_minors(page, True) == 'ab'


@pytest.mark.parametrize('allow', ['false', 'true'])
def test_pre_deploy_check_passes_either_way(monkeypatch, allow):
    monkeypatch.setenv('ALLOW_MINORS', allow)
    spec = importlib.util.spec_from_file_location('check_before_deploy', os.path.join(ROOT, 'scripts', 'check_before_deploy.py'))
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    for name, text in checker.pages():
        if name.startswith(('利用規約', 'プライバシー')):
            assert checker.check(name, text, environ={'BILLING_ENABLED': 'false'})[0] == [], name
            assert (ADULTS_ONLY in text) is (allow == 'false')
