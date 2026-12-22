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


