// ===== 要素の取得 =====
const messagesEl   = document.getElementById('messages');
const textarea     = document.querySelector('.input-area textarea');
const sendBtn      = document.querySelector('.send-btn');
const teacherInput = document.getElementById('teacherName');
const subjectBadge = document.getElementById('subjectBadge');
const charRole     = document.getElementById('charRole');
const resetBtn     = document.querySelector('.reset-btn');
const hintBtn      = document.getElementById('hintBtn');
const revealBtn    = document.getElementById('revealBtn');

let sessionKey     = null;
let isBusy         = false;
let startAbortCtrl = null;
let startInFlight  = false;  // /api/start が完了するまで次の開始を防ぐ（無料枠の無駄遣い対策）
let currentSubject = null;   // 科目の識別名（学校を選ぶまでは null）
let reviewGapId    = null;  // 苦手ノートからの復習セッション中はギャップIDが入る
let assignmentId   = null;  // 先生からの課題セッション中は課題IDが入る

// ===== 会話の番号 =====
// AIの返事を待つ間に、科目を切り替えたり新しい会話を始めたりできる。待ち始めたときの番号と今の番号が
// 違えば「前の会話の返事」なので、今の画面には出さない。
// （sessionKey は「ユーザー＋科目」で決まり、同じ科目でやり直すと同じ値になるので、見分けるのには使えない）
let conversationId = 0;
let conversationOver = false;   // Feynが納得して終わった。ヒントと答えは、もう使えない

// 画面を新しい会話（または単元選び）に切り替える。前の会話の返事を待っていても、すぐ操作できるようにする
function beginConversation() {
  conversationId += 1;
  conversationOver = false;
  sessionKey    = null;
  startInFlight = false;
  isBusy        = false;
  sendBtn.disabled = false;
  resetXP();
  setExpression('normal');
  return conversationId;
}

function endConversation() {
  conversationOver   = true;
  hintBtn.disabled   = true;
  revealBtn.disabled = true;
}

// Feynのアイコン（LPのロゴと同じ、緑の丸に角帽）
const FEYN_AVATAR = '<div class="avatar" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M2 9.5 12 5l10 4.5L12 14z" fill="#FFFFFF"/>'
  + '<path d="M6.5 11.6V16c0 1.2 2.5 2.5 5.5 2.5s5.5-1.3 5.5-2.5v-4.4L12 14z" fill="#FFFFFF"/></svg></div>';

// ===== 学校（中学・高校・大学）ごとの科目と単元 =====
// 一覧はサーバーの curriculum.py の1か所にある（/api/curriculum）。ここには科目の名前を書かない。
// 科目の識別名（id）は学校をまたいで重ならない（中学の数学は「中学数学」、画面の名前 label は「数学」）
let curriculum   = null;   // { stages: [{ id, label, available, purposes, subjects }] }
let schoolStage  = null;   // 選んでいる学校。まだ選んでいなければ null
let studyPurpose = null;   // 受験（exam）・定期テスト（periodic）。大学は null

function stageInfo(id) {
  return (curriculum ? curriculum.stages : []).find(s => s.id === id) || null;
}

function subjectInfo(id) {
  for (const stage of (curriculum ? curriculum.stages : [])) {
    const found = stage.subjects.find(s => s.id === id);
    if (found) return { ...found, stage: stage.id };
  }
  return null;
}

// 画面に出す科目の名前。選んでいる学校と違う科目（中学の復習など）は、見分けられるように識別名で出す
function subjectLabel(id) {
  const info = subjectInfo(id);
  return info && (info.stage === schoolStage || !schoolStage) ? info.label : (id || '');
}


// ===== 科目カラー適用 =====
function applySubjectColor(subject) {
  const c = subjectInfo(subject) || { color: '#58CC02', dark: '#46A302' };
  document.documentElement.style.setProperty('--subject-color',      c.color);
  document.documentElement.style.setProperty('--subject-color-dark', c.dark);

  const tie    = document.getElementById('feynTie');
  const tieTip = document.getElementById('feynTieTip');
  if (tie) {
    tie.setAttribute('fill',    c.color);
    tieTip.setAttribute('fill', c.dark);
  }
}


// ===== キャラパネル更新 =====
function updateCharPanel(subject) {
  const label = subjectLabel(subject);
  subjectBadge.textContent = label;     // 科目の色は、名前の横の小さな点で見せる（style.css）
  charRole.textContent     = `${label === '大学' ? '大学の内容' : label}を教わる生徒役`;
  applySubjectColor(subject);
  updateStatsDisplay();
}


// ===== 設定値を読む =====
function getSettings() {
  const settings = {
    subject:       currentSubject,
    // 復習・課題は、学校を選ぶ前でも始められる（学校は科目から決まる）
    school_stage:  schoolStage || (subjectInfo(currentSubject) || {}).stage,
    study_purpose: studyPurpose,
    teacher_name:  teacherInput.value.trim() || '先生',
  };
  if (reviewGapId)  settings.gap_id        = reviewGapId;
  if (assignmentId) settings.assignment_id = assignmentId;
  return settings;
}

function escText(str) {
  return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

