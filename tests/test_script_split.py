# -*- coding: utf-8 -*-
"""チャット画面のスクリプトを js/ に分けたあとも、ブラウザから見て今までどおり1つの /script.js であること"""
import os
import re

from blueprints.pages import JS_DIR, script_parts


def test_script_is_the_parts_joined_in_order(client):
    parts = script_parts()
    assert len(parts) > 1 and parts == sorted(parts)
    body = b''.join(open(path, 'rb').read() for path in parts)
    r = client.get('/script.js')
    assert r.status_code == 200 and r.data == body
    assert r.headers['Content-Type'].startswith('text/javascript')
    assert body.rstrip().endswith(b'init();')      # 起動は、全部の部品を読み込んだあと


def test_unchanged_script_is_not_sent_again(client):
    r = client.get('/script.js')
    assert r.headers['Cache-Control'] == 'no-cache'
    assert client.get('/script.js', headers={'If-None-Match': r.headers['ETag']}).status_code == 304
    assert client.get('/script.js', headers={'If-Modified-Since': r.headers['Last-Modified']}).status_code == 304


def test_part_names_are_numbered_and_not_served_one_by_one(client):
    names = [os.path.basename(p) for p in script_parts()]
    numbers = [re.match(r'(\d\d)_[a-z_]+\.js$', name).group(1) for name in names]
    assert len(set(numbers)) == len(names) == len(os.listdir(JS_DIR))
    assert client.get(f'/js/{names[0]}').status_code == 404


def test_page_loads_the_script_once(student_client):
    html = student_client.get('/').get_data(as_text=True)
    assert html.count('<script src="script.js"></script>') == 1 and 'js/0' not in html
