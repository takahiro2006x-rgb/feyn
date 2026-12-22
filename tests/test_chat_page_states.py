# -*- coding: utf-8 -*-
"""チャットの画面: 始められなかったとき・終わったあと・2つのタブ・戻るボタン。script.js の一部を取り出して動かす"""
import json
import re
import subprocess

import pytest

from test_chat_sending import JS, NODE, needs_node


def _between(start, end):
    return JS[JS.index(start):JS.index(end, JS.index(start))]


def _node(program):
    result = subprocess.run([NODE, '-e', '(async () => {' + program + '})().catch(e => { console.error(e); process.exit(1); });'],
                            capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


CONVERSATION = _between('// ===== 会話の番号 =====', '// Feynのアイコン')
STUBS = r"""
let sessionKey = null, isBusy = false, startInFlight = false, startAbortCtrl = null, currentSubject = '物理';
let reviewGapId = 7, assignmentId = null;
const sendBtn = {}, hintBtn = { on: null }, revealBtn = { on: null }, messagesEl = {}, log = [], window = { confirm: () => true };
for (const b of [hintBtn, revealBtn]) b.addEventListener = (e, f) => { b.on = f; };
const resetXP = () => {}, setExpression = () => {}, setXP = () => {}, refreshLives = () => {}, scrollToMessage = () => {};
const getSettings = () => ({}), history = { replaceState() {} };
const addThinking = () => ({ remove() {} });
const addMessage = (role, text) => log.push(text), addHelpMessage = addMessage, addImageMessage = () => {};
const addNotice = (text) => { log.push(text); return {}; };
let picker = null;
const renderPicker = (text, buttons) => { picker = buttons; };
const press = (label) => picker.find(b => b.label === label).onClick();
let unitPickers = 0;
const showUnitPicker = () => { unitPickers += 1; }, showUpgradePrompt = () => {}, openBirthModal = () => {};
const calls = [];
let reply;
const json = (status, body) => ({ ok: status < 400, status, json: async () => body });
const fetch = async (url, opts) => { calls.push(JSON.parse(opts.body)); return reply(); };
const tick = () => new Promise(r => setImmediate(r));
"""
STARTING = _between('// ===== セッション開始 =====', '// ===== 写真アップロード') \
    + _between('async function startSessionWithPhoto(', '// ===== 会話終了後の結果画面')


@needs_node
@pytest.mark.parametrize('begin, sent', [
    ("startSession('力学', { topic: '浮力' })", {'unit': '力学', 'topic': '浮力'}),
    ("startSessionWithPhoto('AAAA', 'image/png', 'data:')", {'photo': 'AAAA', 'photo_mime': 'image/png'}),
    ("resumeSession('物理', '2026-12-01', 'abc')", {'subject': '物理', 'date': '2026-12-01', 'session_id': 'abc'}),
])
def test_can_try_again_when_the_conversation_could_not_start(begin, sent):
    """通信が切れて会話を始められなかったとき、画面に押せるボタンが1つも残らず、行き止まりになっていた"""
    out = _node(STUBS + CONVERSATION + STARTING + f"""
      reply = () => {{ throw new TypeError('Failed to fetch'); }};
      await {begin};
      const labels = picker.map(b => b.label);
      reply = () => json(200, {{ session_key: '1_物理_a', reply: 'なんで？', messages: [], progress: 0 }});
      press('もう一度試す');
      await tick(); await tick();
      console.log(JSON.stringify({{ labels, calls, sessionKey, notice: log[log.length - 2] || log[0] }}));
    """)
    assert out['labels'] == ['もう一度試す', '最初から選び直す']
    assert out['calls'][0] == out['calls'][1] == sent   # 同じ内容で、もう一度始める
    assert out['sessionKey'] == '1_物理_a'


@needs_node
def test_busy_server_offers_a_retry_but_a_refusal_only_goes_back():
    out = _node(STUBS + CONVERSATION + STARTING + """
      const labels = async (status) => {
        picker = null;
        reply = () => json(status, { error: 'だめ' });
        await startSession('力学');
        return picker && picker.map(b => b.label);
      };
      const res = [await labels(503), await labels(404), await labels(403)];
      reply = () => json(404, { error: 'この復習項目は見つかりません' });
      await startSession();
      press('最初から選び直す');
      console.log(JSON.stringify({ res, unitPickers, reviewGapId }));
    """)
    assert out['res'] == [['もう一度試す', '最初から選び直す'], ['最初から選び直す'], None]
    assert out['unitPickers'] == 1 and out['reviewGapId'] is None   # 復習の印も外れる


@needs_node
@pytest.mark.parametrize('button', ['hintBtn', 'revealBtn'])
def test_hint_that_arrives_after_the_end_does_not_reopen_the_buttons(button):
    """ヒントを待つ間に会話が終わったとき、あとから届いたヒントが「ヒント」「答えを見る」を押せる状態に戻していた"""
    out = _node(STUBS + CONVERSATION + _between('// ===== ヒント =====', '// ===== ニックネーム保存 =====') + f"""
      beginConversation(); sessionKey = '1_物理_a';
      let finish;
      reply = () => new Promise(r => {{ finish = r; }});
      const waiting = {button}.on();
      await tick();
      endConversation();
      finish(json(200, {{ hint: '浮力', answer: '浮力です' }}));
      await waiting;
      const after = [hintBtn.disabled, revealBtn.disabled];
      beginConversation(); sessionKey = '1_物理_b'; hintBtn.disabled = revealBtn.disabled = false;
      reply = () => json(200, {{ hint: '浮力', answer: '浮力です' }});
      await {button}.on();
      console.log(JSON.stringify({{ after, next: [hintBtn.disabled, revealBtn.disabled] }}));
    """)
    assert out['after'] == [True, True]
    assert out['next'] == [False, False]   # 次の会話では、いつもどおり押せる


@needs_node
def test_sending_before_choosing_what_to_teach_explains_why_nothing_happens():
    out = _node(STUBS + """
      let micActive = false; const stopVoiceInput = () => {}, fitTextarea = () => {}, playXPSound = () => {};
      const textarea = { value: '浮力は…' };
    """ + CONVERSATION + _between('// ===== メッセージ送信 =====', '// ===== 会話の完了') + """
      await sendMessage();
      const notices = log.length;
      startInFlight = true; await sendMessage();   // 始めている最中は、「考え中」が出ているので何も足さない
      console.log(JSON.stringify({ notices, total: log.length, text: log[0], input: textarea.value, calls: calls.length }));
    """)
    assert out['notices'] == out['total'] == 1 and '選んで' in out['text']
    assert out['input'] == '浮力は…' and out['calls'] == 0


LOGOUT = _between('// ===== 自動ログアウト', '// ===== レベル計算 =====')
LOGOUT_STUBS = r"""
let now = 1000000000, timer = null, out = [];
const Date = { now: () => now };
const setTimeout = (f, ms) => { timer = { f, at: now + ms }; return 1; }, clearTimeout = () => { timer = null; };
const store = {}, localStorage = { getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = String(v); } };
const handlers = {}, document = { addEventListener: (e, f) => { handlers[e] = f; } }, window = { location: {} };
const fetch = async (url) => { out.push(url); };
const MIN = 60 * 1000;
const run = async (until) => { while (timer && timer.at <= until) { now = timer.at; const f = timer.f; timer = null; await f(); } now = until; };
const start = now;
"""


@needs_node
def test_idle_tab_does_not_log_out_the_tab_in_use():
    """放っておいたタブが30分で勝手にログアウトし、もう1つのタブで会話中の人まで追い出していた"""
    out = _node(LOGOUT_STUBS + LOGOUT + """
      await run(start + 20 * MIN);
      localStorage.setItem('feynLastActive', now);   // 別のタブで操作した
      await run(start + 45 * MIN);
      const inUse = out.length;
      await run(start + 51 * MIN);                   // どちらのタブも30分触っていない
      console.log(JSON.stringify({ inUse, after: out, href: window.location.href }));
    """)
    assert out == {'inUse': 0, 'after': ['/api/logout'], 'href': '/login?timeout=1'}


@needs_node
def test_idle_logout_still_works_with_one_tab():
    out = _node(LOGOUT_STUBS + LOGOUT + """
      await run(start + 10 * MIN);
      handlers.keydown();
      await run(start + 39 * MIN);
      const before = out.length;
      await run(start + 41 * MIN);
      console.log(JSON.stringify({ before, after: out.length }));
    """)
    assert out == {'before': 0, 'after': 1}


@pytest.mark.parametrize('page', ['mypage.html', 'dashboard.html', 'student_detail.html'])
def test_using_other_pages_counts_as_activity(page):
    html = open(page, encoding='utf-8').read()
    assert "localStorage.setItem('feynLastActive'" in html


@needs_node
@pytest.mark.parametrize('me, expected', [
    ('json(200, { id: 1 })', None),                  # 同じ人: 会話の画面をそのまま残す
    ('json(401, {})', '/login'),                     # ログアウトしたあと
    ('json(200, { id: 2 })', '/'),                   # 別の人がログインしている
    ("Promise.reject(new TypeError('offline'))", None),
])
def test_back_button_after_logout_does_not_show_the_old_conversation(me, expected):
    out = _node(f"""
      let on, went = null;
      const window = {{ addEventListener: (e, f) => {{ on = f; }}, location: {{ replace: (u) => {{ went = u; }} }} }};
      const json = (status, body) => ({{ ok: status < 400, status, json: async () => body }});
      const fetch = async () => {me};
    """ + _between('// ===== 戻るボタンで戻ってきたとき =====', '// ===== 初期化') + """
      myId = 1;
      await on({ persisted: false }); const first = went;
      await on({ persisted: true });
      console.log(JSON.stringify({ first, went }));
    """)
    assert out == {'first': None, 'went': expected}


@pytest.mark.parametrize('page', ['mypage.html', 'dashboard.html', 'student_detail.html'])
def test_other_pages_reload_when_coming_back(page):
    html = open(page, encoding='utf-8').read()
    assert re.search(r"addEventListener\('pageshow'.*persisted.*location\.reload\(\)", html)
