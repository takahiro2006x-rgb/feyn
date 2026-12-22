# -*- coding: utf-8 -*-
"""チャットの送信: 通信が切れても送り直せる・書いた文が消えない・返事が別の会話に出ない。

script.js の送信の部分を取り出して、偽の画面と偽の通信で動かす（AIは呼ばない）。
"""
import json
import shutil
import subprocess

import pytest
from page_files import read_page

JS = read_page('script.js')
NODE = shutil.which('node')
needs_node = pytest.mark.skipif(NODE is None, reason='Node.js が無い環境ではスキップ')

HARNESS = r"""
let screen = [];                       // 今の画面に出ているもの
function put(kind, text) { const el = { kind, text, remove() { screen = screen.filter(x => x !== el); } }; screen.push(el); return el; }
const addMessage = (role, text) => put(role, text);
const addNotice = (text) => put('notice', text);
const addThinking = () => put('thinking', '');
const addResultReopenButton = () => put('reopen', '');
const textarea = { value: '' }, sendBtn = { disabled: false }, hintBtn = { disabled: false }, revealBtn = { disabled: false };
const history = { replaceState() {} };
let micActive = false, isBusy = false, startInFlight = false, sessionKey = null;
let currentSubject = '物理', reviewGapId = null, assignmentId = null, subjectStats = {}, xp = 0, results = [], starts = 0;
const stopVoiceInput = () => {}, fitTextarea = () => {}, setExpression = () => {}, playXPSound = () => {};
const launchConfetti = () => {}, playCompleteSound = () => {}, fetchStreak = () => {}, updateStatus = () => {};
const updateStatsDisplay = () => {}, updateGapsBadge = () => {}, escText = (t) => t;
const setXP = (n) => { xp = n; }, resetXP = () => { xp = 0; };
const showResult = (r) => results.push(r.subject), startSession = () => { starts += 1; };
const setTimeout = (f) => f();
const calls = [];
let reply = null;                      // /api/chat の偽の返事（関数）
const json = (status, body) => ({ ok: status < 400, status, json: async () => body });
async function fetch(url, opts) {
  calls.push([url, opts && opts.body ? JSON.parse(opts.body) : null]);
  if (url === '/api/chat') return reply();
  if (url === '/api/complete') return json(200, { analysis: null });
  return json(200, {});
}
const tick = () => new Promise(r => setImmediate(r));

CODE

const kinds = () => screen.map(x => x.kind);
const state = () => ({ kinds: kinds(), input: textarea.value, busy: isBusy, disabled: sendBtn.disabled });
(async () => {
  const out = {};
  beginConversation(); sessionKey = '1_物理';
  STEPS
  console.log(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""


def _run(steps):
    begin = JS[JS.index('// ===== 会話の番号 ====='):]
    begin = begin[:begin.index('\n}\n') + 3]
    send = JS[JS.index('// ===== メッセージ送信 ====='):JS.index('// ===== 科目ボタン =====')]
    program = HARNESS.replace('CODE', begin + send).replace('STEPS', steps)
    result = subprocess.run([NODE, '-e', program], capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@needs_node
def test_connection_loss_puts_the_text_back_and_can_be_sent_again():
    out = _run("""
      reply = () => { throw new TypeError('Failed to fetch'); };
      textarea.value = '長い説明'; await sendMessage(); out.lost = state();
      reply = () => ({ status: 502, json: async () => { throw new SyntaxError('HTML'); } });
      await sendMessage(); out.html = state();
      reply = () => json(200, { reply: 'なんで？', progress: 25 });
      await sendMessage(); out.sent = state();
    """)
    # 「考え中」も送信中のままも残らず、書いた文は入力欄に戻る
    assert out['lost'] == {'kinds': ['notice'], 'input': '長い説明', 'busy': False, 'disabled': False}
    assert out['html'] == {'kinds': ['notice', 'notice'], 'input': '長い説明', 'busy': False, 'disabled': False}
    assert out['sent'] == {'kinds': ['notice', 'notice', 'user', 'feyn'], 'input': '', 'busy': False, 'disabled': False}


@needs_node
@pytest.mark.parametrize('status', [429, 503])
def test_busy_ai_puts_the_text_back(status):
    out = _run("""
      reply = () => json(%d, { error: 'x' });
      textarea.value = '長い説明'; await sendMessage(); out.failed = state();
      // 待つ間に次の文を打っていたら、消さずにつなげる
      reply = () => { textarea.value = '続き'; return json(%d, { error: 'x' }); };
      await sendMessage(); out.typed = textarea.value;
    """ % (status, status))
    assert out['failed'] == {'kinds': ['feyn'], 'input': '長い説明', 'busy': False, 'disabled': False}
    assert out['typed'] == '長い説明\n続き'


@needs_node
def test_reply_does_not_show_up_in_another_conversation():
    out = _run("""
      let release; reply = () => new Promise(r => { release = r; });
      textarea.value = '物理の説明'; const first = sendMessage(); await tick();
      // 科目を切り替えて、すぐ新しい会話で送る
      beginConversation(); screen = []; currentSubject = '数学'; sessionKey = '1_数学'; out.moved = state();
      const old = release; textarea.value = '数学の説明'; const second = sendMessage(); await tick();
      old(json(200, { reply: '物理の返事', progress: 50 })); await first;
      out.stale = { screen: kinds(), xp, busy: isBusy };
      release(json(200, { reply: '数学の返事', progress: 25 })); await second;
      out.now = { texts: screen.map(x => x.text), xp, busy: isBusy };
    """)
    assert out['moved']['busy'] is False and out['moved']['disabled'] is False
    # 前の返事は出ず、今の会話の「考え中」と送信中も解かれない
    assert out['stale'] == {'screen': ['user', 'thinking'], 'xp': 0, 'busy': True}
    assert out['now'] == {'texts': ['数学の説明', '数学の返事'], 'xp': 25, 'busy': False}


@needs_node
def test_finished_conversation_is_completed_even_after_moving_or_losing_the_reply():
    out = _run("""
      let release; reviewGapId = 7; reply = () => new Promise(r => { release = r; });
      textarea.value = '説明'; const first = sendMessage(); await tick();
      beginConversation(); screen = []; currentSubject = '数学'; reviewGapId = null; assignmentId = 3;
      release(json(200, { reply: '納得！', is_done: true })); await first; await tick();
      out.moved = { sent: calls.find(c => c[0] === '/api/complete')[1], screen: kinds(), assignmentId, results: [...results] };
      // 納得した返事が届かず、送り直したら「もう終わっています」だったとき
      calls.length = 0; sessionKey = '1_数学'; reply = () => json(400, { error: 'この会話はもう終わっています。新しい会話を始めてください。' });
      textarea.value = '送り直し'; await sendMessage(); await tick();
      out.lost = calls.map(c => c[0]).filter(u => u === '/api/complete').length;
    """)
    assert out['moved']['sent'] == {'subject': '物理', 'gap_id': 7,
                                    'assignment_id': None, 'session_key': '1_物理'}
    assert out['moved']['screen'] == [] and out['moved']['assignmentId'] == 3   # 今の会話の課題の印は消さない
    assert out['moved']['results'] == ['物理']
    assert out['lost'] == 1


def test_start_hint_and_reveal_also_ignore_replies_for_another_conversation():
    for name, end in [('async function startSession(', 'async function startSessionWithPhoto('),
                      ('async function startSessionWithPhoto(', 'async function resumeSession('),
                      ('async function resumeSession(', '// ===== 会話終了後の結果画面 ====='),
                      ('// ===== ヒント =====', '// ===== 答えを見る ====='),
                      ('// ===== 答えを見る =====', '// ===== ニックネーム保存 =====')]:
        part = JS[JS.index(name):JS.index(end)]
        assert 'if (conv !== conversationId) return;' in part, name
        assert 'if (conv === conversationId)' in part[part.index('finally'):], name


def test_school_and_purpose_are_remembered_and_only_current_choices_are_restored(student_client, monkeypatch):
    # 開き直しても選び直さなくてよいように、サーバーに保存する（前は端末に「試験の種類」を覚えていた）
    import core
    assert "fetch('/api/profile/study'" in JS and 'schoolStage  = user.school_stage' in JS
    monkeypatch.setattr(core, 'ALLOW_MINORS', True)
    assert student_client.post('/api/profile/study', json={'school_stage': 'middle', 'study_purpose': 'periodic'}).status_code == 200
    me = student_client.get('/api/me').get_json()
    assert (me['school_stage'], me['study_purpose']) == ('middle', 'periodic')
    # 選べなくなったもの（18歳未満を受け付けていない間の「中学」）が残っていても使わない
    monkeypatch.setattr(core, 'ALLOW_MINORS', False)
    me = student_client.get('/api/me').get_json()
    assert (me['school_stage'], me['study_purpose']) == (None, None)


@needs_node
def test_resend_uses_the_same_number_and_new_messages_get_a_new_one():
    out = _run("""
      const ids = () => calls.filter(c => c[0] === '/api/chat').map(c => c[1].message_id);
      reply = () => { throw new TypeError('Failed to fetch'); };
      textarea.value = 'わからない'; await sendMessage(); await sendMessage();
      reply = () => json(200, { reply: 'なんで？', progress: 25 });
      await sendMessage();                                       // 送り直して届いた
      textarea.value = 'わからない'; await sendMessage();        // 届いたあとの、同じ言葉の新しい発言
      reply = () => { throw new TypeError('Failed to fetch'); };
      textarea.value = 'A'; await sendMessage();
      textarea.value = 'B'; await sendMessage();                 // 書き直したら、別の発言
      textarea.value = 'B'; beginConversation(); sessionKey = '1_物理'; await sendMessage();   // 別の会話
      out.ids = ids();
    """)
    ids = out['ids']
    assert len(ids) == 7 and all(isinstance(i, str) and 0 < len(i) <= 64 for i in ids)
    assert ids[0] == ids[1] == ids[2]
    assert len(set(ids[2:])) == 5
