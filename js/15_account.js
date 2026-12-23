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


