// ===== ヒント =====
hintBtn.addEventListener('click', async () => {
  if (!sessionKey || hintBtn.disabled) return;
  hintBtn.disabled   = true;
  revealBtn.disabled = true;

  const conv       = conversationId;
  const thinkingEl = addThinking();
  try {
    const res  = await fetch('/api/hint', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_key: sessionKey }),
    });
    const data = await res.json();
    thinkingEl.remove();
    if (conv !== conversationId) return;   // 待つ間に別の会話へ移った
    if (data.error) {
      addNotice(data.error, { error: true });
    } else {
      addHelpMessage('hint', 'ヒント', data.hint);
    }
  } catch (e) {
    thinkingEl.remove();
    if (conv !== conversationId) return;
    addNotice('接続エラーが発生しました。通信の状態を確かめて、もう一度送ってください。', { error: true });
  } finally {
    if (conv === conversationId) {   // 待つ間に会話が終わっていたら、押せないままにする
      hintBtn.disabled   = conversationOver;
      revealBtn.disabled = conversationOver;
    }
  }
});


// ===== 答えを見る =====
revealBtn.addEventListener('click', async () => {
  if (!sessionKey || revealBtn.disabled) return;
  if (!window.confirm('答えを見ると、自分で考える機会が減っちゃうよ。それでも見る？')) return;

  hintBtn.disabled   = true;
  revealBtn.disabled = true;

  const conv       = conversationId;
  const thinkingEl = addThinking();
  try {
    const res  = await fetch('/api/reveal', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_key: sessionKey }),
    });
    const data = await res.json();
    thinkingEl.remove();
    if (conv !== conversationId) return;   // 待つ間に別の会話へ移った
    if (data.error) {
      addNotice(data.error, { error: true });
      return;
    }
    addHelpMessage('answer', '答え', data.answer);
    renderPicker('答えを確認したね！このあとどうする？', [
      { label: '今から説明してみる', onClick: () => { textarea.focus(); } },
      { label: '今日はここまでにする', onClick: () => { window.location.href = '/mypage?tab=history'; } },
    ], { clear: false });
  } catch (e) {
    thinkingEl.remove();
    if (conv !== conversationId) return;
    addNotice('接続エラーが発生しました。通信の状態を確かめて、もう一度送ってください。', { error: true });
  } finally {
    if (conv === conversationId) {   // 待つ間に会話が終わっていたら、押せないままにする
      hintBtn.disabled   = conversationOver;
      revealBtn.disabled = conversationOver;
    }
  }
});


