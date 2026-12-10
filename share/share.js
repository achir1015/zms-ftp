/* 網頁分享：手機、平板、別台電腦不用安裝 App，用瀏覽器登入後上傳、下載、建資料夾。
 * 上傳的檔案會先掃毒，沒問題才放進分享區。 */
(function () {
  'use strict';
  const $ = (s) => document.querySelector(s);
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
      else if (k === 'class') el.className = v;
      else if (k === 'style') Object.assign(el.style, v);
      else el.setAttribute(k, v === true ? '' : v);
    }
    for (const c of kids.flat(9)) if (c != null && c !== false) el.append(c.nodeType ? c : String(c));
    return el;
  }
  // 原生 replaceChildren 會把 null 印成文字，這裡略過空值、展開陣列
  const nativeReplace = Element.prototype.replaceChildren;
  Element.prototype.replaceChildren = function (...xs) { return nativeReplace.apply(this, xs.flat(9).filter((x) => x != null && x !== false)); };
  const size = (n) => { const u = ['B', 'KB', 'MB', 'GB', 'TB']; let i = 0; n = +n || 0; while (n >= 1024 && i < 4) { n /= 1024; i++; } return (i ? n.toFixed(n < 10 ? 1 : 0) : n) + ' ' + u[i]; };
  const IMG = /\.(jpe?g|png|gif|webp|bmp)$/i, VID = /\.(mp4|webm|mov|m4v)$/i;
  const icon = (n, d) => (d ? '📁' : IMG.test(n) ? '🖼️' : VID.test(n) ? '🎬' : /\.(mp3|wav|m4a|aac)$/i.test(n) ? '🎵' : /\.pdf$/i.test(n) ? '📕' : /\.(docx?|odt)$/i.test(n) ? '📘' : /\.(xlsx?|csv)$/i.test(n) ? '📗' : /\.(pptx?)$/i.test(n) ? '📙' : /\.(zip|7z|rar)$/i.test(n) ? '🗜️' : '📄');

  let TOK = sessionStorage.getItem('zfs_tok') || '';
  let INFO = {};
  let CWD = '/';

  async function api(name, body, method) {
    const r = await fetch('/s/' + name, { method: method || (body ? 'POST' : 'GET'), headers: { 'Content-Type': 'application/json', 'X-Token': TOK }, body: body ? JSON.stringify(body) : undefined });
    const j = await r.json().catch(() => ({ ok: false, error: '連線錯誤 ' + r.status }));
    if (r.status === 401) { TOK = ''; sessionStorage.removeItem('zfs_tok'); login(); throw new Error(j.error || '請重新登入'); }
    if (!j.ok) throw new Error(j.error);
    return j.data;
  }
  const q = (o) => '?' + new URLSearchParams(Object.assign({ t: TOK }, o)).toString();

  async function start() {
    try { INFO = await api('info' + (TOK ? '?t=' + TOK : '')); } catch (e) { $('#main').append(h('div', { class: 'card' }, '無法連到伺服器：' + e.message)); return; }
    if (INFO.emergency) {
      const b = $('#banner');
      if (INFO.moved) {
        b.innerHTML = '';
        b.append('↪ 這台伺服器空間不足，上傳已轉到「' + INFO.moved.name + '」（帳號密碼相同）。 ');
        const a = document.createElement('a'); a.href = INFO.moved.web; a.textContent = '改連 ' + INFO.moved.web; a.style.color = 'inherit'; a.style.fontWeight = '700';
        b.append(a);
      } else b.textContent = '🚨 伺服器空間緊急控管中，暫停上傳（下載照常）。' + (INFO.emergency_reason || '');
      b.classList.remove('hide');
    }
    if (INFO.user) browse(location.hash.slice(1) ? decodeURIComponent(location.hash.slice(1)) : '/'); else login();
  }

  function helperCard() {
    return h('div', { class: 'card helper' }, h('img', { src: '/icons/helper.png', alt: '' }),
      h('div', { class: 't' }, h('b', {}, '小柯機器人FTP助手'), h('div', { class: 'hint' }, '常常傳大量檔案，建議安裝 App：Windows、Mac、Android 到 GitHub 下載，iPhone／iPad 到 App Store。登入後可以下載站台檔，匯入 App 一按就連線。')),
      h('div', { class: 'btns' }, h('a', { href: INFO.helper_url, target: '_blank' }, h('button', {}, '⬇ 下載')), h('a', { href: INFO.helper_ios, target: '_blank' }, h('button', {}, ' App Store')),
        TOK ? h('a', { href: '/s/helper_site' + q({}) }, h('button', {}, '🧩 站台檔')) : null));
  }

  function login() {
    $('#who').classList.add('hide');
    const un = h('input', { placeholder: '帳號', autocomplete: 'username', autocapitalize: 'off' });
    const pw = h('input', { type: 'password', placeholder: '密碼', autocomplete: 'current-password' });
    const err = h('div', { class: 'err' });
    const go = async (anon) => {
      try {
        const r = await api('login', anon ? { uname: 'anonymous' } : { uname: un.value.trim(), pw: pw.value });
        TOK = r.token; sessionStorage.setItem('zfs_tok', TOK); INFO.user = r.user; browse('/');
      } catch (e) { err.textContent = e.message; }
    };
    pw.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
    $('#main').replaceChildren(h('div', { class: 'card login' }, h('h2', {}, '登入'), INFO.banner ? h('div', { class: 'hint' }, INFO.banner) : null, un, pw, err,
      h('button', { class: 'primary', onclick: () => go() }, '登入'),
      INFO.anonymous ? h('button', { onclick: () => go(true) }, '🙋 訪客進入（只能下載公開資料）') : null,
      h('div', { class: 'hint' }, '帳號密碼請向老師、領隊或管理者索取。')), helperCard());
    setTimeout(() => un.focus(), 50);
  }

  async function browse(path) {
    CWD = path || '/';
    let d;
    try { d = await api('list' + q({ path: CWD })); } catch (e) { if (TOK) { CWD = '/'; if (path !== '/') return browse('/'); } $('#main').replaceChildren(h('div', { class: 'card' }, e.message)); return; }
    CWD = d.path;
    history.replaceState(null, '', '#' + encodeURIComponent(CWD));
    const u = INFO.user;
    const who = $('#who');
    who.textContent = '👤 ' + u.name + '　登出';
    who.classList.remove('hide');
    who.onclick = async () => { await api('logout', {}).catch(() => 0); TOK = ''; sessionStorage.removeItem('zfs_tok'); INFO.user = null; login(); };
    const parts = CWD.split('/').filter(Boolean);
    const file = h('input', { type: 'file', multiple: true, class: 'hide', onchange: (e) => upload([...e.target.files]) });
    const media = h('input', { type: 'file', multiple: true, accept: 'image/*,video/*', class: 'hide', onchange: (e) => upload([...e.target.files]) });
    const rows = d.items.map((it) => {
      const p = (CWD === '/' ? '' : CWD) + '/' + it.name;
      if (it.dir) return h('div', { class: 'row dir', onclick: () => browse(p) }, h('span', { class: 'ic' }, '📁'), h('div', { class: 'nm' }, h('b', {}, it.name), h('small', {}, it.mtime)), h('span', {}, '›'));
      const url = '/s/dl' + q({ path: p });
      return h('div', { class: 'row' },
        IMG.test(it.name) && it.size < 15e6 ? h('img', { class: 'th', src: url + '&inline=1', loading: 'lazy', onclick: () => view(url + '&inline=1', false) }) : h('span', { class: 'ic' }, icon(it.name)),
        h('div', { class: 'nm' }, h('b', {}, it.name), h('small', {}, size(it.size) + '・' + it.mtime)),
        VID.test(it.name) ? h('button', { onclick: () => view(url + '&inline=1', true) }, '▶') : null,
        d.can.download ? h('a', { href: url, download: it.name }, h('button', {}, '⬇')) : null,
        d.can.delete ? h('button', { class: 'danger', onclick: async () => { if (!confirm('刪除「' + it.name + '」？')) return; try { await api('delete', { paths: [p] }); browse(CWD); } catch (e) { alert(e.message); } } }, '🗑') : null);
    });
    $('#main').replaceChildren(
      h('div', { class: 'me' }, u.name + '（' + u.uname + '）・' + u.perm + (u.quota_mb ? '・已用 ' + size(u.used) + ' / ' + u.quota_mb + ' MB' : '')),
      h('div', { class: 'crumbs' }, h('button', { onclick: () => browse('/') }, '🏠'), parts.map((p, i) => [' / ', h('button', { onclick: () => browse('/' + parts.slice(0, i + 1).join('/')) }, p)])),
      h('div', { class: 'tools' },
        d.can.upload && !d.blocked ? h('button', { class: 'primary up', onclick: () => media.click() }, '📷 上傳照片／影片') : null,
        d.can.upload && !d.blocked ? h('button', { class: 'up', onclick: () => file.click() }, '📤 上傳檔案') : null,
        d.can.mkdir ? h('button', { onclick: async () => { const n = prompt('資料夾名稱'); if (!n) return; try { await api('mkdir', { path: CWD, name: n }); browse(CWD); } catch (e) { alert(e.message); } } }, '📁 新資料夾') : null,
        h('button', { onclick: () => browse(CWD) }, '🔄')),
      d.blocked ? h('div', { class: 'banner' }, '⛔ 目前不能上傳：' + d.blocked) : null,
      !d.can.upload && CWD !== '/' ? h('div', { class: 'hint', style: { marginBottom: '8px' } }, '這個資料夾只能下載。') : null,
      h('div', { class: 'list' }, rows.length ? rows : h('div', { class: 'empty' }, '這個資料夾是空的')),
      file, media, h('div', { style: { height: '14px' } }), helperCard());
  }

  function view(src, video) {
    const v = h('div', { class: 'viewer', onclick: (e) => { if (e.target === v) v.remove(); } }, video ? h('video', { src, controls: true, autoplay: true }) : h('img', { src }), h('button', { onclick: () => v.remove() }, '✕ 關閉'));
    document.body.append(v);
  }

  // 上傳：一次一個，顯示進度；完成後伺服器掃毒，沒問題才出現在資料夾
  let qbox = null;
  async function upload(files) {
    if (!files.length) return;
    const dir = CWD;
    if (!qbox) { qbox = h('div', { class: 'q' }); document.body.append(qbox); }
    const items = files.map((f) => { const bar = h('i', { style: { width: '0%' } }); const st = h('span', {}, '等待'); const el = h('div', {}, h('div', { class: 'it' }, h('span', {}, f.name), st), h('div', { class: 'bar' }, bar)); qbox.append(el); return { f, bar, st, el }; });
    let ok = 0, scan = false;
    for (const it of items) {
      try {
        const r = await new Promise((res, rej) => {
          const x = new XMLHttpRequest();
          x.open('PUT', '/s/up' + q({ path: dir, name: it.f.name }));
          x.setRequestHeader('X-Token', TOK);
          x.upload.onprogress = (e) => { if (e.lengthComputable) { it.bar.style.width = (e.loaded * 100 / e.total).toFixed(0) + '%'; it.st.textContent = (e.loaded * 100 / e.total).toFixed(0) + '%'; } };
          x.onload = () => { try { const j = JSON.parse(x.responseText); j.ok ? res(j.data) : rej(new Error(j.error)); } catch (e) { rej(new Error('錯誤 ' + x.status)); } };
          x.onerror = () => rej(new Error('連線中斷'));
          x.send(it.f);
        });
        ok++; scan = scan || r.scanning;
        it.st.textContent = r.scanning ? '✔ 掃毒中' : '✔ 完成';
      } catch (e) { it.st.textContent = '✘ ' + e.message; it.bar.style.background = '#f87171'; }
    }
    if (scan) qbox.append(h('div', { class: 'hint', style: { color: '#93c5fd' } }, '上傳的檔案正在掃描病毒，沒問題幾秒後就會出現在資料夾。'));
    setTimeout(() => { if (qbox) { qbox.remove(); qbox = null; } browse(CWD); }, ok === items.length ? 2500 : 7000);
    setTimeout(() => browse(CWD), 9000);
  }

  // 電腦瀏覽器可以直接拖檔案進來上傳
  let dragN = 0;
  addEventListener('dragenter', (e) => { if (TOK && e.dataTransfer.types.includes('Files')) { dragN++; $('#drop').classList.remove('hide'); } });
  addEventListener('dragleave', () => { if (--dragN <= 0) { dragN = 0; $('#drop').classList.add('hide'); } });
  addEventListener('dragover', (e) => e.preventDefault());
  addEventListener('drop', (e) => { e.preventDefault(); dragN = 0; $('#drop').classList.add('hide'); if (TOK) upload([...e.dataTransfer.files]); });

  start();
})();
