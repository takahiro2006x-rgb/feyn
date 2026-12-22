# -*- coding: utf-8 -*-
"""core.py を役割ごとのファイルに分けたあとも、使う側から見て今までどおりであること"""
import glob
import os
import re

import core

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARTS = ('settings', 'dates', 'db_schema', 'ai_clients', 'metrics', 'students_csv', 'lives', 'conversations', 'account_data')


def _read(path):
    with open(os.path.join(ROOT, path), encoding='utf-8') as f:
        return f.read()


def test_everything_used_through_core_exists():
    used = set()
    for path in ['app.py'] + glob.glob('blueprints/*.py', root_dir=ROOT) + glob.glob('scripts/*.py', root_dir=ROOT):
        used |= set(re.findall(r'\bcore\.([A-Za-z_]+)\b(?!\.py)', _read(path)))
    used.discard('py')
    missing = sorted(name for name in used if not hasattr(core, name))
    assert used and not missing


def test_parts_do_not_import_core():
    """分けたファイルが core を読み込むと、読み込みがぐるぐる回って起動できなくなる"""
    for part in PARTS:
        assert not re.search(r'^\s*(import core|from core import)', _read(f'{part}.py'), re.M), part


def test_core_is_only_the_entrance():
    assert not re.search(r'^(def|class) ', _read('core.py'), re.M)
