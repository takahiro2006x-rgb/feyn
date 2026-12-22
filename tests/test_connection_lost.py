# -*- coding: utf-8 -*-
"""通信が切れたとき、チャットの送信以外（ログイン・設定・先生の操作・ログアウト）も黙って止まらないこと。

画面のJSから該当の部分を取り出し、必ず失敗する偽の通信で動かす。
"""
import json
import re
import shutil
import subprocess

import pytest
from page_files import read_page

NODE = shutil.which('node')
pytestmark = pytest.mark.skipif(NODE is None, reason='Node.js が無い環境ではスキップ')

HARNESS = r"""
const nodes = {}, handlers = {};
const node = (id) => nodes[id] = nodes[id] || {
  id, value: 'x', textContent: '', disabled: false, style: {}, checked: true,
  addEventListener(type, fn) { handlers[id] = fn; }, remove() {}, querySelector: node,
};
const document = { getElementById: node };
const window = { location: { href: 'ここ' } };
const alerts = [], notices = [];
const alert = (t) => alerts.push(t), addNotice = (t) => notices.push(t);
const fetch = async () => FETCH;
CODE
(async () => { const out = {}; STEPS; console.log(JSON.stringify(out)); })().catch(e => { console.error(e); process.exit(1); });
"""
LOST = "{ throw new TypeError('Failed to fetch'); }"
BROKEN = "({ ok: false, status: 502, json: async () => JSON.parse('<html>') })"   # サーバーの手前が返すHTML


def _cut(path, start, end):
    src = read_page(path)
    part = src[src.index(start):]
    return part[:part.index(end) + len(end)]


def _run(code, steps, fetch):
    body = fetch if fetch.startswith('{') else f'{fetch}'
    js = HARNESS.replace('async () => FETCH', f'async () => {body}').replace('CODE', code).replace('STEPS', steps)
    p = subprocess.run([NODE, '-'], input=js, capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


@pytest.mark.parametrize('fetch', [LOST, BROKEN])
@pytest.mark.parametrize('mode', ['login', 'signup', 'forgot1', 'forgot2'])
def test_login_page_says_so_and_can_be_pressed_again(mode, fetch):
    code = (_cut('login.html', '    async function submit() {', 'await doForgot2();') +
            _cut('login.html', '\n      } catch (e) {', '\n    }\n') +
            _cut('login.html', '    async function doLogin() {', '      setTimeout(') .rsplit('      setTimeout(', 1)[0] + '}')
    prelude = f"""
let mode = '{mode}', forgotEmail = '', allowMinors = true;
const els = new Proxy({{}}, {{ get: (_, k) => node(k) }});
const clearMsgs = () => {{}}, setMode = () => {{}}, isMinorSelected = () => false, TERMS_REQUIRED_MESSAGE = '';
"""
    steps = """if (mode === 'signup') node('teacherCodeInput').value = '';
      await submit(); out.error = node('errorMsg').textContent; out.disabled = node('submitBtn').disabled; out.at = window.location.href"""
    out = _run(prelude + code, steps, fetch)
    assert '通信に失敗しました' in out['error']
    assert out['disabled'] is False and out['at'] == 'ここ'


@pytest.mark.parametrize('fetch', [LOST, BROKEN])
@pytest.mark.parametrize('path', ['script.js', 'dashboard.html'])
def test_logout_does_not_pretend_to_have_worked(path, fetch):
    code = _cut(path, "document.getElementById('logoutBtn').addEventListener", "window.location.href = '/login';") + '});'
    out = _run(code, "await handlers.logoutBtn(); out.alerts = alerts; out.at = window.location.href", fetch)
    assert len(out['alerts']) == 1 and 'まだログアウトできていません' in out['alerts'][0]
    assert out['at'] == 'ここ'


@pytest.mark.parametrize('fetch', [LOST, BROKEN])
def test_security_question_can_be_saved_again(fetch):
    code = _cut('script.js', "document.getElementById('sqSave').addEventListener", '\n});')
    out = _run("const securityModal = node('securityModal');" + code,
               "await handlers.sqSave(); out.error = node('sqError').textContent; out.disabled = node('sqSave').disabled; "
               "out.shown = securityModal.style.display !== 'none'", fetch)
    assert '通信に失敗しました' in out['error'] and out['disabled'] is False and out['shown'] is True


@pytest.mark.parametrize('fetch', [LOST, BROKEN])
def test_nickname_that_was_not_saved_is_told(fetch):
    code = _cut('script.js', "let nameTimer = null;", '\n});')
    out = _run("const teacherInput = node('teacher'); let job; const setTimeout = (f) => { job = f; }, clearTimeout = () => {};" + code,
               "handlers.teacher(); await job(); out.notices = notices", fetch)
    assert len(out['notices']) == 1 and '保存できませんでした' in out['notices'][0]


@pytest.mark.parametrize('fetch', [LOST, BROKEN])
@pytest.mark.parametrize('button,message', [('assignConfirm', 'assignError'), ('modalConfirm', 'modalDesc')])
def test_teacher_buttons_can_be_pressed_again(button, message, fetch):
    code = _cut('dashboard.html', f"document.getElementById('{button}').addEventListener", '\n      });')
    prelude = """const overlay = node('overlay'), students = [{ id: '1' }], subjectSelect = node('s'), unitSelect = node('u');
const studentId = '1', studentName = 'a', escHtml = (t) => t;"""
    out = _run(prelude + code, f"await handlers.{button}(); out.text = node('{message}').textContent; out.disabled = node('{button}').disabled", fetch)
    assert '通信に失敗しました' in out['text'] and out['disabled'] is False


def test_changing_the_school_does_not_leave_the_old_list():
    html = open('dashboard.html', encoding='utf-8').read()
    assert 'loadDashboard().catch(showLoadError)' in html
    assert re.search(r'function showLoadError\(\) \{\s*document\.getElementById\(\'tableWrap\'\)\.innerHTML', html)
