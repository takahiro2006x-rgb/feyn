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


