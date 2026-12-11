# -*- coding: utf-8 -*-
"""プライバシーポリシー・利用規約のページのテスト（2026-12-11 に、質問リストの答えで埋めて確定版にした）"""
import pytest

LANDING = open('landing.html', encoding='utf-8').read()


@pytest.mark.parametrize('path', ['/privacy', '/terms'])
def test_legal_pages_are_served_and_have_nothing_left_to_fill_in(client, path):
    resp = client.get(path)
    assert resp.status_code == 200
    text = resp.get_data(as_text=True)
    assert '下書き' not in text and 'todo-banner" role' not in text   # 「下書き」の帯は外した
    assert '【' not in text                   # 埋めていない所が残っていない
    assert '{制定日}' not in text and '制定日: 2026年' in text
    assert 'name="robots" content="noindex"' in text


def test_privacy_policy_covers_the_required_topics(client):
    text = client.get('/privacy').get_data(as_text=True)
    for topic in ['未成年', 'Anthropic', 'Render', 'Supabase', '米国', 'アカウントの削除', '見守り']:
        assert topic in text, topic
    # 使っていないAIの提供元は載せない（AI_PROVIDER=anthropic で、会話は Anthropic にしか送られない）
    for unused in ['Groq', 'OpenAI', 'Gemini API']:
        assert unused not in text, unused


def test_footer_links_to_privacy_and_terms():
    footer = LANDING[LANDING.index('<footer'):]
    assert 'href="/privacy"' in footer and 'href="/terms"' in footer


def test_pages_are_up_to_date_with_the_drafts():
    # 下書き（.md）を直したら scripts/build_legal_pages.py を実行し直すこと
    import importlib.util
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    spec = importlib.util.spec_from_file_location('build_legal_pages', os.path.join(root, 'scripts', 'build_legal_pages.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for src, out, title in mod.PAGES:
        built = open(os.path.join(root, out), encoding='utf-8').read()
        assert built == mod.build(src, title), f'{out} が {src} と食い違っています'
