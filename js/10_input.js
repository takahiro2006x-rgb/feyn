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

