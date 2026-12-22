# -*- coding: utf-8 -*-
"""未成年が使うための安全対策（AIであることの表示・AIへの指示の安全のルール）のテスト"""
import pytest

import core
import tutoring
from page_files import read_page

GAP = {'topic': '慣性', 'gap_type': 'vague', 'description': 'x', 'suggested_question': 'y'}


@pytest.mark.parametrize('instruction', [
    tutoring.build_instruction('物理', '大学受験', 'たろう'),
    tutoring.build_photo_instruction('物理', '大学受験', 'たろう'),
    tutoring.build_review_instruction('物理', '大学受験', 'たろう', GAP),
    tutoring.build_topic_instruction('物理', '大学受験', 'たろう', '運動量保存則'),
])
def test_every_mode_has_the_safety_rules_and_keeps_the_character(instruction):
    assert '【安全のルール' in instruction
    assert '個人情報' in instruction and '住所' in instruction and '電話番号' in instruction
    assert '勉強の話に戻す' in instruction
    assert '身近な大人' in instruction and '相談窓口' in instruction
    assert '生意気' in instruction                       # キャラクターは残す
    assert '【会話終了】' in instruction                 # ソクラテス式のルールも残っている


@pytest.mark.parametrize('url', ['/api/hint', '/api/reveal'])
def test_hint_and_answer_also_follow_the_safety_rules(student_client, monkeypatch, url):
    key = student_client.post('/api/start', json={'subject': '物理', 'difficulty': '大学受験'}).get_json()['session_key']
    seen = {}

    def fake_generate_once(instruction, message, endpoint, conv_id=None):
        seen['instruction'] = instruction
        return 'ヒント'
    monkeypatch.setattr(core, 'generate_once', fake_generate_once)
    assert student_client.post(url, json={'session_key': key}).status_code == 200
    assert '【安全のルール' in seen['instruction']


def test_chat_screen_always_says_feyn_is_an_ai():
    html = open('index.html', encoding='utf-8').read()
    assert 'class="ai-badge"' in html and '>AI</span>' in html
    assert 'Feynは人ではなくAIです' in html
    css = open('style.css', encoding='utf-8').read()
    assert '.ai-note' in css and '.ai-badge' in css
    # 狭い画面でも隠さない
    assert '.ai-note { display: none' not in css and '.ai-badge { display: none' not in css


def test_onboarding_mentions_ai():
    js = read_page('script.js')
    start = js.index('const ONBOARDING_STEPS')
    assert 'AI（人工知能）' in js[start:js.index('];', start)]
