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


