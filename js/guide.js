/* 語音動態教學：小柯（資料助秘）一邊用真人語音說明、一邊切換畫面並用聚光框指出按鈕。
 * 語音只用 assets/voice/<課程>-<第幾句>.mp3（IndexTTS 照真人錄音樣本預先產生，台灣口音）；使用者要求不要機器人聲，所以不用電腦內建語音。 */
(function (global) {
  'use strict';
  const { $, h } = UI;
  const G = {};
  let cur = null;
  let chain = 0;

  G.menu = function () {
    let close;
    const box = h('div', {}, h('p', { class: 'hint' }, '選一個主題，小柯會一邊用語音說明一邊示範，講完自動接下一課。教學中可以按「下一句」、「上一句」或「結束」。'),
      lessonList().map((L, i) => h('div', { class: 'lesson', onclick: () => { close(); G.playFrom(i); } },
        h('div', { class: 'n' }, String(i + 1)), h('div', {}, h('b', {}, L.title), h('small', {}, L.desc)))),
      h('div', { class: 'lesson', onclick: () => { close(); G.playFrom(0); } }, h('div', { class: 'n' }, '▶'), h('div', {}, h('b', {}, '全部從頭播放'), h('small', {}, '約 6 分鐘'))));
    close = UI.dialog({ title: '🔊 語音動態教學', width: '500px', body: box, buttons: [] });
  };

  G.autoStart = async function () {
    const key = 'zf.guideSeen' + (Platform.user ? '.' + Platform.user.uid : '');
    if (localStorage.getItem(key)) return;
    localStorage.setItem(key, '1');
    const ok = await UI.confirm('第一次使用嗎？要不要聽小柯用真人語音一步一步示範怎麼開伺服器、建立帳號、匯入檔案和看觀測視窗？（之後可以按右上角「🔊 語音教學」再聽）', '好，開始教學', '👋 歡迎');
    if (ok) G.playFrom(0);
  };

  /** only: 'desktop'／'web' 的課只在電腦版／線上與手機版出現 */
  function lessonList() { return (global.ZF_LESSONS || []).filter((L) => !L.only || (L.only === 'web') === !global.Platform.desktop); }

  G.playFrom = async function (i) {
    const my = ++chain;
    const ls = lessonList();
    for (let k = Math.max(0, i); k < ls.length; k++) {
      const r = await G.play(ls[k].id, true);
      if (r === 'stop' || my !== chain) break;
      if (k + 1 < ls.length) {
        UI.toast('下一課：' + ls[k + 1].title, 'ok');
        await new Promise((res) => setTimeout(res, 1200));
        if (my !== chain) break;
      }
    }
  };

  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  async function doAction(a) {
    if (!a) return;
    const [k, v, w] = a.split(':');
    if (k === 'go') {
      if (global.App.curName !== v || w) await global.App.go(v, w);
      await wait(600);
    } else if (k === 'sub') { if (global.App.cur && global.App.cur.show) await global.App.cur.show(v); await wait(400);
    } else if (k === 'click') { const el = document.querySelector(a.slice(6)); if (el) { el.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true })); el.dispatchEvent(new PointerEvent('pointerup', { bubbles: true })); el.click && el.tagName !== 'BUTTON' && el.click(); } await wait(300); }
  }

  G.play = async function (id, inChain) {
    if (!inChain) chain++;
    G.stop();
    const L = lessonList().find((x) => x.id === id);
    if (!L) return;
    const me = (cur = { stop: false, idx: 0, audio: null, wake: null });
    const hole = h('div', { class: 'guide-hole' });
    const bubble = h('div', { class: 'guide-bubble' });
    document.body.append(hole, bubble);
    let res = 'done';
    while (me.idx < L.steps.length && !me.stop) {
      const st = L.steps[me.idx];
      try { await doAction(st.do); } catch (e) { /* 示範動作失敗不影響教學 */ }
      const el = st.sel ? document.querySelector(st.sel) : null;
      const nav = { next: false, prev: false };
      bubble.innerHTML = '';
      bubble.append(h('div', { class: 'who' }, h('img', { src: 'icons/icon-192.png', alt: '' }), '小柯（' + L.title + '　' + (me.idx + 1) + '／' + L.steps.length + '）'),
        h('div', { class: 'say' }, st.say),
        h('div', { class: 'acts' },
          h('button', { onclick: () => { me.stop = true; res = 'stop'; wake(); } }, '結束'),
          me.idx > 0 ? h('button', { onclick: () => { nav.prev = true; wake(); } }, '上一句') : null,
          h('button', { class: 'primary', onclick: () => { nav.next = true; wake(); } }, '下一句 ▶')));
      place(hole, bubble, el);
      const keep = setInterval(() => place(hole, bubble, el), 400);      // 畫面變動（舞台縮放、清單滑出）時跟著移動
      await speak(me, L.id + '-' + (me.idx + 1), st.say);
      if (!me.stop && !nav.prev && !nav.next) await new Promise((r) => { me.wake = r; setTimeout(r, 900); });
      clearInterval(keep);
      if (me.stop) break;
      if (nav.prev) { me.idx--; continue; }
      me.idx++;
    }
    function wake() { stopVoice(me); if (me.wake) me.wake(); }
    hole.remove(); bubble.remove();
    if (cur === me) cur = null;
    return me.stop ? 'stop' : res;
  };

  G.running = () => !!cur;
  G.stop = function () { if (cur) { cur.stop = true; stopVoice(cur); if (cur.wake) cur.wake(); } };

  function place(hole, bubble, el) {
    const r0 = el && el.getClientRects().length ? el.getBoundingClientRect() : null;
    const r = r0 || { left: innerWidth / 2 - 100, top: innerHeight / 2 - 50, width: 200, height: 100 };
    const pad = 6;
    Object.assign(hole.style, { left: r.left - pad + 'px', top: r.top - pad + 'px', width: r.width + pad * 2 + 'px', height: r.height + pad * 2 + 'px' });
    const bw = 380, bh = bubble.offsetHeight || 160;
    let x = r.left + r.width + 16, y = r.top;
    if (x + bw > innerWidth - 10) x = r.left - bw - 16;
    if (x < 10) { x = Math.min(innerWidth - bw - 10, Math.max(10, r.left)); y = r.top + r.height + 14; if (y + bh > innerHeight - 10) y = r.top - bh - 14; }
    y = Math.max(10, Math.min(innerHeight - bh - 10, y));
    Object.assign(bubble.style, { left: x + 'px', top: y + 'px' });
  }

  function stopVoice(me) {
    if (me.audio) { me.audio.pause(); if (me.audio.onended) me.audio.onended(); me.audio = null; }
    if (me.done) me.done();
  }
  function speak(me, key, text) {
    return new Promise((resolve) => {
      let finished = false;
      const done = (me.done = () => { if (!finished) { finished = true; me.done = null; resolve(); } });
      const a = new Audio('assets/voice/' + key + '.mp3');
      me.audio = a;
      a.onended = done;
      a.onerror = () => { me.audio = null; readOnly(text, done); };
      a.play().catch(() => { me.audio = null; readOnly(text, done); });
    });
  }
  /** 使用者要求：只用真人語音（預先錄好的檔案），不用電腦內建的機器人語音。
   *  萬一語音檔不見了，就只顯示文字，停留夠讀完的時間。 */
  function readOnly(text, done) {
    setTimeout(done, Math.max(3500, text.length * 260));
  }

  global.Guide = G;
  // 上方「語音教學」按鈕
  setTimeout(() => { const b = $('#btnGuide'); if (b) b.onclick = () => G.menu(); }, 0);
})(window);
