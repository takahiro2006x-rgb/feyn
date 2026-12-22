# -*- coding: utf-8 -*-
"""スマホのチャット画面で、キーボードを出したときの表示（iPhone の Safari のずれ・空白を直す）

index.html の setAppHeight を Node.js で動かし、visualViewport を偽物にして確かめる。
実機のキーボードの見え方は、docs/mobile-keyboard-check.md の手順で iPhone で確かめる。
"""
import json
import re
import shutil
import subprocess

import pytest
from page_files import read_page

INDEX = open('index.html', encoding='utf-8').read()
STYLE = open('style.css', encoding='utf-8').read()
SCRIPT = read_page('script.js')
NODE = shutil.which('node')

HEAD_SCRIPT = re.search(r'<script>(.*?)</script>', INDEX, re.S).group(1)

# 偽の window・document の上で、index.html の <head> の script を動かす
HARNESS = r"""
const steps = JSON.parse(process.argv[1]);
const src = require('fs').readFileSync(0, 'utf8');
const props = {}, classes = new Set(), events = [];
let scrolledTo = 0;
const env = { width: 375, inner: 664, coarse: true, editing: false, vv: { height: 664, offsetTop: 0 } };
const window = {
  get innerWidth() { return env.width; },
  get innerHeight() { return env.inner; },
  get scrollY() { return 0; },
  get visualViewport() { return Object.assign({ addEventListener() {} }, env.vv); },
  // 画面の幅・ポインターが変わったら、同じ matchMedia の結果も変わる（ブラウザと同じ）
  matchMedia: (q) => ({ get matches() { return q.includes('pointer: coarse') ? (env.coarse && env.width <= 768) : false; } }),
  addEventListener() {},
  scrollTo() { scrolledTo += 1; },
};
const document = {
  documentElement: {
    get clientWidth() { return env.width; },
    setAttribute() {},
    style: { setProperty: (k, v) => { props[k] = v; } },
    classList: {
      contains: (c) => classes.has(c),
      toggle: (c, on) => { if (on) classes.add(c); else classes.delete(c); },
    },
  },
  get activeElement() { return env.editing ? { tagName: 'TEXTAREA' } : { tagName: 'BODY' }; },
  addEventListener() {},
  dispatchEvent: (e) => { events.push(e.detail.open); },
};
const localStorage = { getItem: () => 'light' };
class CustomEvent { constructor(name, init) { this.detail = init.detail; } }
const run = new Function('window', 'document', 'localStorage', 'CustomEvent', 'requestAnimationFrame', 'cancelAnimationFrame', 'setTimeout',
  src + '\nreturn setAppHeight;');
const setAppHeight = run(window, document, localStorage, CustomEvent, (f) => f(), () => {}, () => {});
const out = [];
for (const step of steps) {
  Object.assign(env, step);
  setAppHeight();
  out.push({ height: props['--app-height'], top: props['--app-top'], kb: classes.has('kb-open') });
}
console.log(JSON.stringify({ out, events, scrolledTo }));
"""


def _run(steps):
    result = subprocess.run([NODE, '-e', HARNESS, json.dumps(steps)], input=HEAD_SCRIPT,
                            capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.skipif(NODE is None, reason='Node.js が無い環境ではスキップ')
def test_iphone_keyboard_fits_the_app_to_what_is_visible():
    res = _run([
        {},                                                           # はじめ（キーボードなし）
        {'editing': True, 'vv': {'height': 664 - 336, 'offsetTop': 0}},   # 標準のキーボード
        {'editing': True, 'vv': {'height': 664 - 420, 'offsetTop': 180}}, # 背の高いキーボード＋Safari がページを上にずらした
        {'editing': False, 'vv': {'height': 664, 'offsetTop': 0}},        # キーボードを閉じた
    ])
    start, normal, tall, closed = res['out']
    assert start == {'height': '664px', 'top': '0px', 'kb': False}
    assert normal == {'height': '328px', 'top': '0px', 'kb': True}
    # ずれた分は scrollTo(0, 0) で戻し、戻らなかった分は .app をその分下げる（キーボードの上に空白を残さない）
    assert tall == {'height': '244px', 'top': '180px', 'kb': True}
    assert res['scrolledTo'] >= 1
    assert closed == {'height': '664px', 'top': '0px', 'kb': False}
    assert res['events'] == [True, False]


@pytest.mark.skipif(NODE is None, reason='Node.js が無い環境ではスキップ')
def test_android_resizes_the_page_and_still_counts_as_keyboard():
    # interactive-widget=resizes-content の Android Chrome は、innerHeight ごと縮む
    res = _run([{}, {'editing': True, 'inner': 380, 'vv': {'height': 380, 'offsetTop': 0}},
                {'editing': False, 'inner': 664, 'vv': {'height': 664, 'offsetTop': 0}}])
    assert [o['kb'] for o in res['out']] == [False, True, False]
    assert res['out'][1]['height'] == '380px'


@pytest.mark.skipif(NODE is None, reason='Node.js が無い環境ではスキップ')
def test_not_keyboard_mode_on_pc_or_small_changes_or_without_typing():
    pc = _run([{'width': 1280, 'inner': 800, 'coarse': False, 'vv': {'height': 800, 'offsetTop': 0}},
               {'width': 1280, 'inner': 800, 'coarse': False, 'editing': True, 'vv': {'height': 400, 'offsetTop': 0}}])
    assert [o['kb'] for o in pc['out']] == [False, False]
    assert pc['scrolledTo'] == 0          # PC ではページを動かさない
    # アドレスバーが縮む程度（150px 未満）や、入力欄にいないときは、キーボードとみなさない
    small = _run([{}, {'editing': True, 'vv': {'height': 664 - 80, 'offsetTop': 0}},
                  {'editing': False, 'vv': {'height': 664 - 336, 'offsetTop': 0}}])
    assert [o['kb'] for o in small['out']] == [False, False, False]


@pytest.mark.skipif(NODE is None, reason='Node.js が無い環境ではスキップ')
def test_pinch_zoom_does_not_shrink_or_move_the_app():
    zoomed = {'height': 332, 'offsetTop': 150, 'scale': 2}     # 2倍に拡大: 見えている高さは半分、位置も動く
    res = _run([{}, {'vv': zoomed}, {'editing': True, 'vv': zoomed},
                # キーボードが出ているまま拡大しても、詰めた表示のまま
                {'vv': {'height': 328, 'offsetTop': 0, 'scale': 1}},
                {'vv': {'height': 164, 'offsetTop': 60, 'scale': 2}},
                {'editing': False, 'vv': {'height': 664, 'offsetTop': 0, 'scale': 1}}])
    normal = {'height': '664px', 'top': '0px', 'kb': False}
    keyboard = {'height': '328px', 'top': '0px', 'kb': True}
    assert res['out'] == [normal, normal, normal, keyboard, keyboard, normal]
    assert res['scrolledTo'] == 0                              # 拡大した人が見ている位置を、勝手に戻さない


def test_viewport_meta_lets_android_resize_the_page():
    assert 'interactive-widget=resizes-content' in INDEX
    assert "visualViewport.addEventListener('scroll'" in INDEX
    assert "visualViewport.addEventListener('resize'" in INDEX


def _mobile_css():
    return STYLE[STYLE.index('/* ===== スマホ ===== */'):STYLE.index('/* ===== 返事が遅いときの案内')]


def test_keyboard_mode_hides_the_top_rows_and_keeps_buttons_tappable():
    css = _mobile_css()
    assert re.search(r'html, body \{ overflow: hidden;', css)
    assert 'top: var(--app-top, 0px);' in css and 'position: fixed;' in css
    for row in ['.kb-open .sidebar', '.kb-open .help-row']:
        assert row in css
    # Feyn と納得度の段は、キーボードが出ていても残す（2026-12-22 に決めた）
    assert '.kb-open .chat-head' not in css
    assert '.kb-open .icon-btn { width: 44px; height: 44px; }' in css   # √・マイクは 44px を守る
    assert '.kb-open .send-btn' not in css                              # 送信（決定）は 48px のまま
    assert re.search(r'\.input-area textarea \{[^}]*max-height: 128px;[^}]*overflow-y: auto;', css)


def test_ai_note_is_only_hidden_while_the_keyboard_is_open():
    # 「FeynはAIです」は、キーボードを閉じているときはいつも見える（未成年向けの条件）
    css = _mobile_css()
    assert '.ai-note-short { display: inline; }' in css
    hidden = [line for line in STYLE.splitlines() if 'help-row' in line and 'display: none' in line]
    assert hidden and all('.kb-open' in line for line in hidden)
    assert not re.search(r'\.ai-note(-short)?\s*\{[^}]*display:\s*none', css)


def test_focus_scrolls_the_conversation_to_the_latest_message_and_textarea_grows():
    assert 'function scrollMessagesToBottom()' in SCRIPT
    assert "textarea.addEventListener('focus'" in SCRIPT
    assert "document.addEventListener('feyn:keyboard'" in SCRIPT
    assert "textarea.addEventListener('input', fitTextarea)" in SCRIPT
    # 送信のあと・音声入力・数式の挿入でも高さを合わせ直す
    assert SCRIPT.count('fitTextarea();') >= 3
