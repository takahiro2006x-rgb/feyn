// ===== メッセージ送信 =====
// 送れなかった文は、打ち直さなくて済むように入力欄へ戻す（待つ間に次の文を打っていたら、その前に足す）
function putBackUnsent(text, bubbleEl) {
  bubbleEl.remove();
  textarea.value = textarea.value.trim() ? `${text}\n${textarea.value}` : text;
  fitTextarea();
}

// 送れなかった発言の番号。同じ会話で同じ文を送り直すときは同じ番号を付け、サーバーに「さっきの続き」と伝える
// （サーバーには届いていて返事だけ届かなかったとき、二重に記録されず、その返事が返ってくる）
let unsent = null;   // { conv, text, id }
function messageIdFor(conv, text) {
  if (!unsent || unsent.conv !== conv || unsent.text !== text) {
    unsent = { conv, text, id: `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}` };
  }
  return unsent.id;
}

let notStartedNotice = null;   // 続けて押しても、同じ案内を並べない

async function sendMessage() {
  // 聞き取り中なら止める（止めた後に届く認識結果で、送った文章が入力欄に戻らないようにする）
  if (micActive) stopVoiceInput();
  const text = textarea.value.trim();
  if (!text || isBusy || startInFlight) return;
  if (!sessionKey) {
    // 何も言わないと、送信ボタンが壊れているように見える
    if (!notStartedNotice || !notStartedNotice.isConnected) {
      notStartedNotice = addNotice('まだ会話が始まっていません。先に、教える内容を上から選んでね。書いた文は、入力欄に残っています。');
    }
    return;
  }

  // 返事を待つ間に科目や会話が変わってもよいように、送ったときの値を覚えておく
  const conv = conversationId;
  const sent = {
    subject: currentSubject,
    gap_id: reviewGapId, assignment_id: assignmentId,
    session_key: sessionKey,
  };

  isBusy = true;
  sendBtn.disabled = true;
  setExpression('thinking');

  const userEl = addMessage('user', text);
  textarea.value = '';
  fitTextarea();

  const thinkingEl = addThinking();

  try {
    const response = await fetch('/api/chat', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ message: text, session_key: sent.session_key, message_id: messageIdFor(conv, text) }),
    });
    const data = await response.json();
    thinkingEl.remove();

    // 待つ間に別の会話へ移っていたら、返事は今の画面に出さない（会話は「学習のきろく」に残っている）。
    // Feynが納得して終わっていたときの完了の処理だけは、抜けないように行う
    if (conv !== conversationId) {
      if (data.is_done) completeSession(sent, conv);
      return;
    }

    setExpression('normal');
    if (response.status === 429) {
      putBackUnsent(text, userEl);
      addMessage('feyn', '本日のAPI利用上限に達しました。明日また試してみてね！');
    } else if (response.status === 503) {
      putBackUnsent(text, userEl);
      addMessage('feyn', 'ごめん、今AIサーバーが混み合ってる。少し待ってからもう一回送ってみて！');
    } else if (data.error && data.error.includes('もう終わっています')) {
      // Feynが納得した返事が、通信切れで届いていなかったとき。完了の処理が抜けないように、ここで行う
      setXP(100);
      endConversation();
      addNotice('Feynはもう納得していて、この会話は終わっています。新しい会話を始めてね。');
      completeSession(sent, conv);
    } else if (data.error) {
      putBackUnsent(text, userEl);
      if (data.error.includes('セッションが見つかりません')) {
        addNotice('しばらく時間がたっていたので、会話を読み込み直しています…');
        startSession();
      } else {
        addNotice(data.error, { error: true });
      }
    } else {
      unsent = null;   // 届いたので、次に同じ文（「わからない」など）を送っても別の発言になる
      setXP(data.progress ?? 0);
      playXPSound();
      if (data.is_done) {
        setExpression('happy');
        endConversation();
      }
      addMessage('feyn', data.reply);
      if (data.is_done) {
        setTimeout(() => {
          launchConfetti();
          playCompleteSound();
        }, 400);
        completeSession(sent, conv);
      }
    }
  } catch (e) {
    // 通信が切れた・サーバーが返事を返せなかった。すぐ送り直せる状態に戻す
    thinkingEl.remove();
    if (conv !== conversationId) return;
    setExpression('normal');
    putBackUnsent(text, userEl);
    addNotice('送れませんでした。書いた文は入力欄に戻しました。通信の状態を確かめて、もう一度送ってください。', { error: true });
  } finally {
    // 別の会話へ移ったあとは、今の会話の「送信中」を勝手に解かない
    if (conv === conversationId) {
      isBusy = false;
      sendBtn.disabled = false;
    }
  }
}

// ===== 会話の完了（分析の結果・苦手ノート・課題の記録） =====
function completeSession(sent, conv) {
  // 結果画面は紙吹雪を少し見せてから出す
  const doneAt = Date.now();
  fetch('/api/complete', {
    method:  'POST',
    headers: { 'Content-Type': 'application/json' },
    body:    JSON.stringify(sent),
  }).then(async (res) => {
    const wasReview     = !!sent.gap_id;
    const wasAssignment = !!sent.assignment_id;
    // 分析を待つ間に別の会話へ移っていたら、今の会話の復習・課題の印や画面には触らない
    const stillHere = () => conv === conversationId;
    if (stillHere()) {
      reviewGapId  = null;
      assignmentId = null;
      history.replaceState(null, '', '/');
    }

    // ギャップ分析の結果を「今日の気づき」として表示
    const c = await res.json().catch(() => ({}));
    if (wasReview && stillHere()) {
      addMessage('feyn', 'この苦手は<strong>解決済み</strong>にしたよ！ <a href="/mypage?tab=gaps">苦手ノートを見る</a>', { raw: true });
    }
    if (wasAssignment && stillHere()) {
      addMessage('feyn', '先生からの<strong>課題</strong>を終えたよ！お疲れさま！', { raw: true });
    }
    if (stillHere() && c.analysis && c.analysis.gaps && c.analysis.gaps.length > 0) {
      const items = c.analysis.gaps.map(g => `・${escText(g.description)}`).join('<br>');
      addMessage('feyn',
        `<strong>今日の気づき</strong>（テーマ: ${escText(c.analysis.topic)}）<br>${items}<br>` +
        `<a href="/mypage?tab=gaps">苦手ノートに記録したよ。あとで復習しよう！</a>`,
        { raw: true });
    }

    // 結果画面（理解度・理解の穴をカードで表示）
    if (res.ok) {
      const result = {
        subject: sent.subject, analysis: c.analysis || null, labels: c.labels || {},
        wasReview, wasAssignment,
      };
      setTimeout(() => showResult(result), Math.max(0, 1500 - (Date.now() - doneAt)));
      if (stillHere()) addResultReopenButton(result);
    }

    fetchStreak();
    const r = await fetch('/api/me');
    if (r.ok) {
      const u = await r.json();
      updateStatus(u.total_clears || 0);
      subjectStats = u.subject_clears || {};
      updateStatsDisplay();
      updateGapsBadge(u.due_reviews || 0);
    }
  }).catch(() => {});
}


