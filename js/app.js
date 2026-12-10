/* 主程式：登入、上方分頁、伺服器狀態燈、右鍵選單動作、「發現病毒要不要刪除」詢問、版本更新。 */
(function (global) {
  'use strict';
  const { $, h } = global.UI;
  const P = global.Platform;
  const UI = global.UI;

  const App = { pages: {}, cur: null, curName: '', status: null };
  const MINI = new URLSearchParams(location.search).get('mini') === '1';
  App.mini = MINI;
  const TABS = [
    ['home', '🏠 首頁', null], ['monitor', '📡 觀測視窗', 'SRV'], ['accounts', '👥 FTP 帳號', 'ACC'], ['files', '📂 分享區', 'FILE'],
    ['imports', '📥 匯入排程', 'IMP'], ['antivirus', '🛡️ 防毒中心', 'SCAN'], ['space', '💽 空間控管', 'SPACE'], ['cluster', '🖧 多台伺服器', 'SRV'], ['admin', '⚙️ 系統', null],
  ];

  App.register = (name, page) => { App.pages[name] = page; };

  App.go = async function (name, arg) {
    if (App.cur && App.cur.leave) { try { App.cur.leave(); } catch (e) { /* 忽略 */ } }
    const page = App.pages[name] || App.pages.home;
    App.cur = page; App.curName = name;
    document.body.dataset.page = name;
    UI.$$('#tabs button').forEach((b) => b.classList.toggle('on', b.dataset.p === name));
    const main = $('#main');
    main.innerHTML = '';
    main.scrollTop = 0;
    try { await page.render(main, arg); } catch (e) { console.error(e); main.append(h('div', { class: 'card err' }, '畫面載入失敗：' + e.message)); }
    if (!MINI && location.hash.slice(1) !== name) history.replaceState(null, '', '#' + name);
  };

  function buildTabs() {
    const nav = $('#tabs');
    nav.innerHTML = '';
    for (const [p, label, func] of TABS) {
      if (func && !P.can(func, 1)) continue;
      if (p === 'cluster' && !P.desktop) continue;
      nav.append(h('button', { 'data-p': p, onclick: () => App.go(p) }, label,
        p === 'antivirus' ? h('span', { class: 'badge-n hide', id: 'threatBadge' }) : null,
        p === 'monitor' ? h('span', { class: 'badge-n hide', id: 'connBadge' }) : null));
    }
    const u = $('#btnUser');
    u.textContent = '👤 ' + (P.user ? P.user.name : '');
    u.onclick = () => UI.menu(u, [
      { text: '修改密碼', run: changePw },
      { text: '登出', run: () => logout(false) },
      { text: '登出並取消「記住我」', run: () => logout(true) },
    ]);
    $('#srvLight').onclick = () => App.go('home');
  }

  async function changePw() {
    const o = h('input', { type: 'password', placeholder: '舊密碼' }), n = h('input', { type: 'password', placeholder: '新密碼（至少 6 個字）' });
    UI.dialog({ title: '修改密碼', body: h('div', { class: 'form' }, o, n), buttons: [{ text: '取消' }, { text: '儲存', cls: 'primary', onclick: async () => {
      try { await P.api('password', { old: o.value, new: n.value }); UI.toast('密碼已更新', 'ok'); } catch (e) { UI.toast(e.message, 'err'); return false; }
    } }] });
  }
  async function logout(forget) {
    await P.api('logout', { forget }).catch(() => 0);
    P.setSession(''); P.user = null;
    sessionStorage.setItem('zf_noauto', '1');
    location.reload();
  }

  async function waitReady() {
    const msg = $('#splashMsg');
    for (let i = 0; i < 400; i++) {
      try {
        const st = await P.get('state');
        P.state = st;
        if (st.error) { msg.textContent = st.error; return null; }
        if (st.ready) return st;
        msg.textContent = i > 6 ? '第一次使用要建立資料庫，大約 20～30 秒，請稍候…' : '資料庫啟動中…';
      } catch (e) { msg.textContent = e.message; }
      await new Promise((r) => setTimeout(r, 600));
    }
    return null;
  }
  function loginDialog(st) {
    return new Promise((resolve) => {
      const setup = !st.has_users;
      const uid = h('input', { placeholder: '帳號', value: setup ? 'admin' : (st.last_user || '') });
      const name = h('input', { placeholder: '姓名' });
      const pw = h('input', { type: 'password', placeholder: setup ? '密碼（至少 6 個字）' : '密碼' });
      const rem = h('input', { type: 'checkbox', checked: true });
      const err = h('div', { class: 'err-msg' });
      const go = async () => {
        try {
          const r = await P.api(setup ? 'setup' : 'login', { uid: uid.value, name: name.value || uid.value, pw: pw.value, remember: rem.checked });
          P.setSession(r.session); P.user = r.user; sessionStorage.removeItem('zf_noauto'); close(); resolve(r.user);
        } catch (e) { err.textContent = e.message; }
      };
      pw.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
      const body = h('div', { class: 'form login' },
        h('div', { class: 'login-logo' }, h('img', { src: 'icons/icon-192.png', alt: '' }), h('div', {}, h('b', {}, '資料助秘FTP伺服器'), h('small', {}, 'v' + global.ZF_VERSION))),
        setup ? h('p', { class: 'hint' }, '第一次使用：請建立「管理程式」的系統管理員帳號（和給別人連線用的 FTP 帳號是分開的）。之後可以在「系統」新增助教、領隊的管理帳號，或建立「虛擬範例」練習。') : null,
        uid, setup ? name : null, pw,
        h('label', { class: 'small' }, rem, ' 這台電腦記住我（從檔案總管右鍵叫出時不用再登入）'), err);
      const close = UI.dialog({ title: setup ? '建立系統管理員' : '登入管理程式', body, modal: true, width: '440px', buttons: [{ text: setup ? '建立並登入' : '登入', cls: 'primary', onclick: () => { go(); return false; } }] });
      setTimeout(() => (setup || uid.value ? pw : uid).focus(), 60);
    });
  }

  global.__zmsBack = function () {
    if (global.Guide && global.Guide.running && global.Guide.running()) { global.Guide.stop(); return true; }
    const dl = document.querySelectorAll('.dlg-back');
    if (dl.length) { const x = dl[dl.length - 1].querySelector('.dlg-x'); if (x) { x.click(); return true; } return false; }
    if (App.curName && App.curName !== 'home') { App.go('home'); return true; }
    return false;
  };

  App.start = async function () {
    const bv = $('#brandVer'); if (bv) { bv.textContent = 'v' + global.ZF_VERSION; bv.title = '按一下看版本與檢查更新'; bv.style.cursor = 'pointer'; bv.onclick = () => App.go('admin'); }
    document.title = MINI ? 'FTP 觀測視窗' : '資料助秘FTP伺服器';
    if (MINI) document.body.classList.add('mini');
    if (!P.desktop && !P.local) return renderNoDesktop();
    const st = await waitReady();
    if (!st) return;
    if (st.user && P.sid) P.user = st.user;
    else {
      let ok = false;
      if (st.remember_user && !sessionStorage.getItem('zf_noauto')) {
        try { const r = await P.api('login_auto'); P.setSession(r.session); P.user = r.user; ok = true; } catch (e) { /* 改用輸入密碼 */ }
      }
      if (!ok) await loginDialog(st);
    }
    P.state = await P.get('state');
    P.onLoggedOut = () => { UI.toast('登入已過期，請重新登入', 'err'); setTimeout(() => location.reload(), 1500); };
    $('#splash').remove();
    buildTabs();
    if (P.local) {
      onlineBanner();
      if ('serviceWorker' in navigator && !P.mobileApp && location.protocol === 'https:') navigator.serviceWorker.register('sw.js').catch(() => 0);
    }
    if (MINI) { await App.go('monitor'); return; }
    const first = (location.hash.slice(1) || 'home').split('/')[0];
    await App.go(App.pages[first] ? first : 'home');
    setInterval(pollShell, 1000);
    setInterval(pollStatus, 2500);
    pollStatus();
    setTimeout(App.checkUpdate, 3000);
    setTimeout(() => global.Guide && global.Guide.autoStart(), 1200);
  };

  function onlineBanner() {
    if (sessionStorage.getItem('zf.hideOnline')) return;
    const b = h('div', { class: 'online-bar' },
      h('span', { class: 'grow' }, '🌐 線上版：在瀏覽器裡練習與體驗（檔案存在這台瀏覽器）。瀏覽器不能真的開 FTP，要讓別人連進來請安裝電腦版。'),
      h('button', { class: 'small primary', onclick: () => P.openUrl('https://github.com/achir1015/zms-ftp/releases/latest') }, '⬇ 下載電腦版（Windows／Mac）'),
      h('button', { class: 'small', onclick: () => { sessionStorage.setItem('zf.hideOnline', '1'); b.remove(); } }, '✕'));
    $('#main').before(b);
  }

  function renderNoDesktop() {
    $('#splash').remove();
    $('#main').append(h('div', { class: 'hero' }, h('div', {},
      h('h1', {}, '資料助秘FTP伺服器'),
      h('p', {}, '目前先完成 Windows 11 電腦版：快速架設區網 FTP 伺服器與網頁分享、上課／遊覽車／營隊一鍵建立帳號、觀測視窗、上傳與匯入前後掃毒、匯入排程（匯入標記）、空間不足緊急控管、FTP MCP。'),
      h('p', {}, '要連到 FTP 伺服器，建議使用「小柯機器人FTP助手」（Windows、Mac、Android、iPhone／iPad）。'),
      h('div', { class: 'acts' },
        h('button', { class: 'primary big', onclick: () => P.openUrl('https://github.com/achir1015/zms-ftp/releases/latest') }, '⬇️ 下載伺服器 Windows 版'),
        h('button', { class: 'big', onclick: () => P.openUrl('https://github.com/achir1015/xiaoke-ftp/releases/latest') }, '🧩 下載小柯機器人FTP助手')))));
  }

  // ---------------------------------------------------------------- 狀態燈、徽章、病毒詢問
  const asked = new Set();
  async function pollStatus() {
    if (!P.user) return;
    try {
      const d = await P.get('dashboard');
      App.status = d;
      const l = $('#srvLight');
      const on = d.ftp || d.web;
      l.className = 'srv-light' + (d.emergency ? ' emg' : on ? ' on' : '');
      l.textContent = (d.others || d.paired ? '📍 目前伺服器：' + d.server_name + '・' : '') + (d.emergency ? '緊急控管中' + (d.moved ? '（已轉到「' + d.moved.name + '」）' : '') : on ? '伺服器運作中・' + d.conns + ' 人連線' : '伺服器已停止');
      l.title = '目前伺服器：' + (d.server_name || '') + '（按一下回首頁）';
      const tb = $('#threatBadge');
      if (tb) { tb.textContent = d.pending_threats; tb.classList.toggle('hide', !d.pending_threats); }
      const cb = $('#connBadge');
      if (cb) { cb.textContent = d.conns; cb.classList.toggle('hide', !d.conns); }
      if (d.pending_threats && P.can('SCAN', 2)) askThreats();
      if (App.cur && App.cur.onStatus) App.cur.onStatus(d);
    } catch (e) { /* 程式關閉中 */ }
  }

  /** 匯入後／上傳後發現病毒：跳出詢問要不要刪除（同一筆只問一次） */
  async function askThreats() {
    if (document.querySelector('.threat-dlg')) return;
    const rows = (await P.get('scan_logs', { decision: 'pending' })).filter((r) => !asked.has(r.id));
    if (!rows.length) return;
    rows.forEach((r) => asked.add(r.id));
    App.threatDialog(rows);
  }
  App.threatDialog = function (rows) {
    const phase = { upload: '上傳後掃毒', post_import: '匯入後掃毒', pre_import: '匯入前掃毒', manual: '手動掃描' };
    const body = h('div', { class: 'threat-dlg' },
      h('p', {}, '以下檔案發現病毒或駭客木馬，已經先移到隔離區（不會被開啟，也不在分享區）。要怎麼處理？'),
      rows.map((r) => h('div', { class: 'card', style: { padding: '10px 12px', margin: '8px 0' } },
        h('div', {}, h('b', {}, r.target), h('span', { class: 'muted small' }, '　' + (phase[r.phase] || r.phase) + '・' + r.uid + '・' + r.at)),
        h('div', { class: 'small', style: { color: '#b91c1c' } }, (r.threat_list.length ? r.threat_list : r.warning_list).map((t) => '⚠ ' + t.name + (t.engine ? '（' + t.engine + '）' : '')).join('　')),
        h('div', { class: 'row-flex' },
          h('button', { class: 'primary', onclick: (e) => decide(r.id, 'delete', e.target) }, '🗑 刪除'),
          h('button', { onclick: (e) => decide(r.id, 'quarantine', e.target) }, '🔒 留在隔離區'),
          h('button', { onclick: async (e) => { if (await UI.confirm('確定這個檔案是安全的（誤判），要放回分享區嗎？', '放回分享區')) decide(r.id, 'keep', e.target); } }, '↩ 誤判，放回')))));
    async function decide(id, action, btn) {
      try {
        const r = await P.api('scan_decide', { id, action });
        btn.closest('.card').replaceWith(h('div', { class: 'card note small' }, '✔ ' + r[0].message));
      } catch (e) { UI.toast(e.message, 'err'); }
    }
    UI.dialog({ title: '🛡️ 發現病毒，要刪除嗎？', body, width: '640px', buttons: [{ text: '稍後再決定（到防毒中心處理）' }] });
  };

  // ---------------------------------------------------------------- 右鍵選單
  let polling = false;
  async function pollShell() {
    if (polling || !P.user) return;
    polling = true;
    try {
      const list = await P.get('shell_poll');
      for (const x of list || []) await App.handleShell(x.action, x.paths);
    } catch (e) { /* 程式關閉中 */ } finally { polling = false; }
  }
  App.handleShell = async function (action, paths) {
    try {
      if (action === 'import' || action === 'import_schedule') return App.go('imports', { sources: paths, schedule: action === 'import_schedule' });
      if (action === 'scan') return App.go('antivirus', { scan: paths });
      if (action === 'share_root') {
        const p = paths[0];
        if (!(await UI.confirm('把「' + p + '」設為 FTP 分享區，並啟動伺服器？\n（原本的分享區檔案不會刪除，只是不再分享）', '設為分享區並啟動'))) return;
        await P.api('company', { options: { share_root: p } });
        await P.api('srv_start', {});
        UI.toast('分享區已改成 ' + p + '，伺服器已啟動', 'ok');
        return App.go('home');
      }
    } catch (e) { UI.toast(e.message, 'err'); }
  };
  App.onDrop = async function (paths) {
    if (App.cur && App.cur.onDrop && App.cur.onDrop(paths) !== false) return;
    App.go('imports', { sources: paths });
  };

  // ---------------------------------------------------------------- 更新
  App.checkUpdate = async function (manual) {
    try {
      const r = await P.get('update_check');
      if (!r.latest && r.info) showUpdate({ version: r.info.version, notes: r.info.notes, install: P.can('SYS', 2) && !!r.info.name, page: r.info.page });
      else if (manual) UI.toast(r.note || '已經是最新版（' + r.current + '）', 'ok');
    } catch (e) { if (manual) UI.toast('無法檢查更新：' + e.message, 'err'); }
  };
  function showUpdate(info) {
    const btns = [{ text: '稍後' }];
    if (info.install) btns.push({ text: '下載並安裝', cls: 'primary', onclick: async () => {
      UI.toast('下載中，完成後會自動關閉並安裝新版…', 'ok');
      try { await P.api('update_install'); } catch (e) { UI.toast(e.message, 'err'); }
    } });
    else if (info.page) btns.push({ text: '前往下載', cls: 'primary', onclick: () => P.openUrl(info.page) });
    UI.dialog({ title: '🎉 有新版本 ' + info.version, body: h('div', {}, h('p', {}, '目前版本 ' + global.ZF_VERSION + '，可以更新到 ' + info.version + '。'), h('pre', { class: 'notes' }, (info.notes || '').slice(0, 1500))), buttons: btns });
  }

  /** 小柯機器人FTP助手介紹區塊（首頁、帳號頁共用） */
  App.helperBox = function (extra) {
    const st = P.state || {};
    return h('div', { class: 'helper' }, h('img', { src: 'icons/helper.png', alt: '' }),
      h('div', { class: 'grow' }, h('b', {}, '搭配「小柯機器人FTP助手」連線'),
        h('div', { class: 'small muted' }, 'Windows、Mac、Android 到 GitHub 下載；iPhone／iPad 在 App Store。可以匯入本伺服器產生的站台檔，一按就連線。'),
        h('div', { class: 'small' }, h('a', { href: '#', onclick: (e) => { e.preventDefault(); P.openUrl(st.helper_url); } }, st.helper_url))),
      h('div', { class: 'row-flex' },
        h('button', { onclick: async () => { const r = await P.api('helper_launch').catch((e) => UI.toast(e.message, 'err')); if (r && !r.launched) UI.toast('這台電腦還沒安裝，已打開下載頁', 'ok'); } }, '🧩 打開／下載'),
        h('button', { onclick: () => P.openUrl(st.helper_ios) }, ' App Store'), extra || null));
  };

  global.App = App;
})(window);
