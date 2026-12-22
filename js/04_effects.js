// ===== XPバー =====
function resetXP() {
  document.querySelector('.xp-fill').style.width = '0%';
  document.querySelector('.xp-percent').textContent = '0%';
  document.querySelectorAll('.star').forEach(s => s.classList.remove('active'));
  const area = document.getElementById('xpArea');
  if (area) area.classList.remove('is-full');
}

function setXP(percent) {
  document.querySelector('.xp-fill').style.width = `${percent}%`;
  document.querySelector('.xp-percent').textContent = `${percent}%`;
  const stars = document.querySelectorAll('.star');
  const count = Math.floor(percent / 25);
  stars.forEach((s, i) => s.classList.toggle('active', i < count));
  const area = document.getElementById('xpArea');
  if (area) area.classList.toggle('is-full', percent >= 100);
}


// ===== 紙吹雪 =====
function launchConfetti() {
  // 動きを減らす設定の人には出さない（納得度バーの「納得！」と結果の画面はそのまま出る）
  if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

  const canvas = document.getElementById('confettiCanvas');
  const ctx    = canvas.getContext('2d');
  canvas.width  = window.innerWidth;
  canvas.height = window.innerHeight;
  canvas.style.display = 'block';

  // 色は docs/DESIGN.md の色だけ（赤ペン・Feynの緑・蛍光ペンの黄・墨）
  const colors = ['#D4352A', '#58CC02', '#F2B705', '#1B2A33'];
  const pieces = Array.from({ length: 60 }, () => ({
    x:        Math.random() * canvas.width,
    y:        Math.random() * -200 - 20,
    w:        Math.random() * 12 + 6,
    h:        Math.random() * 7 + 4,
    color:    colors[Math.floor(Math.random() * colors.length)],
    rot:      Math.random() * 360,
    rotSpeed: Math.random() * 6 - 3,
    speed:    Math.random() * 4 + 2,
    wobble:   Math.random() * Math.PI * 2,
  }));

  const startTime = Date.now();
  let frame;

  function animate() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    let allDone = true;
    pieces.forEach(p => {
      p.y       += p.speed;
      p.rot     += p.rotSpeed;
      p.wobble  += 0.05;
      p.x       += Math.sin(p.wobble) * 1.5;
      if (p.y < canvas.height + 20) allDone = false;
      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(p.rot * Math.PI / 180);
      ctx.fillStyle = p.color;
      ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h);
      ctx.restore();
    });
    if (allDone || Date.now() - startTime > 1800) {
      canvas.style.display = 'none';
      return;
    }
    frame = requestAnimationFrame(animate);
  }
  animate();
}


// ===== サウンドエフェクト =====
let audioCtx = null;

function getAudioCtx() {
  if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  return audioCtx;
}

function playXPSound() {
  try {
    const ctx  = getAudioCtx();
    const osc  = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.frequency.setValueAtTime(440, ctx.currentTime);
    osc.frequency.exponentialRampToValueAtTime(660, ctx.currentTime + 0.12);
    gain.gain.setValueAtTime(0.12, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.25);
    osc.start(ctx.currentTime);
    osc.stop(ctx.currentTime + 0.25);
  } catch (e) {}
}

function playCompleteSound() {
  try {
    const ctx   = getAudioCtx();
    const notes = [523, 659, 784, 1047];
    notes.forEach((freq, i) => {
      const osc  = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.frequency.value = freq;
      const t = ctx.currentTime + i * 0.14;
      gain.gain.setValueAtTime(0.18, t);
      gain.gain.exponentialRampToValueAtTime(0.001, t + 0.4);
      osc.start(t);
      osc.stop(t + 0.4);
    });
  } catch (e) {}
}


