# -*- coding: utf-8 -*-
"""テストが画面のファイルを読むときの入口。
チャット画面のスクリプトは js/ に分けて置いてあるので、ブラウザに届くのと同じ形（番号の順につないだもの）で返す"""
from blueprints.pages import script_parts


def read_page(name):
    paths = script_parts() if name == 'script.js' else [name]
    text = []
    for path in paths:
        with open(path, encoding='utf-8') as f:
            text.append(f.read())
    return ''.join(text)
