// ===== PCでページ全体がずれたら元に戻す =====
// 画面は「各パネルの中だけがスクロールする」作りなので、ページ全体がスクロールすることはない想定。
// それでも拡張機能やブラウザの都合でずれると、上が切れて下に余白が出るため、すぐ一番上に戻す。
// スマホはソフトキーボードの開閉でブラウザがページを動かすので、ここでは扱わない
// （index.html の setAppHeight が、見えている範囲に合わせて戻す）
if (!isTouchDevice) {
  const resetPageScroll = () => {
    if (window.scrollX !== 0 || window.scrollY !== 0) window.scrollTo(0, 0);
    if (document.body.scrollTop !== 0) document.body.scrollTop = 0;
  };
  window.addEventListener('scroll', resetPageScroll, { passive: true });
  document.body.addEventListener('scroll', resetPageScroll, { passive: true });
}


