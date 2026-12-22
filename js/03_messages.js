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


