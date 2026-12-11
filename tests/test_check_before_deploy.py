# -*- coding: utf-8 -*-
"""公開前チェック（scripts/check_before_deploy.py）の見つけ方のテスト。
本物の規約・特商法のページが「合格」かは tests/test_policy_answers.py で調べる"""
import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location('check_before_deploy', os.path.join(ROOT, 'scripts', 'check_before_deploy.py'))
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)


def test_finds_fill_ins_dummy_addresses_and_drafts():
    text = '<p>【事業者名】が運営</p>\n<a href="mailto:info@example.com">連絡</a>\n<p>これは下書きです</p>\n<p>雛形</p>'
    errors, warnings = checker.check('x', text)
    labels = ' '.join(errors)
    assert '[未記入] 【事業者名】' in labels
    assert '[ダミーのアドレス] info@example.com' in labels
    assert labels.count('[下書きの表記]') == 2
    assert warnings == []


def test_ignores_html_comments_and_hidden_voices_but_warns_about_them():
    text = ('<!-- 【要確認】ここはメモ -->\n'
            '<section class="voices" data-placeholder>\n<p>【要確認：実際の利用者からもらう】</p>\n</section>\n'
            '<p class="teacher-note contact-pending">準備中</p>')
    errors, warnings = checker.check('LP', text)
    assert errors == []
    assert any('data-placeholder' in w for w in warnings)
    assert any('CONTACT_EMAIL' in w for w in warnings)


def test_clean_page_passes():
    errors, warnings = checker.check('x', '<p>Feynは学習アプリです。お問い合わせ: hello@feyn-school.jp</p>')
    assert errors == [] and warnings == []


def test_lp_with_real_contact_address_has_no_contact_warning(monkeypatch):
    monkeypatch.setenv('CONTACT_EMAIL', 'hello@feyn-school.jp')
    errors, warnings = checker.check('LP', checker.landing_render.render_landing())
    assert not any('CONTACT_EMAIL' in w for w in warnings)
    assert not any('feyn-school' in e for e in errors)


def test_ignores_css():
    errors, _ = checker.check('x', '<style>\n  /* 下書きの注意書き 【メモ】 */\n</style>\n<p>本文</p>')
    assert errors == []


def test_settings_combination_is_checked():
    errors, warnings, summary = checker.check_settings({'AI_PROVIDER': 'gemini', 'ALLOW_MINORS': 'true'})
    assert errors and 'ALLOW_MINORS=true と AI_PROVIDER=gemini は一緒に使えません' in errors[0]
    errors, warnings, summary = checker.check_settings({})
    assert errors == [] and warnings == []
    assert 'AI_PROVIDER=gemini' in summary and '18歳以上だけ' in summary and '有料プランを出さない' in summary


def test_minors_without_the_key_is_a_warning():
    errors, warnings, _ = checker.check_settings({'AI_PROVIDER': 'anthropic', 'ALLOW_MINORS': 'true'})
    assert errors == [] and 'ANTHROPIC_API_KEY' in warnings[0]
    errors, warnings, summary = checker.check_settings(
        {'AI_PROVIDER': 'anthropic', 'ALLOW_MINORS': 'true', 'ANTHROPIC_API_KEY': 'sk-ant-xxx', 'BILLING_ENABLED': 'true'})
    assert errors == [] and warnings == [] and '18歳未満も使える' in summary and '有料プランを出す' in summary


def test_unknown_provider_is_an_error():
    errors, _, _ = checker.check_settings({'AI_PROVIDER': 'claude'})
    assert errors and 'AI_PROVIDER' in errors[0]


def test_switched_provider_without_the_key_is_a_warning():
    errors, warnings, _ = checker.check_settings({'AI_PROVIDER': 'anthropic'})
    assert errors == [] and 'AI_PROVIDER=anthropic' in warnings[0] and 'ANTHROPIC_API_KEY' in warnings[0]
    errors, warnings, _ = checker.check_settings({'AI_PROVIDER': 'anthropic', 'ANTHROPIC_API_KEY': 'sk-ant-xxx'})
    assert errors == [] and warnings == []


def test_other_providers_model_names_are_an_error():
    errors, _, _ = checker.check_settings({'AI_PROVIDER': 'anthropic', 'ANTHROPIC_API_KEY': 'sk-ant-xxx',
                                           'AI_MODELS_ANTHROPIC': 'claude-haiku-5-5,gemini-2.5-flash'})
    assert len(errors) == 1 and 'gemini-2.5-flash' in errors[0] and 'AI_MODELS_ANTHROPIC' in errors[0]
    errors, warnings, _ = checker.check_settings({'AI_PROVIDER': 'anthropic', 'ANTHROPIC_API_KEY': 'sk-ant-xxx',
                                                  'AI_MODELS_ANTHROPIC': 'claude-haiku-5-5'})
    assert errors == [] and warnings == []
