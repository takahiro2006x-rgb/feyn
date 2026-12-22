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


