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


