// ===== 返事が遅いときの案内 =====
// Render の無料プランは、しばらく使われないとサーバーが止まり、起きるまで1分近くかかる。
// その間「壊れている」と思われないよう、API の返事が8秒たっても来ないときだけ案内を出し、返事が来たら消す
const SLOW_NOTICE_MS = 8000;
(() => {
  const notice = document.getElementById('slowNotice');
  if (!notice || !window.fetch) return;
  const originalFetch = window.fetch.bind(window);
  let pending = 0;
  let timer = null;
  window.fetch = (input, init) => {
    const url = typeof input === 'string' ? input : (input && input.url) || '';
    if (!new URL(url, location.href).pathname.startsWith('/api/')) return originalFetch(input, init);
    pending += 1;
    if (!timer) timer = setTimeout(() => { notice.hidden = false; }, SLOW_NOTICE_MS);
    return originalFetch(input, init).finally(() => {
      pending = Math.max(0, pending - 1);
      if (pending === 0) {
        clearTimeout(timer);
        timer = null;
        notice.hidden = true;
      }
    });
  };
})();

// ===== PWA: サービスワーカー登録 =====
if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js').catch(() => {});
}

// ===== テーマ切り替え =====
const themeToggle = document.getElementById('themeToggle');

function updateThemeLabel() {
  const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
  themeToggle.textContent = isDark ? 'ライトモード' : 'ダークモード';
  themeToggle.setAttribute('aria-pressed', isDark ? 'true' : 'false');
}
updateThemeLabel();

themeToggle.addEventListener('click', () => {
  const html = document.documentElement;
  const next = html.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
  html.setAttribute('data-theme', next);
  localStorage.setItem('feynTheme', next);
  updateThemeLabel();
});


// ===== 要素の取得 =====
const messagesEl   = document.getElementById('messages');
const textarea     = document.querySelector('.input-area textarea');
const sendBtn      = document.querySelector('.send-btn');
const teacherInput = document.getElementById('teacherName');
const subjectBadge = document.getElementById('subjectBadge');
const charRole     = document.getElementById('charRole');
const resetBtn     = document.querySelector('.reset-btn');
const hintBtn      = document.getElementById('hintBtn');
const revealBtn    = document.getElementById('revealBtn');

let sessionKey     = null;
let isBusy         = false;
let startAbortCtrl = null;
let startInFlight  = false;  // /api/start が完了するまで次の開始を防ぐ（無料枠の無駄遣い対策）
let currentSubject = null;   // 科目の識別名（学校を選ぶまでは null）
let reviewGapId    = null;  // 苦手ノートからの復習セッション中はギャップIDが入る
let assignmentId   = null;  // 先生からの課題セッション中は課題IDが入る

// ===== 会話の番号 =====
// AIの返事を待つ間に、科目を切り替えたり新しい会話を始めたりできる。待ち始めたときの番号と今の番号が
// 違えば「前の会話の返事」なので、今の画面には出さない。
// （sessionKey は「ユーザー＋科目」で決まり、同じ科目でやり直すと同じ値になるので、見分けるのには使えない）
let conversationId = 0;
let conversationOver = false;   // Feynが納得して終わった。ヒントと答えは、もう使えない

// 画面を新しい会話（または単元選び）に切り替える。前の会話の返事を待っていても、すぐ操作できるようにする
function beginConversation() {
  conversationId += 1;
  conversationOver = false;
  sessionKey    = null;
  startInFlight = false;
  isBusy        = false;
  sendBtn.disabled = false;
  resetXP();
  setExpression('normal');
  return conversationId;
}

function endConversation() {
  conversationOver   = true;
  hintBtn.disabled   = true;
  revealBtn.disabled = true;
}

// Feynのアイコン（LPのロゴと同じ、緑の丸に角帽）
const FEYN_AVATAR = '<div class="avatar" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M2 9.5 12 5l10 4.5L12 14z" fill="#FFFFFF"/>'
  + '<path d="M6.5 11.6V16c0 1.2 2.5 2.5 5.5 2.5s5.5-1.3 5.5-2.5v-4.4L12 14z" fill="#FFFFFF"/></svg></div>';

// ===== 学校（中学・高校・大学）ごとの科目と単元 =====
// 一覧はサーバーの curriculum.py の1か所にある（/api/curriculum）。ここには科目の名前を書かない。
// 科目の識別名（id）は学校をまたいで重ならない（中学の数学は「中学数学」、画面の名前 label は「数学」）
let curriculum   = null;   // { stages: [{ id, label, available, purposes, subjects }] }
let schoolStage  = null;   // 選んでいる学校。まだ選んでいなければ null
let studyPurpose = null;   // 受験（exam）・定期テスト（periodic）。大学は null

function stageInfo(id) {
  return (curriculum ? curriculum.stages : []).find(s => s.id === id) || null;
}

function subjectInfo(id) {
  for (const stage of (curriculum ? curriculum.stages : [])) {
    const found = stage.subjects.find(s => s.id === id);
    if (found) return { ...found, stage: stage.id };
  }
  return null;
}

// 画面に出す科目の名前。選んでいる学校と違う科目（中学の復習など）は、見分けられるように識別名で出す
function subjectLabel(id) {
  const info = subjectInfo(id);
  return info && (info.stage === schoolStage || !schoolStage) ? info.label : (id || '');
}


// ===== 科目カラー適用 =====
function applySubjectColor(subject) {
  const c = subjectInfo(subject) || { color: '#58CC02', dark: '#46A302' };
  document.documentElement.style.setProperty('--subject-color',      c.color);
  document.documentElement.style.setProperty('--subject-color-dark', c.dark);

  const tie    = document.getElementById('feynTie');
  const tieTip = document.getElementById('feynTieTip');
  if (tie) {
    tie.setAttribute('fill',    c.color);
    tieTip.setAttribute('fill', c.dark);
  }
}


// ===== キャラパネル更新 =====
function updateCharPanel(subject) {
  const label = subjectLabel(subject);
  subjectBadge.textContent = label;     // 科目の色は、名前の横の小さな点で見せる（style.css）
  charRole.textContent     = `${label === '大学' ? '大学の内容' : label}を教わる生徒役`;
  applySubjectColor(subject);
  updateStatsDisplay();
}


// ===== 設定値を読む =====
function getSettings() {
  const settings = {
    subject:       currentSubject,
    // 復習・課題は、学校を選ぶ前でも始められる（学校は科目から決まる）
    school_stage:  schoolStage || (subjectInfo(currentSubject) || {}).stage,
    study_purpose: studyPurpose,
    teacher_name:  teacherInput.value.trim() || '先生',
  };
  if (reviewGapId)  settings.gap_id        = reviewGapId;
  if (assignmentId) settings.assignment_id = assignmentId;
  return settings;
}

function escText(str) {
  return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

// ===== 数式（LaTeX）をKaTeXで描画 =====
const KATEX_DELIMITERS = [
  { left: '$$', right: '$$', display: true },
  { left: '\\[', right: '\\]', display: true },
  { left: '$', right: '$', display: false },
  { left: '\\(', right: '\\)', display: false },
];

// 数式の入力欄（MathLive）だけの書き方。KaTeX は知らないので、そのままだと赤い文字で出てしまう
const MATHLIVE_MACROS = {
  '\\differentialD': 'd', '\\capitalDifferentialD': 'D',
  '\\exponentialE': 'e', '\\imaginaryI': 'i', '\\imaginaryJ': 'j',
};
// 送る前に、ふつうの LaTeX に直す（AIにも、会話の記録にも、ふつうの書き方で残るように）
function plainLatex(latex) {
  return Object.entries(MATHLIVE_MACROS).reduce(
    (s, [from, to]) => s.replace(new RegExp('(\\\\[a-zA-Z]+)?' + from.replace('\\', '\\\\') + '(?![a-zA-Z])\\s*', 'g'),
      (_, before) => (before ? `${before} ${to}` : to)), latex);   // \cdot などの直後では、くっつかないように空ける
}

function renderMath(el) {
  if (window.renderMathInElement) {
    renderMathInElement(el, { delimiters: KATEX_DELIMITERS, throwOnError: false, macros: { ...MATHLIVE_MACROS } });
  }
}

// ===== チャット欄のスクロール =====
// scrollIntoView() はチャット欄だけでなくページ全体までスクロールさせることがあり、
// PCでは送信後にページが上にずれて下に余白が出る原因になっていた。
// チャット欄（messagesEl）の中だけを動かして、メッセージの先頭が見える位置に合わせる
// （短いメッセージは一番下までスクロールするだけになる。これまでの見え方と同じ）
function scrollToMessage(el) {
  if (!el || !messagesEl.contains(el)) return;
  const offset = el.getBoundingClientRect().top - messagesEl.getBoundingClientRect().top;
  messagesEl.scrollTo({ top: messagesEl.scrollTop + offset - 12, behavior: 'smooth' });
}

// ===== メッセージを追加 =====
// raw: true の場合のみ text をHTMLとして扱う（開発者が書いた定型文専用。ユーザー入力/AI応答は必ずエスケープする）
// Feynの返事のうち、最後の質問の文（「？」で終わる文）を赤ペンの下線にする。
// 数式（$ や \ を含む文）は、数式の描画を壊さないよう印を付けない
function markQuestion(escaped) {
  const re = /[^。！？!?\n]*[？?]/g;
  let last = null;
  let m;
  while ((m = re.exec(escaped)) !== null) last = { start: m.index, end: re.lastIndex };
  if (!last) return escaped;
  let start = last.start;
  while (start < last.end && /\s/.test(escaped[start])) start++;
  const sentence = escaped.slice(start, last.end);
  if (!sentence || /[$\\]/.test(sentence)) return escaped;
  return escaped.slice(0, start) + `<span class="ask">${sentence}</span>` + escaped.slice(last.end);
}

function addMessage(role, text, { raw = false } = {}) {
  const el = document.createElement('div');
  el.classList.add('message', role, 'pop-in');
  const bubbleHtml = raw ? text : (role === 'feyn' ? markQuestion(escText(text)) : escText(text));
  el.innerHTML = role === 'feyn'
    ? `${FEYN_AVATAR}<div class="bubble">${bubbleHtml}</div>`
    : `<div class="bubble">${bubbleHtml}</div>`;
  messagesEl.appendChild(el);
  renderMath(el.querySelector('.bubble'));
  scrollToMessage(el);
  return el;
}

// ===== ヒント・答えの表示用メッセージ（kind: 'hint' | 'answer'） =====
function addHelpMessage(kind, label, text) {
  const el = document.createElement('div');
  el.classList.add('message', 'feyn', 'pop-in');
  el.innerHTML = `${FEYN_AVATAR}<div class="bubble ${kind}"><strong>${escText(label)}</strong><br>${escText(text)}</div>`;
  messagesEl.appendChild(el);
  renderMath(el.querySelector('.bubble'));
  scrollToMessage(el);
  return el;
}


// ===== お知らせ・エラー（Feynのセリフではない案内。絵文字の代わりに、見出しの文字で区別する） =====
function addNotice(text, { error = false, label = null } = {}) {
  const heading = label || (error ? 'うまくいきませんでした' : 'お知らせ');
  const el = addHelpMessage(error ? 'notice error' : 'notice', heading, text);
  el.setAttribute('role', error ? 'alert' : 'status');
  return el;
}


// ===== 無料枠上限メッセージ（アップグレード導線つき） =====
function showUpgradePrompt(message) {
  const el = document.createElement('div');
  el.classList.add('message', 'feyn', 'pop-in');
  el.innerHTML = `
    ${FEYN_AVATAR}
    <div class="bubble">
      ${escText(message)}
      <div class="quick-replies">
        <button class="quick-reply" id="upgradeFromLimitBtn">有料プランを見る</button>
      </div>
    </div>
  `;
  messagesEl.appendChild(el);
  document.getElementById('upgradeFromLimitBtn').addEventListener('click', () => {
    window.location.href = '/mypage';
  });
  scrollToMessage(el);
  return el;
}


// ===== 考え中アニメーション =====
function addThinking() {
  const el = document.createElement('div');
  el.classList.add('message', 'feyn', 'thinking-msg');
  el.innerHTML = `
    ${FEYN_AVATAR}
    <div class="bubble thinking"><span></span><span></span><span></span></div>
  `;
  messagesEl.appendChild(el);
  scrollToMessage(el);
  return el;
}


// ===== Feynの表情変化 =====
function setExpression(state) {
  const mouth = document.getElementById('feynMouth');
  if (!mouth) return;
  if (state === 'thinking') {
    mouth.setAttribute('d', 'M 85 142 Q 100 144 115 142');
  } else if (state === 'happy') {
    mouth.setAttribute('d', 'M 74 132 Q 100 158 126 132');
  } else {
    mouth.setAttribute('d', 'M 80 136 Q 100 150 120 138');
  }
}


// ===== XPバー =====
function resetXP() {
  document.querySelector('.xp-fill').style.width = '0%';
  document.querySelector('.xp-percent').textContent = '0%';
  document.querySelectorAll('.star').forEach(s => s.classList.remove('active'));
  const area = document.getElementById('xpArea');
  if (area) area.classList.remove('is-full');
}

function setXP(percent) {
  document.querySelector('.xp-fill').style.width = `${percent}%`;
  document.querySelector('.xp-percent').textContent = `${percent}%`;
  const stars = document.querySelectorAll('.star');
  const count = Math.floor(percent / 25);
  stars.forEach((s, i) => s.classList.toggle('active', i < count));
  const area = document.getElementById('xpArea');
  if (area) area.classList.toggle('is-full', percent >= 100);
}


// ===== 紙吹雪 =====
function launchConfetti() {
  // 動きを減らす設定の人には出さない（納得度バーの「納得！」と結果の画面はそのまま出る）
  if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

  const canvas = document.getElementById('confettiCanvas');
  const ctx    = canvas.getContext('2d');
  canvas.width  = window.innerWidth;
  canvas.height = window.innerHeight;
  canvas.style.display = 'block';

  // 色は docs/DESIGN.md の色だけ（赤ペン・Feynの緑・蛍光ペンの黄・墨）
  const colors = ['#D4352A', '#58CC02', '#F2B705', '#1B2A33'];
  const pieces = Array.from({ length: 60 }, () => ({
    x:        Math.random() * canvas.width,
    y:        Math.random() * -200 - 20,
    w:        Math.random() * 12 + 6,
    h:        Math.random() * 7 + 4,
    color:    colors[Math.floor(Math.random() * colors.length)],
    rot:      Math.random() * 360,
    rotSpeed: Math.random() * 6 - 3,
    speed:    Math.random() * 4 + 2,
    wobble:   Math.random() * Math.PI * 2,
  }));

  const startTime = Date.now();
  let frame;

  function animate() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    let allDone = true;
    pieces.forEach(p => {
      p.y       += p.speed;
      p.rot     += p.rotSpeed;
      p.wobble  += 0.05;
      p.x       += Math.sin(p.wobble) * 1.5;
      if (p.y < canvas.height + 20) allDone = false;
      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(p.rot * Math.PI / 180);
      ctx.fillStyle = p.color;
      ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h);
      ctx.restore();
    });
    if (allDone || Date.now() - startTime > 1800) {
      canvas.style.display = 'none';
      return;
    }
    frame = requestAnimationFrame(animate);
  }
  animate();
}


// ===== サウンドエフェクト =====
let audioCtx = null;

function getAudioCtx() {
  if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  return audioCtx;
}

function playXPSound() {
  try {
    const ctx  = getAudioCtx();
    const osc  = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.frequency.setValueAtTime(440, ctx.currentTime);
    osc.frequency.exponentialRampToValueAtTime(660, ctx.currentTime + 0.12);
    gain.gain.setValueAtTime(0.12, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.25);
    osc.start(ctx.currentTime);
    osc.stop(ctx.currentTime + 0.25);
  } catch (e) {}
}

function playCompleteSound() {
  try {
    const ctx   = getAudioCtx();
    const notes = [523, 659, 784, 1047];
    notes.forEach((freq, i) => {
      const osc  = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.frequency.value = freq;
      const t = ctx.currentTime + i * 0.14;
      gain.gain.setValueAtTime(0.18, t);
      gain.gain.exponentialRampToValueAtTime(0.001, t + 0.4);
      osc.start(t);
      osc.stop(t + 0.4);
    });
  } catch (e) {}
}


// ===== 統計（サーバー保存。端末が変わっても引き継がれる） =====
let subjectStats = {};

function updateStatsDisplay() {
  const el = document.getElementById('statsDisplay');
  if (!el) return;
  const count = subjectStats[currentSubject] || 0;
  el.textContent = currentSubject ? `${subjectLabel(currentSubject)}のクリア ${count}回` : '';
}


// ===== 単元選択（科目を開いたら最初に表示する） =====
// clear:false を渡すと、既存の会話を消さずに選択肢メッセージを末尾に追加する
// pressed を渡したボタンは「今選んでいるもの」として見せる（true のときだけ印が付く）
function renderPicker(promptText, buttons, { clear = true } = {}) {
  if (clear) messagesEl.innerHTML = '';
  const btnHtml = buttons.map((b, i) => `<button class="quick-reply" data-idx="${i}"${b.pressed === undefined ? '' : ` aria-pressed="${b.pressed}"`}>${escText(b.label)}</button>`).join('');
  const el = document.createElement('div');
  el.classList.add('message', 'feyn', 'pop-in');
  el.innerHTML = `${FEYN_AVATAR}<div class="bubble">${promptText}<div class="quick-replies">${btnHtml}</div></div>`;
  messagesEl.appendChild(el);
  el.querySelectorAll('.quick-reply').forEach((btn, i) => {
    btn.addEventListener('click', () => {
      // 連打で同じボタンから二重にAPIが呼ばれ、無料枠を無駄に消費するのを防ぐ
      el.querySelectorAll('.quick-reply').forEach(b => b.disabled = true);
      buttons[i].onClick();
    });
  });
  scrollToMessage(el);
}

// ===== 先生からの課題を受け取る画面 =====
function showAssignmentPicker(assignments) {
  beginConversation();
  hintBtn.disabled   = true;
  revealBtn.disabled = true;

  const buttons = assignments.map(a => ({
    label: `${a.subject}${a.unit ? '・' + a.unit : '（おまかせ）'}`,
    onClick: () => {
      setSubject(a.subject);
      assignmentId = a.id;
      startSession(a.unit || undefined);
    },
  }));
  buttons.push({ label: '自分で科目を選ぶ', onClick: () => showUnitPicker(currentSubject) });

  const plural = assignments.length > 1 ? `（${assignments.length}件）` : '';
  renderPicker(`先生から課題が届いています！${plural}`, buttons);
}

function showUnitPicker(subject) {
  const stage = stageInfo(schoolStage);
  if (!stage) { showStagePicker(); return; }
  // 復習や課題のあとなど、選んでいる学校に無い科目から戻ってきたら、その学校の最初の科目にする
  if (!stage.subjects.some(s => s.id === subject)) subject = stage.subjects[0].id;
  setSubject(subject);

  beginConversation();
  assignmentId = null;
  hintBtn.disabled   = true;
  revealBtn.disabled = true;

  // 大学は科目も単元も決めないので、すぐに「説明したいこと」の入力欄を出す
  if (!stage.purposes.length) { showTopicInput(subject, { first: true }); return; }

  const categories = subjectInfo(subject).categories.map(c => c.label);
  const buttons = [
    { label: 'Feynにおまかせ', onClick: () => startSession() },
    { label: '説明したいことを入力する', onClick: () => showTopicInput(subject) },
    { label: '今解いてる問題を写真で見せる', onClick: () => showPhotoUploadPrompt() },
    ...categories.map(cat => ({ label: cat, onClick: () => showUnitSubPicker(subject, cat) })),
  ];
  renderPicker('今日はどの単元を教えてくれる？', buttons);
}

function showUnitSubPicker(subject, category) {
  const units = subjectInfo(subject).categories.find(c => c.label === category).units;
  const buttons = [
    { label: 'この中でおまかせ', onClick: () => startSession(category) },
    ...units.map(u => ({ label: u, onClick: () => startSession(u) })),
    { label: '← 戻る', onClick: () => showUnitPicker(subject) },
  ];
  renderPicker(`「${escText(category)}」のどこがいい？`, buttons);
}


// ===== テーマ指定（説明したいことを自分で入力して始める） =====
const TOPIC_MAX_LENGTH = 50;   // サーバー（tutoring.TOPIC_MAX_LENGTH）と同じ
// first: 大学のときのように、これが最初の画面（戻る先が無い。写真のボタンを一緒に出す）
function showTopicInput(subject, { first = false } = {}) {
  messagesEl.innerHTML = '';
  const el = document.createElement('div');
  el.classList.add('message', 'feyn', 'pop-in');
  el.innerHTML = `
    ${FEYN_AVATAR}
    <div class="bubble">
      ${first ? '今日は何を説明してくれる？分野とテーマを書いてね。' : '今日は何を説明してくれる？公式・定理・用語・しくみなど、説明できるようになりたいことを書いてね。'}
      <form class="topic-form" id="topicForm" novalidate>
        <label class="visually-hidden" for="topicInput">説明したいこと</label>
        <input id="topicInput" type="text" maxlength="${TOPIC_MAX_LENGTH}" autocomplete="off" enterkeyhint="go"
               placeholder="例: ${escText((subjectInfo(subject) || {}).example || '説明したいこと')}">
        <div class="topic-error" id="topicError" role="alert"></div>
        <div class="quick-replies">
          <button type="submit" class="quick-reply" id="topicStartBtn">これを説明する</button>
          <button type="button" class="quick-reply" id="topicBackBtn">${first ? '今解いてる問題を写真で見せる' : '← 戻る'}</button>
        </div>
      </form>
    </div>
  `;
  messagesEl.appendChild(el);
  const input = el.querySelector('#topicInput');
  const error = el.querySelector('#topicError');
  el.querySelector('#topicForm').addEventListener('submit', (e) => {
    e.preventDefault();
    const topic = input.value.trim();
    if (!topic) { error.textContent = '説明したいことを入力してね。'; input.focus(); return; }
    if (topic.length > TOPIC_MAX_LENGTH) { error.textContent = `${TOPIC_MAX_LENGTH}文字以内で入力してね。`; input.focus(); return; }
    el.querySelectorAll('button, input').forEach(b => b.disabled = true);
    startSession(undefined, { topic });
  });
  el.querySelector('#topicBackBtn').addEventListener('click', () => (first ? showPhotoUploadPrompt() : showUnitPicker(subject)));
  scrollToMessage(el);
  if (!first) input.focus({ preventScroll: true });   // 開いただけでキーボードが出ないように、押して開いたときだけ
}


// ===== セッション開始 =====
// 始められなかったとき、行き止まりにならないようにボタンを出す。
// retry: 同じ内容でもう一度始める関数。やり直しても同じ結果になるときは渡さない
function offerRestart(retry) {
  renderPicker('このあとどうする？', [
    ...(retry ? [{ label: 'もう一度試す', onClick: retry }] : []),
    { label: '最初から選び直す', onClick: backToStart },
  ], { clear: false });
}

function backToStart() {
  reviewGapId  = null;
  assignmentId = null;
  history.replaceState(null, '', '/');
  showUnitPicker(currentSubject);
}

// topic: テーマ指定モードで、生徒が入力した「説明したいこと」
async function startSession(unit, { topic = null } = {}) {
  // すでに /api/start が実行中なら無視する（無駄なGemini呼び出しを防ぐ）
  if (startInFlight) return;
  const conv = beginConversation();
  startInFlight = true;

  if (startAbortCtrl) startAbortCtrl.abort();
  startAbortCtrl = new AbortController();
  const signal = startAbortCtrl.signal;

  messagesEl.innerHTML = '';
  if (topic) addMessage('user', `「${topic}」を説明したい`);

  const thinkingEl = addThinking();
  const settings   = getSettings();
  if (unit) settings.unit = unit;
  if (topic) settings.topic = topic;

  try {
    const response = await fetch('/api/start', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify(settings),
      signal,
    });
    const data = await response.json();
    thinkingEl.remove();
    refreshLives();
    if (conv !== conversationId) return;   // 待つ間に別の会話へ移った（始めた会話は「学習のきろく」に残る）
    if (data.error) {
      if (data.upgrade_required) showUpgradePrompt(data.error);
      else if (data.birth_required) openBirthModal(() => showUnitPicker(currentSubject));
      else if (data.minors_closed) addNotice(data.error);
      else {
        addNotice(data.error, { error: true });
        if (response.status !== 403) offerRestart(response.status >= 500 ? () => startSession(unit, { topic }) : null);
      }
      return;
    }
    sessionKey = data.session_key;
    hintBtn.disabled   = false;
    revealBtn.disabled = false;
    addMessage('feyn', data.reply);
  } catch (e) {
    if (e.name !== 'AbortError' && conv === conversationId) {
      thinkingEl.remove();
      addNotice('接続エラーが発生しました。通信の状態を確かめて、もう一度試してください。', { error: true });
      offerRestart(() => startSession(unit, { topic }));
    } else {
      thinkingEl.remove();
    }
  } finally {
    if (conv === conversationId) startInFlight = false;
  }
}


// ===== 写真アップロード（自分が今解いてる問題について質問してもらう） =====
function showPhotoUploadPrompt() {
  const input = document.getElementById('photoUploadInput');
  input.value = ''; // 同じファイルを選び直しても change が発火するようにする
  input.click();
}

document.getElementById('photoUploadInput').addEventListener('change', (e) => {
  const file = e.target.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => showPhotoConfirm(reader.result.split(',')[1], file.type, reader.result);
  reader.readAsDataURL(file);
});

function showPhotoConfirm(base64, mimeType, dataUrl) {
  messagesEl.innerHTML = '';
  const el = document.createElement('div');
  el.classList.add('message', 'feyn', 'pop-in');
  el.innerHTML = `
    ${FEYN_AVATAR}
    <div class="bubble">
      この写真でよければ質問するね！
      <div class="photo-preview"><img src="${dataUrl}" alt="アップロードした問題"></div>
      <div class="quick-replies">
        <button class="quick-reply" id="photoSendBtn">これで質問してもらう</button>
        <button class="quick-reply" id="photoRetryBtn">選び直す</button>
      </div>
    </div>
  `;
  messagesEl.appendChild(el);
  document.getElementById('photoSendBtn').addEventListener('click', () => {
    el.querySelectorAll('.quick-reply').forEach(b => b.disabled = true);
    startSessionWithPhoto(base64, mimeType, dataUrl);
  });
  document.getElementById('photoRetryBtn').addEventListener('click', () => showPhotoUploadPrompt());
  scrollToMessage(el);
}

// アップロードした写真を会話に残しておく（あとで見返せるように）
function addImageMessage(dataUrl) {
  const el = document.createElement('div');
  el.classList.add('message', 'user', 'pop-in');
  el.innerHTML = `<div class="bubble"><div class="photo-preview" style="margin-top:0;"><img src="${dataUrl}" alt="アップロードした問題"></div></div>`;
  messagesEl.appendChild(el);
  scrollToMessage(el);
  return el;
}

async function startSessionWithPhoto(base64, mimeType, dataUrl) {
  if (startInFlight) return;
  const conv = beginConversation();
  startInFlight = true;

  if (startAbortCtrl) startAbortCtrl.abort();
  startAbortCtrl = new AbortController();
  const signal = startAbortCtrl.signal;

  messagesEl.innerHTML = '';
  addImageMessage(dataUrl);

  const thinkingEl = addThinking();
  const settings   = getSettings();
  settings.photo      = base64;
  settings.photo_mime = mimeType;

  try {
    const response = await fetch('/api/start', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify(settings),
      signal,
    });
    const data = await response.json();
    thinkingEl.remove();
    refreshLives();
    if (conv !== conversationId) return;   // 待つ間に別の会話へ移った（始めた会話は「学習のきろく」に残る）
    if (data.error) {
      if (data.upgrade_required) showUpgradePrompt(data.error);
      else if (data.birth_required) openBirthModal(() => showUnitPicker(currentSubject));
      else if (data.minors_closed) addNotice(data.error);
      else {
        addNotice(data.error, { error: true });
        if (response.status !== 403) offerRestart(response.status >= 500 ? () => startSessionWithPhoto(base64, mimeType, dataUrl) : null);
      }
      return;
    }
    sessionKey = data.session_key;
    hintBtn.disabled   = false;
    revealBtn.disabled = false;
    addMessage('feyn', data.reply);
  } catch (e) {
    if (e.name !== 'AbortError' && conv === conversationId) {
      thinkingEl.remove();
      addNotice('接続エラーが発生しました。通信の状態を確かめて、もう一度試してください。', { error: true });
      offerRestart(() => startSessionWithPhoto(base64, mimeType, dataUrl));
    } else {
      thinkingEl.remove();
    }
  } finally {
    if (conv === conversationId) startInFlight = false;
  }
}


// ===== 中断した学習を続きから再開する（学習のきろくから） =====
async function resumeSession(subject, dateStr, sessionId) {
  if (startInFlight) return;
  const conv = beginConversation();
  startInFlight = true;

  messagesEl.innerHTML = '';

  const thinkingEl = addThinking();

  try {
    const response = await fetch('/api/resume', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ subject, date: dateStr, session_id: sessionId || null }),
    });
    const data = await response.json();
    thinkingEl.remove();
    if (conv !== conversationId) return;
    if (data.error) {
      addNotice(data.error, { error: true });
      offerRestart(response.status >= 500 ? () => resumeSession(subject, dateStr, sessionId) : null);
      return;
    }

    sessionKey = data.session_key;
    hintBtn.disabled   = false;
    revealBtn.disabled = false;
    data.messages.forEach(m => addMessage(m.role === 'user' ? 'user' : 'feyn', m.message));
    setXP(data.progress || 0);
    scrollToMessage(messagesEl.lastElementChild);
    history.replaceState(null, '', '/');
  } catch (e) {
    thinkingEl.remove();
    if (conv !== conversationId) return;
    addNotice('接続エラーが発生しました。通信の状態を確かめて、もう一度試してください。', { error: true });
    offerRestart(() => resumeSession(subject, dateStr, sessionId));
  } finally {
    if (conv === conversationId) startInFlight = false;
  }
}


// ===== 会話終了後の結果画面 =====
// /api/complete が返す分析結果（テーマ・理解度・要約・理解の穴）をカードで見せる。
// 復習でFeynが聞く問い（suggested_question）は、先に見せると復習の効果が薄れるので出さない
const resultOverlay = document.getElementById('resultOverlay');
const resultCard    = document.getElementById('resultCard');

function understandingWord(score) {
  // 色は docs/DESIGN.md のトークン（Feynの緑・蛍光ペンの黄・補足の墨）
  if (score >= 80) return { word: 'しっかり理解できている', color: 'var(--brand)' };
  if (score >= 50) return { word: 'だいたいOK・あと一歩', color: 'var(--meter)' };
  return { word: 'まだあやふや', color: 'var(--ink-soft)' };
}

function resultHtml(result) {
  const a      = result.analysis;
  const labels = result.labels || {};
  const gaps   = a && Array.isArray(a.gaps) ? a.gaps : [];

  const badges = [];
  if (result.wasReview)     badges.push('苦手を解決');
  if (result.wasAssignment) badges.push('課題を提出');

  let html = `
    <div class="result-head">
      <div class="result-title" id="resultTitle">${escText(subjectLabel(result.subject))} クリア！</div>
      ${a && a.topic ? `<div class="result-topic">テーマ：${escText(a.topic)}</div>` : ''}
    </div>`;
  if (badges.length) {
    html += `<div class="result-badges">${badges.map(b => `<span class="result-badge">${escText(b)}</span>`).join('')}</div>`;
  }

  if (a) {
    const score = Math.max(0, Math.min(100, Math.round(Number(a.understanding_score) || 0)));
    const u = understandingWord(score);
    html += `
      <div class="result-section">
        <div class="result-label">理解度</div>
        <div class="result-score-row">
          <span class="result-score">${score}</span><span class="result-score-max">/ 100</span>
          <span class="result-score-word">${u.word}</span>
        </div>
        <div class="result-meter"><div class="result-meter-fill" style="width:0%; background:${u.color}" data-width="${score}"></div></div>
        ${a.summary ? `<div class="result-summary">${escText(a.summary)}</div>` : ''}
      </div>`;
    if (gaps.length) {
      html += `
        <div class="result-section">
          <div class="result-label">見つかった理解の穴（${gaps.length}件）</div>
          ${gaps.map(g => `
            <div class="result-gap">
              <div class="result-gap-type">${escText(labels[g.gap_type] || '理解の抜け')}</div>
              <div class="result-gap-desc">${escText(g.description || '')}</div>
              ${g.evidence ? `<div class="result-gap-evidence">あなたの説明：「${escText(g.evidence)}」</div>` : ''}
            </div>`).join('')}
          <div class="result-note">苦手ノートに記録したよ。復習どきになったら、Feynがもう一度聞きに来る！</div>
        </div>`;
    } else {
      html += `
        <div class="result-section">
          <div class="result-label">理解の穴</div>
          <div class="result-summary">今回は穴が見つからなかった！ 完璧な説明だったね。</div>
        </div>`;
    }
  } else {
    html += `
      <div class="result-section">
        <div class="result-summary">クリアは記録したよ！ 今回は理解度の分析ができなかった（AIが混み合っていたのかも）。</div>
      </div>`;
  }

  const gapsLink = (gaps.length > 0 || result.wasReview)
    ? '<a class="result-secondary" href="/mypage?tab=gaps">苦手ノートを見る</a>' : '';
  html += `<div class="result-actions">${gapsLink}<button class="result-primary" id="resultClose">閉じる</button></div>`;
  return html;
}

function showResult(result) {
  resultCard.innerHTML = resultHtml(result);
  renderMath(resultCard);
  resultOverlay.style.display = 'flex';
  resultCard.scrollTop = 0;
  const closeBtn = document.getElementById('resultClose');
  closeBtn.addEventListener('click', closeResult);
  // 閉じるボタンにフォーカスを移すとき、カードが一番下までスクロールされて
  // 上の見出し（クリアしたこと・理解度）が見えなくならないようにする
  closeBtn.focus({ preventScroll: true });
  // メーターが0から伸びるように、表示した次のフレームで幅を入れる
  requestAnimationFrame(() => requestAnimationFrame(() => {
    resultCard.querySelectorAll('.result-meter-fill').forEach(el => { el.style.width = `${el.dataset.width}%`; });
  }));
}

function closeResult() {
  resultOverlay.style.display = 'none';
}

resultOverlay.addEventListener('click', (e) => { if (e.target === resultOverlay) closeResult(); });
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && resultOverlay.style.display !== 'none') closeResult();
});

// 結果画面を閉じた後でも、もう一度開けるボタンを会話の中に残す
function addResultReopenButton(result) {
  const el = document.createElement('div');
  el.classList.add('message', 'feyn', 'pop-in');
  el.innerHTML = `
    ${FEYN_AVATAR}
    <div class="bubble">
      <div class="quick-replies" style="margin-top:0;">
        <button class="quick-reply">今回の結果をもう一度見る</button>
      </div>
    </div>`;
  el.querySelector('.quick-reply').addEventListener('click', () => showResult(result));
  messagesEl.appendChild(el);
  scrollToMessage(el);
}


// ===== メッセージ送信 =====
// 送れなかった文は、打ち直さなくて済むように入力欄へ戻す（待つ間に次の文を打っていたら、その前に足す）
function putBackUnsent(text, bubbleEl) {
  bubbleEl.remove();
  textarea.value = textarea.value.trim() ? `${text}\n${textarea.value}` : text;
  fitTextarea();
}

// 送れなかった発言の番号。同じ会話で同じ文を送り直すときは同じ番号を付け、サーバーに「さっきの続き」と伝える
// （サーバーには届いていて返事だけ届かなかったとき、二重に記録されず、その返事が返ってくる）
let unsent = null;   // { conv, text, id }
function messageIdFor(conv, text) {
  if (!unsent || unsent.conv !== conv || unsent.text !== text) {
    unsent = { conv, text, id: `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}` };
  }
  return unsent.id;
}

let notStartedNotice = null;   // 続けて押しても、同じ案内を並べない

async function sendMessage() {
  // 聞き取り中なら止める（止めた後に届く認識結果で、送った文章が入力欄に戻らないようにする）
  if (micActive) stopVoiceInput();
  const text = textarea.value.trim();
  if (!text || isBusy || startInFlight) return;
  if (!sessionKey) {
    // 何も言わないと、送信ボタンが壊れているように見える
    if (!notStartedNotice || !notStartedNotice.isConnected) {
      notStartedNotice = addNotice('まだ会話が始まっていません。先に、教える内容を上から選んでね。書いた文は、入力欄に残っています。');
    }
    return;
  }

  // 返事を待つ間に科目や会話が変わってもよいように、送ったときの値を覚えておく
  const conv = conversationId;
  const sent = {
    subject: currentSubject,
    gap_id: reviewGapId, assignment_id: assignmentId,
    session_key: sessionKey,
  };

  isBusy = true;
  sendBtn.disabled = true;
  setExpression('thinking');

  const userEl = addMessage('user', text);
  textarea.value = '';
  fitTextarea();

  const thinkingEl = addThinking();

  try {
    const response = await fetch('/api/chat', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ message: text, session_key: sent.session_key, message_id: messageIdFor(conv, text) }),
    });
    const data = await response.json();
    thinkingEl.remove();

    // 待つ間に別の会話へ移っていたら、返事は今の画面に出さない（会話は「学習のきろく」に残っている）。
    // Feynが納得して終わっていたときの完了の処理だけは、抜けないように行う
    if (conv !== conversationId) {
      if (data.is_done) completeSession(sent, conv);
      return;
    }

    setExpression('normal');
    if (response.status === 429) {
      putBackUnsent(text, userEl);
      addMessage('feyn', '本日のAPI利用上限に達しました。明日また試してみてね！');
    } else if (response.status === 503) {
      putBackUnsent(text, userEl);
      addMessage('feyn', 'ごめん、今AIサーバーが混み合ってる。少し待ってからもう一回送ってみて！');
    } else if (data.error && data.error.includes('もう終わっています')) {
      // Feynが納得した返事が、通信切れで届いていなかったとき。完了の処理が抜けないように、ここで行う
      setXP(100);
      endConversation();
      addNotice('Feynはもう納得していて、この会話は終わっています。新しい会話を始めてね。');
      completeSession(sent, conv);
    } else if (data.error) {
      putBackUnsent(text, userEl);
      if (data.error.includes('セッションが見つかりません')) {
        addNotice('しばらく時間がたっていたので、会話を読み込み直しています…');
        startSession();
      } else {
        addNotice(data.error, { error: true });
      }
    } else {
      unsent = null;   // 届いたので、次に同じ文（「わからない」など）を送っても別の発言になる
      setXP(data.progress ?? 0);
      playXPSound();
      if (data.is_done) {
        setExpression('happy');
        endConversation();
      }
      addMessage('feyn', data.reply);
      if (data.is_done) {
        setTimeout(() => {
          launchConfetti();
          playCompleteSound();
        }, 400);
        completeSession(sent, conv);
      }
    }
  } catch (e) {
    // 通信が切れた・サーバーが返事を返せなかった。すぐ送り直せる状態に戻す
    thinkingEl.remove();
    if (conv !== conversationId) return;
    setExpression('normal');
    putBackUnsent(text, userEl);
    addNotice('送れませんでした。書いた文は入力欄に戻しました。通信の状態を確かめて、もう一度送ってください。', { error: true });
  } finally {
    // 別の会話へ移ったあとは、今の会話の「送信中」を勝手に解かない
    if (conv === conversationId) {
      isBusy = false;
      sendBtn.disabled = false;
    }
  }
}

// ===== 会話の完了（分析の結果・苦手ノート・課題の記録） =====
function completeSession(sent, conv) {
  // 結果画面は紙吹雪を少し見せてから出す
  const doneAt = Date.now();
  fetch('/api/complete', {
    method:  'POST',
    headers: { 'Content-Type': 'application/json' },
    body:    JSON.stringify(sent),
  }).then(async (res) => {
    const wasReview     = !!sent.gap_id;
    const wasAssignment = !!sent.assignment_id;
    // 分析を待つ間に別の会話へ移っていたら、今の会話の復習・課題の印や画面には触らない
    const stillHere = () => conv === conversationId;
    if (stillHere()) {
      reviewGapId  = null;
      assignmentId = null;
      history.replaceState(null, '', '/');
    }

    // ギャップ分析の結果を「今日の気づき」として表示
    const c = await res.json().catch(() => ({}));
    if (wasReview && stillHere()) {
      addMessage('feyn', 'この苦手は<strong>解決済み</strong>にしたよ！ <a href="/mypage?tab=gaps">苦手ノートを見る</a>', { raw: true });
    }
    if (wasAssignment && stillHere()) {
      addMessage('feyn', '先生からの<strong>課題</strong>を終えたよ！お疲れさま！', { raw: true });
    }
    if (stillHere() && c.analysis && c.analysis.gaps && c.analysis.gaps.length > 0) {
      const items = c.analysis.gaps.map(g => `・${escText(g.description)}`).join('<br>');
      addMessage('feyn',
        `<strong>今日の気づき</strong>（テーマ: ${escText(c.analysis.topic)}）<br>${items}<br>` +
        `<a href="/mypage?tab=gaps">苦手ノートに記録したよ。あとで復習しよう！</a>`,
        { raw: true });
    }

    // 結果画面（理解度・理解の穴をカードで表示）
    if (res.ok) {
      const result = {
        subject: sent.subject, analysis: c.analysis || null, labels: c.labels || {},
        wasReview, wasAssignment,
      };
      setTimeout(() => showResult(result), Math.max(0, 1500 - (Date.now() - doneAt)));
      if (stillHere()) addResultReopenButton(result);
    }

    fetchStreak();
    const r = await fetch('/api/me');
    if (r.ok) {
      const u = await r.json();
      updateStatus(u.total_clears || 0);
      subjectStats = u.subject_clears || {};
      updateStatsDisplay();
      updateGapsBadge(u.due_reviews || 0);
    }
  }).catch(() => {});
}


// ===== 科目ボタン =====
// 科目の一覧（選んだ学校の科目だけを出す。大学は科目を決めないので出さない）
const subjectListEl = document.getElementById('subjectList');
const stageBtn      = document.getElementById('stageBtn');

function renderSubjectList() {
  const stage = stageInfo(schoolStage);
  const subjects = stage && stage.purposes.length ? stage.subjects : [];
  subjectListEl.innerHTML = subjects.map(s =>
    `<div class="subject" data-subject="${escText(s.id)}" role="button" tabindex="0">${escText(s.label)}</div>`).join('');
  document.getElementById('subjectLabel').hidden = subjects.length === 0;

  stageBtn.hidden = !stage;
  if (!stage) return;
  const purpose = stage.purposes.find(p => p.id === studyPurpose);
  document.getElementById('stageName').textContent    = stage.label;
  document.getElementById('stagePurpose').textContent = purpose ? purpose.label : '';
  stageBtn.setAttribute('aria-label', `学校と目的を変える（今は ${stage.label}${purpose ? '・' + purpose.label : ''}）`);
}

function setSubject(id) {
  currentSubject = id;
  subjectListEl.querySelectorAll('.subject').forEach(b => {
    const on = b.dataset.subject === id;
    b.classList.toggle('active', on);
    if (on) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current');
    // スマホでは横に並んでいるので、選んでいる科目が隠れていたら見える所まで動かす
    if (on && subjectListEl.scrollWidth > subjectListEl.clientWidth) {
      subjectListEl.scrollLeft = b.offsetLeft - subjectListEl.offsetLeft - (subjectListEl.clientWidth - b.offsetWidth) / 2;
    }
  });
  updateCharPanel(id);
}

function chooseSubject(btn) {
  reviewGapId  = null;
  assignmentId = null;
  history.replaceState(null, '', '/');
  showUnitPicker(btn.dataset.subject);
}
subjectListEl.addEventListener('click', (e) => {
  const btn = e.target.closest('.subject');
  if (btn) chooseSubject(btn);
});
subjectListEl.addEventListener('keydown', (e) => {   // キーボードでも選べるように
  const btn = e.target.closest('.subject');
  if (btn && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); chooseSubject(btn); }
});


// ===== 学校と目的を選ぶ（最初の1回と、「高校・受験」のボタンを押したとき） =====
function showStagePicker() {
  beginConversation();
  reviewGapId  = null;
  assignmentId = null;
  history.replaceState(null, '', '/');
  hintBtn.disabled   = true;
  revealBtn.disabled = true;

  const buttons = curriculum.stages.filter(s => s.available).map(s => ({
    label: s.label,
    pressed: s.id === schoolStage,
    onClick: () => (s.purposes.length ? showPurposePicker(s) : saveStudy(s.id, null)),
  }));
  if (schoolStage) buttons.push({ label: '← 戻る', onClick: () => showUnitPicker(currentSubject) });
  renderPicker('今、どこで勉強してる？', buttons);
}

function showPurposePicker(stage) {
  const buttons = stage.purposes.map(p => ({
    label: p.label,
    pressed: stage.id === schoolStage && p.id === studyPurpose,
    onClick: () => saveStudy(stage.id, p.id),
  }));
  buttons.push({ label: '← 戻る', onClick: showStagePicker });
  renderPicker(`${escText(stage.label)}だね。どっちの勉強をする？`, buttons);
}

function saveStudy(stage, purpose) {
  schoolStage  = stage;
  studyPurpose = purpose;
  renderSubjectList();
  showUnitPicker(currentSubject);
  // 保存に失敗しても、今の画面ではそのまま使える（次に開いたとき、もう一度聞く）
  fetch('/api/profile/study', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ school_stage: stage, study_purpose: purpose }),
  }).catch(() => {});
}

stageBtn.addEventListener('click', showStagePicker);


// ===== リセットボタン =====
resetBtn.addEventListener('click', backToStart);


// ===== 送信ボタン / Enterで送信・Shift+Enterで改行 =====
// スマホ（タッチ端末）はソフトキーボードにShiftを押しながらのEnterが無いため、
// Enterは改行のままにして送信は送信ボタンで行う。
const isTouchDevice = window.matchMedia('(pointer: coarse)').matches;
sendBtn.addEventListener('click', sendMessage);

// ===== 入力欄の高さ（打った文に合わせて数行まで伸ばす） =====
// CSS の field-sizing に対応していないブラウザ（今の iPhone の Safari など）だけ、JSで高さを合わせる。
// 上限（max-height）は CSS が決め、それより長い文は入力欄の中でスクロールする
const textareaGrowsByItself = window.CSS && CSS.supports && CSS.supports('field-sizing', 'content');
const narrowQuery = window.matchMedia('(max-width: 768px)');
function fitTextarea() {
  if (textareaGrowsByItself || !narrowQuery.matches) return;
  textarea.style.height = '';
  const css = getComputedStyle(textarea);
  const min = parseFloat(css.minHeight) || 0;
  const border = parseFloat(css.borderTopWidth) + parseFloat(css.borderBottomWidth);
  textarea.style.height = Math.max(min, textarea.scrollHeight + border) + 'px';
}
textarea.addEventListener('input', fitTextarea);

// ===== キーボードが出たら、会話の一番下（最新のメッセージ）を見せる =====
// （キーボードの検出と画面の詰め方は index.html の setAppHeight と style.css の .kb-open）
function scrollMessagesToBottom() {
  messagesEl.scrollTop = messagesEl.scrollHeight;
}
textarea.addEventListener('focus', () => {
  if (!narrowQuery.matches) return;
  // キーボードが出きって高さが変わったあとにも、もう一度合わせる
  requestAnimationFrame(scrollMessagesToBottom);
  setTimeout(scrollMessagesToBottom, 400);
});
document.addEventListener('feyn:keyboard', () => {
  if (document.activeElement === textarea) requestAnimationFrame(scrollMessagesToBottom);
});
textarea.addEventListener('keydown', (e) => {
  if (e.key !== 'Enter') return;
  // 日本語入力の変換を確定するEnterでは送信しない（keyCode 229は一部ブラウザの変換中）
  if (e.isComposing || e.keyCode === 229) return;
  const sendWithEnter = !isTouchDevice && !e.shiftKey;
  if (sendWithEnter || e.ctrlKey || e.metaKey) {
    e.preventDefault();
    sendMessage();
  }
});

// ===== 音声入力（ブラウザ標準の Web Speech API） =====
// 口で説明するほうがファインマン学習法らしいので、話した言葉をそのまま入力欄に入れる。
// 対応していないブラウザ（Firefoxなど）ではボタンを出さない。
// 注意: Chromeなどでは、声はブラウザの提供元（Googleなど）の音声認識サービスに送られて文字になる。
// Feynのサーバーには文字になった結果しか届かない（初回にそのことを知らせる）
const micBtn = document.getElementById('micBtn');
let recognition = null;
let micActive   = false;
let micBaseText = '';   // 聞き取りを始めたときに入力欄に入っていた文字（その後ろに足していく）

function getSpeechRecognition() {
  return window.SpeechRecognition || window.webkitSpeechRecognition || null;
}

function setMicState(active) {
  micActive = active;
  micBtn.classList.toggle('recording', active);
  micBtn.setAttribute('aria-pressed', active ? 'true' : 'false');
  micBtn.title = active ? '音声入力を止める' : '音声で入力';
}

function showVoiceNoticeOnce() {
  let shown = false;
  try { shown = localStorage.getItem('feynVoiceNotice') === '1'; } catch (e) { /* 保存できない環境でも動かす */ }
  if (shown) return;
  addNotice('話した声は、ブラウザの音声認識サービス（Chromeの場合はGoogle）で文字に変換されてから入力欄に入るよ。送信する前に、内容を確認してね。', { label: '音声入力' });
  try { localStorage.setItem('feynVoiceNotice', '1'); } catch (e) { /* 次回もう一度出るだけ */ }
}

function startVoiceInput() {
  const Ctor = getSpeechRecognition();
  if (!Ctor || micActive) return;
  showVoiceNoticeOnce();

  recognition = new Ctor();
  recognition.lang = 'ja-JP';
  recognition.interimResults = true;   // 話している途中の文字も見せる
  recognition.continuous = true;       // 止めるまで聞き続ける
  micBaseText = textarea.value;

  recognition.onresult = (event) => {
    let finalText = '';
    let interimText = '';
    for (let i = 0; i < event.results.length; i++) {
      const result = event.results[i];
      if (result.isFinal) finalText += result[0].transcript;
      else interimText += result[0].transcript;
    }
    textarea.value = micBaseText + finalText + interimText;
    fitTextarea();
  };
  recognition.onerror = (event) => {
    if (event.error === 'not-allowed' || event.error === 'service-not-allowed') {
      addNotice('マイクが使えないみたい。ブラウザの設定で、このサイトのマイクを許可してね。', { label: '音声入力' });
    } else if (event.error === 'no-speech') {
      addNotice('声が聞こえなかったよ。もう一度マイクを押して話してみて。', { label: '音声入力' });
    } else if (event.error !== 'aborted') {
      addNotice('音声入力がうまく動かなかった。文字で入力してみてね。', { label: '音声入力' });
    }
  };
  recognition.onend = () => setMicState(false);

  try {
    recognition.start();
    setMicState(true);
  } catch (e) {
    setMicState(false);
  }
}

function stopVoiceInput() {
  if (recognition) {
    // 止めた後に遅れて届く結果で入力欄が書き換わらないよう、先に受け取りをやめる
    recognition.onresult = null;
    recognition.onerror = null;
    try { recognition.stop(); } catch (e) { /* すでに止まっている */ }
  }
  setMicState(false);
}

if (getSpeechRecognition() && micBtn) {
  micBtn.style.display = '';
  micBtn.addEventListener('click', () => (micActive ? stopVoiceInput() : startVoiceInput()));
}

// ===== PCでページ全体がずれたら元に戻す =====
// 画面は「各パネルの中だけがスクロールする」作りなので、ページ全体がスクロールすることはない想定。
// それでも拡張機能やブラウザの都合でずれると、上が切れて下に余白が出るため、すぐ一番上に戻す。
// スマホはソフトキーボードの開閉でブラウザがページを動かすので、ここでは扱わない
// （index.html の setAppHeight が、見えている範囲に合わせて戻す）
if (!isTouchDevice) {
  const resetPageScroll = () => {
    if (window.scrollX !== 0 || window.scrollY !== 0) window.scrollTo(0, 0);
    if (document.body.scrollTop !== 0) document.body.scrollTop = 0;
  };
  window.addEventListener('scroll', resetPageScroll, { passive: true });
  document.body.addEventListener('scroll', resetPageScroll, { passive: true });
}


// ===== 数式入力モーダル（MathLiveで組み立ててLaTeXとして挿入） =====
const mathBtn          = document.getElementById('mathBtn');
const mathModalOverlay = document.getElementById('mathModalOverlay');
const mathField        = document.getElementById('mathField');
const mathCancelBtn    = document.getElementById('mathCancelBtn');
const mathInsertBtn    = document.getElementById('mathInsertBtn');

function openMathModal() {
  mathModalOverlay.style.display = 'flex';
  mathField.value = '';
  setTimeout(() => mathField.focus(), 50);
}

function closeMathModal() {
  mathModalOverlay.style.display = 'none';
}

function insertAtCursor(text) {
  const start  = textarea.selectionStart;
  const end    = textarea.selectionEnd;
  const before = textarea.value.slice(0, start);
  const after  = textarea.value.slice(end);
  textarea.value = `${before}${text}${after}`;
  fitTextarea();
  const cursor = start + text.length;
  textarea.focus();
  textarea.setSelectionRange(cursor, cursor);
}

mathBtn.addEventListener('click', openMathModal);
mathCancelBtn.addEventListener('click', closeMathModal);
mathModalOverlay.addEventListener('click', (e) => {
  if (e.target === mathModalOverlay) closeMathModal();
});
mathField.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') {
    e.preventDefault();
    mathInsertBtn.click();
  }
});
mathInsertBtn.addEventListener('click', () => {
  // 未入力のプレースホルダーはKaTeXが解釈できないので取り除く
  const latex = plainLatex(mathField.value.trim().replace(/\\placeholder\{\}/g, ''));
  if (latex) insertAtCursor(`$${latex}$`);
  closeMathModal();
});

// よく使う記号・構造をワンタップで挿入するクイックボタン
document.querySelectorAll('.math-quick-row button').forEach(btn => {
  btn.addEventListener('click', () => {
    mathField.insert(btn.dataset.insert);
    mathField.focus();
  });
});


// ===== ヒント =====
hintBtn.addEventListener('click', async () => {
  if (!sessionKey || hintBtn.disabled) return;
  hintBtn.disabled   = true;
  revealBtn.disabled = true;

  const conv       = conversationId;
  const thinkingEl = addThinking();
  try {
    const res  = await fetch('/api/hint', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_key: sessionKey }),
    });
    const data = await res.json();
    thinkingEl.remove();
    if (conv !== conversationId) return;   // 待つ間に別の会話へ移った
    if (data.error) {
      addNotice(data.error, { error: true });
    } else {
      addHelpMessage('hint', 'ヒント', data.hint);
    }
  } catch (e) {
    thinkingEl.remove();
    if (conv !== conversationId) return;
    addNotice('接続エラーが発生しました。通信の状態を確かめて、もう一度送ってください。', { error: true });
  } finally {
    if (conv === conversationId) {   // 待つ間に会話が終わっていたら、押せないままにする
      hintBtn.disabled   = conversationOver;
      revealBtn.disabled = conversationOver;
    }
  }
});


// ===== 答えを見る =====
revealBtn.addEventListener('click', async () => {
  if (!sessionKey || revealBtn.disabled) return;
  if (!window.confirm('答えを見ると、自分で考える機会が減っちゃうよ。それでも見る？')) return;

  hintBtn.disabled   = true;
  revealBtn.disabled = true;

  const conv       = conversationId;
  const thinkingEl = addThinking();
  try {
    const res  = await fetch('/api/reveal', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_key: sessionKey }),
    });
    const data = await res.json();
    thinkingEl.remove();
    if (conv !== conversationId) return;   // 待つ間に別の会話へ移った
    if (data.error) {
      addNotice(data.error, { error: true });
      return;
    }
    addHelpMessage('answer', '答え', data.answer);
    renderPicker('答えを確認したね！このあとどうする？', [
      { label: '今から説明してみる', onClick: () => { textarea.focus(); } },
      { label: '今日はここまでにする', onClick: () => { window.location.href = '/mypage?tab=history'; } },
    ], { clear: false });
  } catch (e) {
    thinkingEl.remove();
    if (conv !== conversationId) return;
    addNotice('接続エラーが発生しました。通信の状態を確かめて、もう一度送ってください。', { error: true });
  } finally {
    if (conv === conversationId) {   // 待つ間に会話が終わっていたら、押せないままにする
      hintBtn.disabled   = conversationOver;
      revealBtn.disabled = conversationOver;
    }
  }
});


// ===== ニックネーム保存 =====
let nameTimer = null;
teacherInput.addEventListener('input', () => {
  clearTimeout(nameTimer);
  nameTimer = setTimeout(async () => {
    const name = teacherInput.value.trim();
    if (!name) return;
    try {
      const res = await fetch('/api/update-name', {
        method:  'POST',
        headers: { 'Content-Type': 'application/json' },
        body:    JSON.stringify({ name }),
      });
      if (!res.ok) throw new Error('update-name');
    } catch (e) {
      addNotice('ニックネームを保存できませんでした。もう一度入力してください。');
    }
  }, 800);
});


// ===== 秘密の質問設定 =====
const securityModal = document.getElementById('securityModal');
document.getElementById('securityBtn').addEventListener('click', () => {
  securityModal.style.display = 'flex';
});
document.getElementById('sqClose').addEventListener('click', () => {
  securityModal.style.display = 'none';
});
document.getElementById('sqSave').addEventListener('click', async () => {
  const question = document.getElementById('sqSelect').value;
  const answer   = document.getElementById('sqAnswer').value.trim();
  const errEl    = document.getElementById('sqError');
  errEl.textContent = '';
  if (!question) { errEl.textContent = '質問を選んでください'; return; }
  if (!answer)   { errEl.textContent = '答えを入力してください'; return; }

  const saveBtn = document.getElementById('sqSave');
  saveBtn.disabled = true;
  try {
    const res  = await fetch('/api/set-security-question', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ security_question: question, security_answer: answer }),
    });
    const data = await res.json();
    if (!res.ok) { errEl.textContent = data.error || '保存できませんでした'; return; }
    securityModal.style.display = 'none';
    document.getElementById('securityBtn').style.display = 'none';
  } catch (e) {
    errEl.textContent = '通信に失敗しました。もう一度お試しください';
  } finally {
    saveBtn.disabled = false;
  }
});


// ===== マイページ（偏差値・苦手ノート・学習のきろく） =====
document.getElementById('mypageBtn').addEventListener('click', () => {
  window.location.href = '/mypage';
});


// ===== ログアウト =====
document.getElementById('logoutBtn').addEventListener('click', async () => {
  try {
    const res = await fetch('/api/logout', { method: 'POST' });
    if (!res.ok) throw new Error('logout');
  } catch (e) {
    // 黙って止まると、ログアウトできたと思って席を離れてしまう（共用のPCで困る）
    alert('通信に失敗しました。まだログアウトできていません。もう一度お試しください。');
    return;
  }
  window.location.href = '/login';
});


// ===== 自動ログアウト（30分操作がなければログアウトする） =====
const AUTO_LOGOUT_MS = 30 * 60 * 1000;
// ログインはタブどうしで共通なので、最後に操作した時刻も端末に置いて共有する
// （放っておいたタブが、別のタブで使っている人までログアウトさせないように。マイページなどの画面も同じ所に書く）
const LAST_ACTIVE_KEY = 'feynLastActive';
let autoLogoutTimer = null;
let lastActiveSaved = 0;

function resetAutoLogoutTimer() {
  const now = Date.now();
  if (now - lastActiveSaved > 10000) {   // マウスが動くたびには書かない
    lastActiveSaved = now;
    localStorage.setItem(LAST_ACTIVE_KEY, now);
  }
  waitForAutoLogout(AUTO_LOGOUT_MS);
}

function waitForAutoLogout(ms) {
  if (autoLogoutTimer) clearTimeout(autoLogoutTimer);
  autoLogoutTimer = setTimeout(async () => {
    const left = AUTO_LOGOUT_MS - (Date.now() - Number(localStorage.getItem(LAST_ACTIVE_KEY)));
    if (left > 0) { waitForAutoLogout(left); return; }   // 別のタブで使っている
    await fetch('/api/logout', { method: 'POST' }).catch(() => {});
    window.location.href = '/login?timeout=1';
  }, ms);
}

['mousemove', 'keydown', 'mousedown', 'touchstart', 'scroll'].forEach(evt => {
  document.addEventListener(evt, resetAutoLogoutTimer, { passive: true });
});
resetAutoLogoutTimer();


// ===== レベル計算 =====
function getLevel(total) {
  if (total >= 50) return { level: 6, label: '伝説',       color: '#FF6B35' };
  if (total >= 30) return { level: 5, label: 'マスター',   color: '#8B5CF6' };
  if (total >= 15) return { level: 4, label: 'エキスパート', color: '#F97316' };
  if (total >= 8)  return { level: 3, label: '中級者',     color: '#3B82F6' };
  if (total >= 3)  return { level: 2, label: '初学者',     color: '#10B981' };
  return           { level: 1, label: 'ビギナー',          color: '#AFAFAF' };
}

function updateGapsBadge(count) {
  const btn = document.getElementById('mypageBtn');
  const n = Number(count) || 0;
  // 復習どきの苦手の数。スマホではメニューのボタンにも赤い点を出す
  if (btn) btn.innerHTML = n > 0 ? `マイページ<span class="count" aria-label="復習どき ${n}件">${n}</span>` : 'マイページ';
  const dot = document.getElementById('menuDot');
  if (dot) dot.hidden = n === 0;
}

function updateStatus(totalClears) {
  const xpEl    = document.getElementById('xpCount');
  const lvEl    = document.getElementById('levelBadge');
  if (xpEl) xpEl.textContent = totalClears * 10;
  if (lvEl) {
    const lv = getLevel(totalClears);
    lvEl.textContent        = `Lv.${lv.level} ${lv.label}`;   // 色分けはしない（docs/DESIGN.md）
  }
}

// ===== ストリーク =====
async function fetchStreak() {
  try {
    const res = await fetch('/api/streak');
    const data = await res.json();
    const el = document.getElementById('streakCount');
    if (el) el.textContent = data.streak ?? 0;
  } catch (e) {}
}

// ===== 無料プランのライフ表示（3個まで・2時間で1つ回復。残りを丸い印と数字で見せる） =====
function renderLivesDisplay(status) {
  const el = document.getElementById('livesDisplay');
  if (!el) return;

  if (!status) {
    el.innerHTML = '<div class="lives-row"><span class="lives-label">ライフ</span><span class="lives-value">無制限</span></div>';
    el.setAttribute('aria-label', 'ライフ 無制限');
    el.style.display = 'flex';
    return;
  }

  const dots = Array.from({ length: status.max_lives }, (_, i) =>
    `<span class="life${i < status.lives ? ' on' : ''}"></span>`
  ).join('');

  let timerHtml = '';
  if (status.next_recovery_seconds != null) {
    const mins = Math.max(1, Math.ceil(status.next_recovery_seconds / 60));
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    const timerText = h > 0 ? `あと${h}時間${m}分で1つ回復` : `あと${m}分で1つ回復`;
    timerHtml = `<div class="lives-timer">${timerText}</div>`;
  }

  el.innerHTML = `<div class="lives-row"><span class="lives-label">ライフ</span>`
    + `<span class="lives-dots" aria-hidden="true">${dots}</span>`
    + `<span class="lives-value">${status.lives}/${status.max_lives}</span></div>${timerHtml}`;
  el.setAttribute('aria-label', `ライフ 残り${status.lives}/${status.max_lives}`);
  el.style.display = 'flex';
}

async function refreshLives() {
  try {
    const res = await fetch('/api/me');
    if (!res.ok) return;
    const data = await res.json();
    renderLivesDisplay(data.lives_status);
  } catch (e) {}
}


// ===== 使い方ガイド（初回登録後に3枚のカードで表示） =====
const ONBOARDING_STEPS = [
  { emoji: '1', title: 'Feynに教えよう',
    text: 'あなたが「先生」役です。Feynが質問してくるので、自分の言葉で説明してみよう。うまく説明できたら、それが本当の理解です。Feynは人ではなく、AI（人工知能）です。' },
  { emoji: '2', title: '納得度100%でクリア',
    text: 'Feynが納得すると納得度バーが上がって、100%でクリア！困ったときは「ヒント」「答えを見る」が使えるよ。数式は「数式を入力」のボタンから入れられます。' },
  { emoji: '3', title: 'ライフで学べる回数が決まる',
    text: '新しい会話を始めるたびにライフを1つ使います。3個まで貯まって、2時間で1つ回復。続きから再開するときは減りません。有料プランなら無制限です。' },
];

const onboardingOverlay = document.getElementById('onboardingOverlay');
const onboardingNextBtn = document.getElementById('onboardingNext');
const onboardingSkipBtn = document.getElementById('onboardingSkip');
let onboardingIndex = 0;
let onboardingMustSave = false; // 初回表示のときだけ、見終わったことをサーバーに記録する

function renderOnboardingStep() {
  const step = ONBOARDING_STEPS[onboardingIndex];
  document.getElementById('onboardingEmoji').textContent = step.emoji;
  document.getElementById('onboardingTitle').textContent = step.title;
  // 有料プランを出していない間は、有料プランの説明を省く
  document.getElementById('onboardingText').textContent  = billingEnabled ? step.text : step.text.replace('有料プランなら無制限です。', '');
  document.getElementById('onboardingDots').innerHTML = ONBOARDING_STEPS
    .map((_, i) => `<span class="onboarding-dot${i === onboardingIndex ? ' active' : ''}"></span>`).join('');
  const isLast = onboardingIndex === ONBOARDING_STEPS.length - 1;
  onboardingNextBtn.textContent = isLast ? 'はじめる' : '次へ';
  onboardingSkipBtn.style.visibility = isLast ? 'hidden' : 'visible';
}

function openOnboarding({ firstTime = false } = {}) {
  onboardingIndex = 0;
  onboardingMustSave = firstTime;
  renderOnboardingStep();
  onboardingOverlay.style.display = 'flex';
  onboardingNextBtn.focus();
}

function closeOnboarding() {
  onboardingOverlay.style.display = 'none';
  if (onboardingMustSave) {
    onboardingMustSave = false;
    fetch('/api/onboarding/complete', { method: 'POST' }).catch(() => {});
  }
}

onboardingNextBtn.addEventListener('click', () => {
  if (onboardingIndex < ONBOARDING_STEPS.length - 1) {
    onboardingIndex++;
    renderOnboardingStep();
  } else {
    closeOnboarding();
  }
});
onboardingSkipBtn.addEventListener('click', closeOnboarding);
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && onboardingOverlay.style.display !== 'none') closeOnboarding();
});
document.getElementById('guideBtn').addEventListener('click', () => openOnboarding());


// ===== スマホのメニュー（使い方・マイページ・設定・ダークモード・ログアウト） =====
(() => {
  const sidebar = document.getElementById('sidebar');
  const menuBtn = document.getElementById('menuBtn');
  if (!sidebar || !menuBtn) return;
  const setOpen = (open) => {
    sidebar.classList.toggle('is-open', open);
    menuBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
  };
  menuBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    setOpen(!sidebar.classList.contains('is-open'));
  });
  document.addEventListener('click', (e) => {
    if (sidebar.classList.contains('is-open') && !document.getElementById('sideMore').contains(e.target)) setOpen(false);
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && sidebar.classList.contains('is-open')) { setOpen(false); menuBtn.focus(); }
  });
})();

// ===== 起動 =====
// ===== 生まれた年と月（以前からいる生徒に一度だけ聞く。サーバーの minors.py と同じ数え方） =====
// 誕生月が終わるまでは、まだその歳になっていないとみなす（安全側）
function ageFromBirth(year, month, today = new Date()) {
  let age = today.getFullYear() - year;
  if (today.getMonth() + 1 <= month) age -= 1;
  return age;
}

function fillBirthSelects(yearEl, monthEl) {
  const now = new Date().getFullYear();
  yearEl.innerHTML = '<option value="">年</option>' +
    Array.from({ length: 95 }, (_, i) => now - 6 - i).map(y => `<option value="${y}">${y}年</option>`).join('');
  monthEl.innerHTML = '<option value="">月</option>' +
    Array.from({ length: 12 }, (_, i) => i + 1).map(m => `<option value="${m}">${m}月</option>`).join('');
}

const birthModal = document.getElementById('birthModal');
let afterBirthSaved = null;

function updateBirthConsent() {
  const y = Number(document.getElementById('birthYear').value);
  const m = Number(document.getElementById('birthMonth').value);
  const minor = y && m && ageFromBirth(y, m) < 18;
  document.getElementById('birthConsentBox').hidden = !minor;
}

function openBirthModal(onSaved) {
  afterBirthSaved = onSaved || null;
  const yearEl = document.getElementById('birthYear');
  if (!yearEl.options.length) fillBirthSelects(yearEl, document.getElementById('birthMonth'));
  document.getElementById('birthError').textContent = '';
  birthModal.style.display = 'flex';
  yearEl.focus();
}

document.getElementById('birthYear').addEventListener('change', updateBirthConsent);
document.getElementById('birthMonth').addEventListener('change', updateBirthConsent);
document.getElementById('birthSave').addEventListener('click', async () => {
  const error = document.getElementById('birthError');
  const body = {
    birth_year:  document.getElementById('birthYear').value,
    birth_month: document.getElementById('birthMonth').value,
    guardian_consent: document.getElementById('birthConsent').checked,
  };
  if (!body.birth_year || !body.birth_month) { error.textContent = '生まれた年と月を選んでください'; return; }
  try {
    const res = await fetch('/api/profile/birth', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok && res.status !== 409) { error.textContent = data.error || '保存できませんでした'; return; }
    birthModal.style.display = 'none';
    if (afterBirthSaved) afterBirthSaved();
  } catch (e) {
    error.textContent = '通信に失敗しました。もう一度お試しください';
  }
});


// ===== 戻るボタンで戻ってきたとき =====
// ブラウザは、離れたときの画面をそのまま出すことがある（スマホの Safari など）。
// ログアウトしたあとや別の人がログインしたあとに、前の人の会話が見えたままにならないようにする
let myId = null;
window.addEventListener('pageshow', async (e) => {
  if (!e.persisted) return;
  const res = await fetch('/api/me').catch(() => null);
  if (!res) return;   // 通信が切れているだけ
  if (!res.ok) window.location.replace('/login');
  else if ((await res.json()).id !== myId) window.location.replace('/');
});


// ===== 初期化 =====
let billingEnabled = false;   // 有料プランの案内を出すか（/api/me の billing_enabled）

async function init() {
  try {
    const [res, listRes] = await Promise.all([fetch('/api/me'), fetch('/api/curriculum').catch(() => null)]);
    if (!res.ok) { window.location.href = '/login'; return; }
    const user = await res.json();
    myId = user.id;
    if (!listRes || !listRes.ok) {
      renderPicker('科目の一覧を読み込めませんでした。', [{ label: 'もう一度読み込む', onClick: () => window.location.reload() }]);
      return;
    }
    curriculum   = await listRes.json();
    schoolStage  = user.school_stage || null;
    studyPurpose = user.study_purpose || null;
    renderSubjectList();
    teacherInput.value = user.name;
    billingEnabled = Boolean(user.billing_enabled);
    document.getElementById('userDisplay').textContent = `ログイン中: ${user.name}`;
    updateStatus(user.total_clears || 0);
    subjectStats = user.subject_clears || {};
    updateGapsBadge(user.due_reviews || 0);
    renderLivesDisplay(user.lives_status);
    setInterval(refreshLives, 60000);

    // 生まれた年と月をまだ聞いていない生徒には、先に一度だけ聞く（そのあとで使い方ガイド）
    if (user.needs_birth_info) {
      openBirthModal(() => { if (user.show_onboarding) openOnboarding({ firstTime: true }); });
    } else if (user.show_onboarding) {
      openOnboarding({ firstTime: true });
    }

    if (!user.has_security_question) {
      document.getElementById('securityBtn').style.display = 'block';
    }

    if (user.role === 'teacher') {
      const dashBtn = document.createElement('button');
      dashBtn.className = 'logout-btn side-btn';
      dashBtn.type = 'button';
      dashBtn.textContent = '先生のダッシュボード';
      dashBtn.addEventListener('click', () => { window.location.href = '/dashboard'; });
      document.querySelector('.user-info').insertBefore(dashBtn, document.getElementById('logoutBtn'));
    }

    updateStatsDisplay();
    fetchStreak();

    // 苦手ノートの「復習する」・学習のきろくの「続きから再開する」から来た場合の処理
    const params        = new URLSearchParams(location.search);
    const reviewParam   = params.get('review');
    const resumeParam   = params.get('resume');
    const dateParam     = params.get('date');
    const sessionIdParam = params.get('session_id');
    const subjectParam  = params.get('subject') || resumeParam;

    if (reviewParam || resumeParam) {
      reviewGapId = reviewParam ? (parseInt(reviewParam, 10) || null) : null;
      if (subjectInfo(subjectParam)) setSubject(subjectParam);
    }

    if (resumeParam && dateParam) {
      resumeSession(resumeParam, dateParam, sessionIdParam);
    } else if (reviewGapId) {
      startSession();
    } else {
      // 先生からの課題があれば、通常の単元選択より先に見せる
      let pendingAssignments = [];
      try {
        const aRes = await fetch('/api/assignments');
        if (aRes.ok) pendingAssignments = (await aRes.json()).assignments || [];
      } catch (e) {}

      if (pendingAssignments.length > 0) {
        showAssignmentPicker(pendingAssignments);
      } else {
        showUnitPicker(currentSubject);
      }
    }
  } catch (e) {
    window.location.href = '/login';
  }
}

init();
