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
resetBtn.addEventListener('click', () => {
  reviewGapId  = null;
  assignmentId = null;
  history.replaceState(null, '', '/');
  showUnitPicker(currentSubject);
});


