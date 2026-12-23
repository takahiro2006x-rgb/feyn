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
