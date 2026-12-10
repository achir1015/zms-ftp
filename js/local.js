/**
 * 線上版（GitHub Pages）的「虛擬伺服器」：和電腦版同一套畫面，API 改由瀏覽器處理。
 * - 分享區的檔案存在這台瀏覽器（IndexedDB），帳號、匯入排程、紀錄存在 localStorage
 * - 線上版不能真的開 FTP（瀏覽器做不到），伺服器開關、連線、傳輸是「模擬」，用來練習與教學
 * - 匯入：從這台電腦選檔案／資料夾（或拖進視窗），同樣有匯入標記、四個步驟、逐步模式、等待來源
 * - 掃毒：內建規則（EICAR 測試碼、偽裝副檔名、執行檔、含巨集的 Office），有問題就隔離並詢問
 */
(function (global) {
  'use strict';
  if (!global.Platform || !global.Platform.local) return;      // 電腦版不載入

  const KEY = 'zf.local.v1';
  const HELPER_URL = 'https://github.com/achir1015/xiaoke-ftp/releases/latest';
  const HELPER_IOS = 'https://apps.apple.com/tw/app/id6833313649';
  const ROOT_LABEL = '這台瀏覽器的分享區';
  const PERMS = { read: '只能下載', upload: '下載＋上傳（不能刪除）', dropbox: '只能上傳（交作業用，看得到自己資料夾）', full: '完整權限（上傳、刪除、改名）' };
  const SCEN = {
    class: { name: '上課教學', icon: '🏫', desc: '老師放講義（學生只能下載），學生各自交作業（只看得到自己的作業資料夾）', count: 30, prefix: 'student', hours: 8, readonly: '講義', private: '作業繳交', shared: '' },
    bus: { name: '遊覽車分享', icon: '🚌', desc: '車上每個人都能上傳照片、下載行程表與大家的照片（不能刪別人的）', count: 45, prefix: 'seat', hours: 72, readonly: '行程表', private: '', shared: '大家的照片' },
    camp: { name: '營隊戶外活動', icon: '⛺', desc: '各小隊有自己的資料夾，輔導員可以看全部；活動結束帳號自動到期', count: 8, prefix: 'team', hours: 96, readonly: '活動手冊', private: '小隊資料夾', shared: '活動照片' },
  };
  const ROLES = { 系統管理員: { SRV: 2, ACC: 2, FILE: 2, IMP: 2, SCAN: 2, SPACE: 2, SYS: 2 } };
  const EICAR = 'X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!H+H*';
  const pad = (n) => String(n).padStart(2, '0');
  const now = (d = new Date()) => d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds());
  const ymd = () => now().slice(0, 10);
  const rnd = (n) => Array.from({ length: n }, () => Math.floor(Math.random() * 10)).join('');
  const norm = (p) => '/' + String(p || '').replace(/\\/g, '/').split('/').filter((x) => x && x !== '.' && x !== '..').join('/');
  const parent = (p) => norm(p).split('/').slice(0, -1).join('/') || '/';
  const base = (p) => norm(p).split('/').pop();
  const join = (a, b) => norm(norm(a) + '/' + b);

  // ------------------------------------------------------------------ 儲存
  const DEF = () => ({
    seq: {}, accounts: [], imports: [], items: [], scan_logs: [], events: [], transfers: [], quarantine: [], audit: [],
    opts: { anonymous: false, scan_uploads: true, scan_before_import: true, scan_after_import: true, block_suspicious: true, engines: ['builtin'],
      disk_warn_pct: 85, disk_emergency_pct: 95, min_free_mb: 50, auto_emergency: true, emergency: false, emergency_reason: '',
      readonly_dirs: [], private_dirs: [], ftp_port: 2121, web_port: 8021 },
    company: { name: '' }, srv: { on: false, since: 0 },
  });
  let S = DEF();
  try { S = Object.assign(DEF(), JSON.parse(localStorage.getItem(KEY) || '{}')); S.opts = Object.assign(DEF().opts, S.opts); } catch (e) { S = DEF(); }
  let saveT = 0;
  const save = () => { clearTimeout(saveT); saveT = setTimeout(() => { try { localStorage.setItem(KEY, JSON.stringify(S)); } catch (e) { /* 空間不足 */ } }, 150); };
  const id = (k) => (S.seq[k] = (S.seq[k] || 0) + 1);
  const trim = (arr, n) => { if (arr.length > n) arr.splice(0, arr.length - n); };

  // 檔案（IndexedDB）：FS 是記憶體中的索引，blob 在 IndexedDB
  const FS = new Map();          // path → { dir, size, mtime, demo }
  FS.set('/', { dir: true, size: 0, mtime: now() });
  let idb = null;
  const dbReady = new Promise((resolve) => {
    let req;
    try { req = indexedDB.open('zf-share', 1); } catch (e) { resolve(); return; }
    req.onupgradeneeded = () => req.result.createObjectStore('f');
    req.onerror = () => resolve();
    req.onsuccess = () => {
      idb = req.result;
      const tx = idb.transaction('f').objectStore('f').openCursor();
      tx.onsuccess = (e) => {
        const c = e.target.result;
        if (!c) { resolve(); return; }
        const v = c.value; FS.set(c.key, { dir: v.dir, size: v.size, mtime: v.mtime, demo: v.demo }); c.continue();
      };
      tx.onerror = () => resolve();
    };
  });
  const store = (mode) => idb.transaction('f', mode).objectStore('f');
  const idbDo = (fn) => new Promise((res, rej) => { if (!idb) { res(null); return; } const r = fn(); r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); });
  async function mkdirs(p, demo) {
    p = norm(p);
    if (p === '/') return;
    await mkdirs(parent(p), demo);
    if (FS.has(p)) { if (!FS.get(p).dir) throw new Error('同名的檔案已經存在：' + p); return; }
    const v = { dir: true, size: 0, mtime: now(), demo: !!demo };
    FS.set(p, v);
    await idbDo(() => store('readwrite').put(v, p));
  }
  async function putFile(p, blob, demo) {
    p = norm(p);
    await mkdirs(parent(p), demo);
    const v = { dir: false, size: blob.size, mtime: now(), demo: !!demo, blob };
    FS.set(p, { dir: false, size: v.size, mtime: v.mtime, demo: v.demo });
    await idbDo(() => store('readwrite').put(v, p));
    return p;
  }
  const getBlob = async (p) => { const v = await idbDo(() => store('readonly').get(norm(p))); return v && v.blob; };
  const under = (p) => { p = norm(p); return [...FS.keys()].filter((k) => k === p || k.startsWith(p === '/' ? '/' : p + '/')); };
  async function remove(p) {
    let freed = 0;
    for (const k of under(p)) { if (k === '/') continue; freed += FS.get(k).dir ? 0 : FS.get(k).size; FS.delete(k); await idbDo(() => store('readwrite').delete(k)); }
    return freed;
  }
  function uniqueName(p) {
    if (!FS.has(p)) return p;
    const dir = parent(p), b = base(p), m = b.match(/^(.*?)(\.[^.]*)?$/);
    for (let i = 2; ; i++) { const q = join(dir, m[1] + '（' + i + '）' + (m[2] || '')); if (!FS.has(q)) return q; }
  }
  const usedBytes = () => { let n = 0; FS.forEach((v) => { if (!v.dir) n += v.size; }); return n; };

  // ------------------------------------------------------------------ 紀錄
  function event(message, level = 'info', kind = 'server') { S.events.push({ id: id('ev'), at: now(), level, kind, message }); trim(S.events, 400); save(); }
  function xfer(o) { S.transfers.push(Object.assign({ id: id('xf'), at: now(), account: '', ip: '', via: 'web', op: 'upload', path: '', size: 0, secs: 0, status: 'ok', note: '', demo: 0 }, o)); trim(S.transfers, 3000); save(); }
  function audit(action, target, detail) { S.audit.push({ id: id('au'), at: now(), uid: 'admin', action, target: target || '', detail: detail || '' }); trim(S.audit, 500); save(); }
  function today() {
    const t = { up_n: 0, up_b: 0, down_n: 0, down_b: 0, logins: 0, fails: 0, bad: 0 }, d = ymd();
    for (const x of S.transfers) {
      if (!x.at.startsWith(d)) continue;
      if (x.op === 'upload' && x.status === 'ok') { t.up_n++; t.up_b += x.size; }
      if (x.op === 'download' && x.status === 'ok') { t.down_n++; t.down_b += x.size; }
      if (x.op === 'login') { if (x.status === 'ok') t.logins++; else t.fails++; }
    }
    t.bad = S.scan_logs.filter((r) => r.at.startsWith(d) && r.status === 'infected').length;
    return t;
  }

  // ------------------------------------------------------------------ 掃毒（內建規則）
  const DOC = /\.(pdf|docx?|xlsx?|pptx?|jpe?g|png|gif|txt|mp3|mp4|mov|zip|rar)\.(exe|scr|com|bat|cmd|pif|vbs|js|jse|wsf|hta|msi|lnk)$/i;
  const EXE = /\.(exe|scr|com|bat|cmd|pif|vbs|vbe|js|jse|wsf|hta|msi|ps1|lnk|jar)$/i;
  const MACRO = /\.(docm|xlsm|pptm|dotm|xltm)$/i;
  async function scanBlob(name, blob) {
    const threats = [], warnings = [];
    const head = await blob.slice(0, 65536).arrayBuffer();
    const u8 = new Uint8Array(head);
    let txt = '';
    for (let i = 0; i < u8.length; i++) txt += String.fromCharCode(u8[i]);
    if (txt.includes(EICAR)) threats.push({ name: 'EICAR-Test-File（業界標準測試病毒）', file: name, engine: '內建規則' });
    if (DOC.test(name)) (S.opts.block_suspicious ? threats : warnings).push({ name: '偽裝成文件的執行檔（' + name.split('.').slice(-2).join('.') + '）', file: name, engine: '內建規則' });
    else if (u8[0] === 0x4d && u8[1] === 0x5a && !EXE.test(name) && !/\.(dll|sys|ocx|cpl|efi)$/i.test(name)) (S.opts.block_suspicious ? threats : warnings).push({ name: '副檔名被改過的 Windows 執行檔', file: name, engine: '內建規則' });
    else if (EXE.test(name)) warnings.push({ name: '執行檔或腳本（請確認來源）', file: name, engine: '內建規則' });
    if (MACRO.test(name)) (S.opts.block_suspicious ? threats : warnings).push({ name: '含巨集的 Office 檔', file: name, engine: '內建規則' });
    if (/powershell\s+-e(nc)?\s|WScript\.Shell|CreateObject\("ADODB\.Stream"\)/i.test(txt) && !/\.(txt|md)$/i.test(name)) (S.opts.block_suspicious ? threats : warnings).push({ name: '可疑下載／執行指令', file: name, engine: '內建規則' });
    return { status: threats.length ? 'infected' : warnings.length ? 'suspicious' : 'clean', threats, warnings };
  }
  function scanLog(o) {
    const r = Object.assign({ id: id('scan'), at: now(), uid: 'admin', phase: 'manual', target: '', status: 'clean', threats: 0, decision: '', hold: '', dest: '', import_item: 0, demo: 0, threat_list: [], warning_list: [] }, o);
    r.threats = r.threat_list.length;
    S.scan_logs.push(r); trim(S.scan_logs, 1000); save();
    return r;
  }
  async function hold(blob, original, phase, uid, res, importItem) {
    const q = { id: id('q'), at: now(), original, size: blob.size, key: 'q' + Date.now() + Math.random().toString(36).slice(2) };
    await idbDo(() => store('readwrite').put({ dir: false, size: blob.size, mtime: now(), blob, q: true }, '\u0000' + q.key));
    S.quarantine.push(q);
    const log = scanLog({ phase, uid, target: original, status: 'infected', decision: 'pending', hold: q.key, threat_list: res.threats, warning_list: res.warnings, import_item: importItem || 0 });
    event('⚠ ' + original + ' 發現「' + res.threats.map((t) => t.name).join('、') + '」，已隔離，等待管理者決定是否刪除', 'error', 'scan');
    return log;
  }

  // ------------------------------------------------------------------ 選檔（匯入來源）
  const SRC = new Map();        // 來源名稱 → [{ rel, file }]
  function addSource(files, folder) {
    if (!files.length) return [];
    if (folder) {
      const top = (files[0].webkitRelativePath || files[0].name).split('/')[0];
      const key = '📁 ' + top;
      SRC.set(key, files.map((f) => ({ rel: f.webkitRelativePath || f.name, file: f })));
      return [key];
    }
    return files.map((f) => { const key = '📄 ' + f.name; SRC.set(key, [{ rel: f.name, file: f }]); return key; });
  }
  function pick(folder, multiple) {
    return new Promise((resolve) => {
      const inp = document.createElement('input');
      inp.type = 'file'; inp.multiple = multiple !== false;
      if (folder) inp.webkitdirectory = true;
      inp.style.display = 'none';
      let done = false;
      const fin = (v) => { if (!done) { done = true; inp.remove(); resolve(v); } };
      inp.onchange = () => fin(addSource([...inp.files], folder));
      inp.oncancel = () => fin([]);
      document.body.append(inp); inp.click();
    });
  }
  // 拖放：檔案與資料夾（DataTransferItem.webkitGetAsEntry）
  async function readEntry(entry, prefix, out) {
    if (entry.isFile) { const f = await new Promise((r, j) => entry.file(r, j)); out.push({ rel: prefix + f.name, file: f }); return; }
    const reader = entry.createReader();
    for (;;) {
      const list = await new Promise((r, j) => reader.readEntries(r, j));
      if (!list.length) break;
      for (const e of list) await readEntry(e, prefix + entry.name + '/', out);
    }
  }
  async function dropToSources(dt) {
    const keys = [];
    const items = [...(dt.items || [])].map((i) => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean);
    if (!items.length) return addSource([...dt.files], false);
    for (const e of items) {
      if (e.isFile) { const f = await new Promise((r, j) => e.file(r, j)); keys.push(...addSource([f], false)); continue; }
      const out = [];
      await readEntry(e, '', out);
      const key = '📁 ' + e.name; SRC.set(key, out); keys.push(key);
    }
    return keys;
  }

  // ------------------------------------------------------------------ 匯入排程
  const running = new Set();
  function newMark() {
    const d = ymd().replace(/-/g, '');
    const k = 'mark' + d;
    return 'IMP-' + d + '-' + String(id(k)).padStart(3, '0');
  }
  function listSource(key) {
    const s = SRC.get(key);
    if (!s) return null;
    const single = s.length === 1 && s[0].rel === s[0].file.name && key.startsWith('📄');
    return s.map((x) => ({ rel: single ? x.file.name : x.rel, file: x.file }));
  }
  function createImport(b, demo) {
    const sources = (b.sources || []).filter(Boolean);
    if (!sources.length) throw new Error('請先選擇要匯入的檔案或資料夾');
    const items = [];
    for (const k of sources) for (const x of (listSource(k) || [])) items.push(x);
    if (!items.length) throw new Error('來源裡沒有檔案（線上版重新整理網頁後，之前選的檔案要重選）');
    const imp = { id: id('imp'), mark: newMark(), name: b.name || ('匯入 ' + items.length + ' 個檔案'), uid: 'admin', sources, target: String(b.target || '').replace(/^\/+|\/+$/g, ''),
      run_at: b.run_at ? String(b.run_at).replace('T', ' ').slice(0, 16) + ':00' : null,
      options: Object.assign({ pre_scan: true, post_scan: true, conflict: 'rename', step: false }, b.options || {}, { _retry: 0 }),
      status: 'scheduled', total: items.length, done_n: 0, bad_n: 0, bytes: items.reduce((a, x) => a + x.file.size, 0), message: '', created_at: now(), started_at: null, ended_at: null, demo: demo ? 1 : 0 };
    S.imports.push(imp);
    for (const x of items) S.items.push({ id: id('item'), import_id: imp.id, src: x.src || x.rel, srcKey: sources.find((k) => (listSource(k) || []).includes(x)) || '', rel: x.rel, size: x.file.size, status: 'pending', steps: [], dest: '', at: '' });
    imp.message = imp.run_at ? '排定 ' + imp.run_at.slice(0, 16) + ' 執行' : '即將開始';
    save();
    event('📥 建立匯入排程 ' + imp.mark + '「' + imp.name + '」，共 ' + items.length + ' 個檔案' + (imp.run_at ? '，排定 ' + imp.run_at.slice(5, 16) : ''), 'info', 'import');
    return imp;
  }
  const findImport = (k) => S.imports.find((x) => String(x.id) === String(k) || x.mark === String(k).trim().toUpperCase());
  const step = (it, name, ok, msg) => { it.steps.push({ t: now().slice(11), step: name, ok, msg }); it.at = now(); };
  function fileFor(it) {
    for (const [k, list] of SRC) { if (it.srcKey && k !== it.srcKey) continue; const f = list.find((x) => x.rel === it.rel || (k.startsWith('📄') && x.file.name === it.rel)); if (f) return f.file; }
    return null;
  }
  async function runImport(imp) {
    if (running.has(imp.id)) return;
    running.add(imp.id);
    try {
      if (!imp.started_at) imp.started_at = now();
      imp.status = 'running'; imp.message = '匯入中…'; save();
      const items = S.items.filter((x) => x.import_id === imp.id && ['pending', 'waiting'].includes(x.status));
      let missing = 0;
      for (const it of items) {
        if (imp.status !== 'running') return;
        if (S.opts.emergency) { imp.status = 'paused'; imp.message = '緊急控管：空間不足暫停，空間恢復後按「繼續」'; save(); return; }
        it.steps = [];
        const file = fileFor(it);
        if (!file) { step(it, '檢查來源', false, '找不到來源（線上版重新整理網頁後，選過的檔案要重選）'); it.status = 'waiting'; missing++; save(); continue; }
        step(it, '檢查來源', true, '找到檔案，' + F2(file.size));
        await sleep(120);
        if (imp.options.pre_scan && S.opts.scan_before_import) {
          const r = await scanBlob(it.rel, file);
          if (r.status === 'infected') {
            step(it, '匯入前掃毒', false, '發現 ' + r.threats.map((t) => t.name).join('、') + '，不匯入');
            scanLog({ phase: 'pre_import', target: it.rel, status: 'infected', decision: 'blocked', threat_list: r.threats, warning_list: r.warnings, import_item: it.id });
            event('⛔ ' + imp.mark + '：' + it.rel + ' 匯入前發現病毒，已擋下', 'error', 'import');
            it.status = 'blocked'; imp.bad_n++; save(); await pauseIfStep(imp); continue;
          }
          scanLog({ phase: 'pre_import', target: it.rel, status: r.status, warning_list: r.warnings, import_item: it.id });
          step(it, '匯入前掃毒', true, r.status === 'clean' ? '沒有發現病毒' : '有提醒：' + r.warnings.map((t) => t.name).join('、'));
        }
        await sleep(120);
        let dest = join(imp.target || '/', it.rel);
        if (FS.has(dest)) {
          if (imp.options.conflict === 'skip') { step(it, '複製', true, '同名檔案已存在，略過'); it.status = 'skipped'; imp.done_n++; save(); await pauseIfStep(imp); continue; }
          if (imp.options.conflict === 'rename') dest = uniqueName(dest);
          else await remove(dest);
        }
        const t0 = performance.now();
        try { await putFile(dest, file, imp.demo); } catch (e) { step(it, '複製', false, e.message); it.status = 'failed'; imp.bad_n++; save(); continue; }
        step(it, '複製', true, '已放到 ' + dest);
        it.dest = dest;
        xfer({ account: '匯入:' + imp.mark, ip: '本機', via: 'import', op: 'upload', path: dest, size: file.size, secs: (performance.now() - t0) / 1000, note: '匯入排程', demo: imp.demo });
        if (imp.options.post_scan && S.opts.scan_after_import) {
          const r = await scanBlob(dest, file);
          if (r.status === 'infected') {
            await remove(dest);
            await hold(file, dest, 'post_import', 'admin', r, it.id);
            step(it, '匯入後掃毒', false, '發現 ' + r.threats.map((t) => t.name).join('、') + '，已隔離，等待決定');
            it.status = 'infected'; imp.bad_n++; save(); await pauseIfStep(imp); continue;
          }
          step(it, '匯入後掃毒', true, '沒有發現病毒');
        }
        it.status = 'done'; imp.done_n++; save();
        await pauseIfStep(imp);
        if (imp.status !== 'running') return;
      }
      if (missing) {
        imp.options._retry = (imp.options._retry || 0) + 1;
        if (imp.options._retry > 3) { finish(imp); return; }
        imp.status = 'waiting'; imp.message = missing + ' 個檔案找不到來源，等待來源（每 20 秒再試，第 ' + imp.options._retry + '／3 次）';
        imp.retry_at = Date.now() + 20000; save(); return;
      }
      finish(imp);
    } finally { running.delete(imp.id); }
  }
  async function pauseIfStep(imp) {
    const left = S.items.some((x) => x.import_id === imp.id && ['pending', 'waiting'].includes(x.status));
    if (imp.options.step && left && imp.status === 'running') { imp.status = 'paused'; imp.message = '逐步模式：這個檔案做完了，按「下一步」繼續'; save(); }
  }
  function finish(imp) {
    S.items.filter((x) => x.import_id === imp.id && ['pending', 'waiting'].includes(x.status)).forEach((x) => { x.status = 'failed'; step(x, '檢查來源', false, '一直找不到來源，標成失敗'); imp.bad_n++; });
    imp.status = imp.bad_n ? (imp.done_n ? 'partial' : 'failed') : 'done';
    imp.ended_at = now();
    imp.message = imp.bad_n ? '完成：匯入 ' + imp.done_n + ' 個，' + imp.bad_n + ' 個沒有匯入（病毒、來源消失或失敗）' : '完成：' + imp.done_n + ' 個檔案都匯入了';
    event((imp.bad_n ? '⚠ ' : '✅ ') + imp.mark + ' ' + imp.message, imp.bad_n ? 'warn' : 'info', 'import');
    save();
  }
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  function F2(n) { return global.F && global.F.size ? global.F.size(n) : n + ' B'; }

  // ------------------------------------------------------------------ 空間
  let est = { quota: 0, usage: 0 };
  async function refreshEst() { try { if (navigator.storage && navigator.storage.estimate) est = await navigator.storage.estimate(); } catch (e) { /* 略過 */ } }
  function space() {
    const total = est.quota || 2 * 1024 ** 3, used = est.usage || usedBytes(), free = Math.max(0, total - used);
    const pct = Math.round((used / total) * 1000) / 10;
    const o = S.opts;
    if (o.auto_emergency) {
      const bad = pct >= o.disk_emergency_pct || free < o.min_free_mb * 1048576;
      if (bad && !o.emergency) { o.emergency = true; o.emergency_auto = true; o.emergency_reason = '自動：瀏覽器空間已用 ' + pct + '%'; event('🚨 ' + o.emergency_reason + '，啟動緊急控管（擋上傳與匯入）', 'error', 'space'); save(); }
      if (!bad && o.emergency && o.emergency_auto) { o.emergency = false; o.emergency_auto = false; o.emergency_reason = ''; event('空間恢復，自動解除緊急控管', 'info', 'space'); save(); }
    }
    return { disk: { total, used, free, pct, drive: '瀏覽器' }, folder: usedBytes(), level: o.emergency ? 'emergency' : pct >= o.disk_warn_pct ? 'warn' : 'ok', emergency: o.emergency, reason: o.emergency_reason,
      auto: o.auto_emergency, warn_pct: o.disk_warn_pct, emergency_pct: o.disk_emergency_pct, min_free_mb: o.min_free_mb, staging: 0, quarantine: S.quarantine.reduce((a, q) => a + q.size, 0), share_root: ROOT_LABEL };
  }

  // ------------------------------------------------------------------ 模擬連線
  const SIM = { on: false, until: 0, virus: false, conns: [], speed: [], timer: 0 };
  const NAMES = ['小明', '小華', '阿美', '志強', '怡君', '家豪', '雅婷', '俊傑'];
  function status() {
    return { ftp: S.srv.on, ftp_port: S.opts.ftp_port, error: '', since: S.srv.since, web: S.srv.on, web_port: S.opts.web_port, web_error: '',
      addresses: S.srv.on ? ['192.168.1.23（模擬）'] : [], conns: SIM.conns.length, scanning: 0, emergency: S.opts.emergency, emergency_reason: S.opts.emergency_reason,
      anonymous: S.opts.anonymous, share_root: ROOT_LABEL, helper_url: HELPER_URL, helper_ios: HELPER_IOS };
  }
  async function simTick() {
    const t = Date.now() / 1000;
    let up = 0, down = 0;
    if (SIM.on && Date.now() > SIM.until) { SIM.on = false; event('🧪 模擬連線結束', 'info', 'sim'); }
    const accs = S.accounts.filter((a) => a.active);
    if (SIM.on && SIM.conns.length < Math.min(6, accs.length) && Math.random() < 0.4) {
      const a = accs[Math.floor(Math.random() * accs.length)];
      if (!SIM.conns.some((c) => c.user === a.uname)) {
        const via = Math.random() < 0.5 ? 'web' : 'ftp';
        const c = { id: id('conn'), user: a.uname, name: a.name, ip: '192.168.1.' + (100 + Math.floor(Math.random() * 120)), via, since: t, cwd: '/', xfer: null, left: 3 + Math.floor(Math.random() * 5) };
        SIM.conns.push(c);
        xfer({ account: a.uname, ip: c.ip, via, op: 'login', note: '模擬登入', demo: 1 });
        event('👤 ' + (a.name || a.uname) + ' 從 ' + c.ip + ' 連線（' + (via === 'web' ? '網頁' : 'FTP') + '，模擬）', 'info', 'conn');
      }
    }
    for (const c of SIM.conns.slice()) {
      if (c.xfer) {
        const x = c.xfer, step = x.speed * (0.7 + Math.random() * 0.6);
        x.bytes = Math.min(x.size, x.bytes + step);
        if (x.op === 'upload') up += step; else down += step;
        if (x.bytes >= x.size) {
          c.xfer = null;
          if (x.op === 'upload') {
            const blob = x.virus ? new Blob([EICAR]) : new Blob([new Uint8Array(Math.min(x.size, 4096))], { type: 'image/jpeg' });
            const res = S.opts.scan_uploads ? await scanBlob(x.path, blob) : { status: 'clean', threats: [], warnings: [] };
            if (res.status === 'infected') { await hold(blob, x.path, 'upload', c.user, res); xfer({ account: c.user, ip: c.ip, via: c.via, op: 'upload', path: x.path, size: x.size, secs: (Date.now() / 1000 - x.t0), status: 'infected', note: '掃毒發現問題，已隔離', demo: 1 }); }
            else { await putFile(uniqueName(x.path), new Blob([new Uint8Array(Math.min(x.size, 8192))], { type: "image/jpeg" }), true).catch(() => 0); xfer({ account: c.user, ip: c.ip, via: c.via, op: 'upload', path: x.path, size: x.size, secs: (Date.now() / 1000 - x.t0), note: '模擬上傳（掃毒通過）', demo: 1 }); }
          } else xfer({ account: c.user, ip: c.ip, via: c.via, op: 'download', path: x.path, size: x.size, secs: (Date.now() / 1000 - x.t0), note: '模擬下載', demo: 1 });
          c.left--;
        }
      } else if (!SIM.on || c.left <= 0) {
        SIM.conns.splice(SIM.conns.indexOf(c), 1);
        xfer({ account: c.user, ip: c.ip, via: c.via, op: 'logout', note: '連線結束（' + Math.round(t - c.since) + ' 秒）', demo: 1 });
      } else if (Math.random() < 0.6) {
        const files = [...FS.entries()].filter(([, v]) => !v.dir);
        const upload = !files.length || Math.random() < 0.55;
        const virus = upload && SIM.virus && Math.random() < 0.15;
        const path = upload ? '/示範-大家的照片/' + (virus ? '免費遊戲.pdf.exe' : 'IMG_' + rnd(4) + '.jpg') : files[Math.floor(Math.random() * files.length)][0];
        if (upload && S.opts.emergency) { xfer({ account: c.user, ip: c.ip, via: c.via, op: 'upload', path, status: 'denied', note: '緊急控管：暫停上傳', demo: 1 }); c.left--; continue; }
        const size = upload ? (virus ? 68 : (800 + Math.random() * 3200) * 1024) : (FS.get(path).size || 200 * 1024);
        c.xfer = { op: upload ? 'upload' : 'download', path, size: Math.round(size), bytes: 0, speed: (300 + Math.random() * 1800) * 1024, t0: Date.now() / 1000, virus };
        c.cwd = parent(path);
      }
    }
    SIM.speed.push([Math.round(t), Math.round(up), Math.round(down), SIM.conns.length]);
    trim(SIM.speed, 240);
    if (!SIM.on && !SIM.conns.length && SIM.timer) { clearInterval(SIM.timer); SIM.timer = 0; }
  }
  function startTicker() { if (!SIM.timer) SIM.timer = setInterval(() => simTick().catch(() => 0), 1000); }

  // 排程器：每秒看看有沒有到時間的匯入
  setInterval(() => {
    const t = now();
    for (const imp of S.imports) {
      if (imp.status === 'scheduled' && (!imp.run_at || imp.run_at <= t)) runImport(imp);
      if (imp.status === 'waiting' && imp.retry_at && Date.now() >= imp.retry_at) { imp.retry_at = 0; runImport(imp); }
    }
  }, 1000);

  // ------------------------------------------------------------------ 虛擬範例
  async function demoMake() {
    await demoClear();
    const r = [['/示範-講義/第一週-課程介紹.txt', '歡迎來上課！這是示範講義。\n線上版的檔案存在這台瀏覽器裡。'], ['/示範-講義/行程表.txt', '08:00 集合\n09:30 出發\n12:00 午餐'], ['/示範-大家的照片/說明.txt', '大家可以把照片上傳到這裡。']];
    for (const [p, txt] of r) await putFile(p, new Blob([txt], { type: 'text/plain' }), true);
    await mkdirs('/示範-作業繳交', true);
    S.opts.readonly_dirs = [...new Set(S.opts.readonly_dirs.concat('示範-講義'))];
    S.opts.private_dirs = [...new Set(S.opts.private_dirs.concat('示範-作業繳交'))];
    const exp = now(new Date(Date.now() + 30 * 86400e3));
    const accs = [{ uname: 'teacher', name: '王老師（示範）', perm: 'full', leader: 1 }].concat([1, 2, 3, 4, 5].map((i) => ({ uname: 'student0' + i, name: '學生 ' + i + ' 號（示範）', perm: 'upload', leader: 0 })));
    for (const a of accs) {
      await mkdirs('/示範-作業繳交/' + a.uname, true);
      saveAccount(Object.assign({ is_new: true, pw: '1234', show_pw: true, grp: '示範班級', quota_mb: 100, expires_at: exp, active: true, home: '' }, a), true);
    }
    // 兩批匯入：一批含 EICAR 測試碼（看匯入前掃毒怎麼擋），一批逐步模式
    const mk = (n, t) => new File([t], n, { type: 'text/plain' });
    SRC.set('📁 畢業旅行照片（示範）', [1, 2, 3].map((i) => ({ rel: '畢業旅行照片/照片說明' + i + '.txt', file: mk('照片說明' + i + '.txt', '第 ' + i + ' 張照片的說明') })));
    SRC.set('📁 來路不明的檔案（示範）', [{ rel: '來路不明的檔案/免費遊戲.com', file: mk('免費遊戲.com', EICAR) }, { rel: '來路不明的檔案/說明.txt', file: mk('說明.txt', '這是正常的文字檔。') }]);
    const a1 = createImport({ sources: ['📁 畢業旅行照片（示範）'], target: '示範-大家的照片', name: '示範：畢業旅行照片（兩分鐘後自動匯入）', run_at: now(new Date(Date.now() + 120e3)).replace(' ', 'T').slice(0, 16) }, true);
    const a2 = createImport({ sources: ['📁 來路不明的檔案（示範）'], target: '示範-講義', name: '示範：來路不明的檔案（逐步模式）', options: { step: true } }, true);
    // 示範傳輸紀錄
    for (let i = 0; i < 80; i++) {
      const a = accs[1 + (i % 5)], d = new Date(Date.now() - (80 - i) * 60e3);
      const up = i % 3 !== 0;
      S.transfers.push({ id: id('xf'), at: now(d), account: a.uname, ip: '192.168.1.' + (101 + (i % 5)), via: i % 2 ? 'web' : 'ftp', op: up ? 'upload' : 'download',
        path: up ? '/示範-大家的照片/IMG_' + (1000 + i) + '.jpg' : '/示範-講義/行程表.txt', size: up ? 1500000 + i * 9000 : 40, secs: up ? 2.4 : 0.1, status: 'ok', note: '示範紀錄', demo: 1 });
    }
    event('🧪 已建立虛擬範例：6 個 FTP 帳號（密碼 1234）、2 批匯入排程', 'info', 'demo');
    save();
    return { accounts: accs.map((a) => a.uname), password: '1234', imports: [a1.mark, a2.mark], root: ROOT_LABEL };
  }
  async function demoClear() {
    const n = { accounts: S.accounts.filter((a) => a.demo).length, imports: S.imports.filter((x) => x.demo).length, transfers: S.transfers.filter((x) => x.demo).length };
    S.accounts = S.accounts.filter((a) => !a.demo);
    const ids = new Set(S.imports.filter((x) => x.demo).map((x) => x.id));
    S.imports = S.imports.filter((x) => !x.demo); S.items = S.items.filter((x) => !ids.has(x.import_id));
    S.transfers = S.transfers.filter((x) => !x.demo);
    for (const p of ['/示範-講義', '/示範-作業繳交', '/示範-大家的照片']) await remove(p);
    S.opts.readonly_dirs = S.opts.readonly_dirs.filter((x) => !x.startsWith('示範-'));
    S.opts.private_dirs = S.opts.private_dirs.filter((x) => !x.startsWith('示範-'));
    save();
    return n;
  }

  // ------------------------------------------------------------------ 帳號
  function saveAccount(b, demo) {
    const u = String(b.uname || '').trim();
    if (!/^[A-Za-z0-9_.\-]{2,32}$/.test(u)) throw new Error('帳號只能用英文、數字、底線、點、減號（2～32 個字）');
    let a = S.accounts.find((x) => x.uname === u);
    if (b.is_new && a) throw new Error('帳號 ' + u + ' 已經存在');
    if (!a) { a = { uname: u, created_at: now(), last_login: null, last_ip: '', demo: demo ? 1 : 0 }; S.accounts.push(a); }
    if (b.is_new && !b.pw) b.pw = rnd(4);
    Object.assign(a, { name: b.name || u, perm: b.perm || 'upload', home: b.home || '', grp: b.grp || '', leader: b.leader ? 1 : 0, quota_mb: +b.quota_mb || 0, speed_kb: +b.speed_kb || 0,
      expires_at: b.expires_at ? String(b.expires_at).replace('T', ' ').slice(0, 16) + ':00' : null, active: b.active === false ? 0 : 1, note: b.note || '' });
    if (b.pw) a.pw_hint = b.show_pw === false ? '' : b.pw;
    a.perm_name = PERMS[a.perm] || a.perm;
    save();
    return { uname: u, pw: b.pw || '' };
  }

  // ------------------------------------------------------------------ API
  const H = {
    state: () => ({ ready: true, error: '', app: '資料助秘FTP伺服器', version: global.ZF_VERSION, credit: '開發：吳玉柱 先生 與 Claude AI Opus 5.5', native: false, online: true,
      funcs: [], roles: ROLES, last_user: 'admin', account_perms: PERMS, scenarios: SCEN, helper_url: HELPER_URL, helper_ios: HELPER_IOS, has_users: true, company: S.company,
      user: { uid: 'admin', name: '我（這台瀏覽器）', role: '系統管理員', dept: '', is_admin: true, perms: ROLES.系統管理員 } }),
    login_auto: () => ({ session: 'local', user: H.state().user }),
    logout: () => ({}),
    password: () => { throw new Error('線上版只有一位使用者，不需要密碼'); },
    dashboard: () => Object.assign(status(), { today: today(), accounts: S.accounts.length, pending_threats: S.scan_logs.filter((r) => r.decision === 'pending').length,
      imports: S.imports.filter((x) => !['done', 'cancelled'].includes(x.status)).slice(-4).reverse(), space: space(), import_running: running.size, sim: SIM.on }),
    monitor: (b, q) => {
      const se = +q.since_event || 0, sx = +q.since_xfer || 0;
      return { status: status(), conns: SIM.conns.map((c) => Object.assign({}, c, { xfer: c.xfer && Object.assign({}, c.xfer) })), speed: SIM.speed,
        events: S.events.filter((e) => e.id > se).slice(-100).reverse(), transfers: S.transfers.filter((x) => x.id > sx).slice(-200).reverse(), totals: { up: 0, down: 0 }, scanning: 0, scan_note: '', today: today() };
    },
    transfers: (b, q) => S.transfers.slice(-(+q.limit || 500)).reverse(),
    srv_start: () => {
      if (!S.srv.on) { S.srv = { on: true, since: Date.now() / 1000 }; event('▶ 伺服器已啟動（線上版是模擬：瀏覽器不能真的開 FTP，請用電腦版）', 'info', 'server'); save(); }
      startTicker();
      return status();
    },
    srv_stop: () => { S.srv.on = false; SIM.on = false; SIM.conns = []; event('⏹ 伺服器已停止', 'info', 'server'); save(); return status(); },
    kick: (b) => { const c = SIM.conns.find((x) => x.id === b.id); if (c) { SIM.conns.splice(SIM.conns.indexOf(c), 1); event('✂ 已中斷 ' + (c.name || c.user) + ' 的連線', 'warn', 'conn'); } return {}; },
    demo_simulate: (b) => {
      if (b.stop) { SIM.on = false; return {}; }
      if (!S.accounts.filter((a) => a.active).length) throw new Error('還沒有 FTP 帳號，請先到「系統 → 虛擬範例」建立，或在「FTP 帳號」新增');
      if (!S.srv.on) H.srv_start();
      SIM.on = true; SIM.until = Date.now() + (+b.minutes || 3) * 60e3; SIM.virus = !!b.virus;
      event('🧪 開始模擬連線 ' + (+b.minutes || 3) + ' 分鐘' + (SIM.virus ? '（含測試病毒）' : ''), 'info', 'sim');
      startTicker();
      return {};
    },
    accounts: (b, q) => ({ rows: S.accounts.filter((a) => !q.grp || a.grp === q.grp).map((a) => Object.assign({}, a, { perm_name: PERMS[a.perm] || a.perm })), groups: [...new Set(S.accounts.map((a) => a.grp).filter(Boolean))], perms: PERMS }),
    account_save: (b) => { saveAccount(b); audit('account_save', b.uname); return {}; },
    account_batch: (b) => {
      const n = Math.min(200, Math.max(1, +b.count || 1)), st = +b.start || 1, w = Math.max(2, String(st + n - 1).length), out = [];
      for (let i = st; i < st + n; i++) {
        const u = (b.prefix || 'user') + String(i).padStart(w, '0');
        if (S.accounts.some((a) => a.uname === u)) continue;
        out.push(saveAccount({ is_new: true, uname: u, name: u, perm: b.perm, grp: b.grp, quota_mb: b.quota_mb, expires_at: b.expires_at, home: String(b.home || '').replace('{u}', u), show_pw: true }));
      }
      event('👥 批次建立 ' + out.length + ' 個帳號', 'info', 'account');
      return out;
    },
    scenario: async (b) => {
      const s = SCEN[b.id]; if (!s) throw new Error('沒有這個情境');
      const grp = b.grp || s.name, exp = now(new Date(Date.now() + s.hours * 3600e3)), n = Math.min(200, Math.max(1, +b.count || s.count)), out = [];
      for (const d of [s.readonly, s.private, s.shared].filter(Boolean)) await mkdirs('/' + d);
      if (s.readonly) S.opts.readonly_dirs = [...new Set(S.opts.readonly_dirs.concat(s.readonly))];
      if (s.private) S.opts.private_dirs = [...new Set(S.opts.private_dirs.concat(s.private))];
      const lname = { class: 'teacher', bus: 'leader', camp: 'counselor' }[b.id];
      const leader = S.accounts.some((a) => a.uname === lname) ? null : saveAccount({ is_new: true, uname: lname, name: { class: '老師', bus: '領隊', camp: '輔導員' }[b.id], perm: 'full', leader: true, grp, pw: b.leader_pw || rnd(6), expires_at: exp, show_pw: true });
      for (let i = 1; i <= n; i++) {
        const u = s.prefix + String(i).padStart(2, '0');
        if (S.accounts.some((a) => a.uname === u)) continue;
        if (s.private) await mkdirs('/' + s.private + '/' + u);
        out.push(saveAccount({ is_new: true, uname: u, name: u, perm: 'upload', grp, expires_at: exp, show_pw: true }));
      }
      event(s.icon + ' 套用情境「' + s.name + '」：建立 ' + out.length + ' 個帳號', 'info', 'account');
      return { name: s.name, accounts: out, leader, readonly: s.readonly, private: s.private, shared: s.shared, expires_at: exp.slice(0, 16) };
    },
    account_active: (b) => { S.accounts.forEach((a) => { if ((b.unames || []).includes(a.uname)) a.active = b.on ? 1 : 0; }); save(); return {}; },
    account_delete: (b) => { S.accounts = S.accounts.filter((a) => !(b.unames || []).includes(a.uname)); save(); return {}; },
    helper_sites: async (b) => {
      const list = S.accounts.filter((a) => !b.unames || !b.unames.length || b.unames.includes(a.uname)).map((a) => ({ name: (a.name || a.uname) + '（資料助秘FTP伺服器）', protocol: 'ftp', host: '請改成伺服器電腦的 IP', port: S.opts.ftp_port, user: a.uname, password: a.pw_hint || '', path: '/' }));
      const p = await global.Platform.saveText(JSON.stringify(list, null, 2), '小柯FTP助手站台.json', 'application/json');
      return { n: list.length, path: '已下載「' + p + '」' };
    },
    files: (b, q) => {
      const p = norm(q.path);
      if (!FS.has(p) || !FS.get(p).dir) throw new Error('找不到資料夾 ' + p);
      const items = [...FS.entries()].filter(([k]) => k !== '/' && parent(k) === p).map(([k, v]) => ({ name: base(k), dir: v.dir, size: v.size, mtime: (v.mtime || '').slice(0, 16),
        tag: p === '/' && v.dir ? (S.opts.readonly_dirs.includes(base(k)) ? 'readonly' : S.opts.private_dirs.includes(base(k)) ? 'private' : '') : '' }))
        .sort((a, c) => (c.dir - a.dir) || a.name.localeCompare(c.name, 'zh-Hant'));
      return { path: p, abs: 'web:' + p, items, root: ROOT_LABEL };
    },
    file_op: async (b) => {
      if (b.op === 'mkdir') { const n = String(b.name || '').trim(); if (!n || /[\\/:*?"<>|]/.test(n)) throw new Error('資料夾名稱不合法'); await mkdirs(join(b.path, n)); return {}; }
      if (b.op === 'delete') { let f = 0; for (const p of b.paths || []) f += await remove(p); audit('file_delete', (b.paths || []).join('、')); return { freed: f }; }
      if (b.op === 'dir_rule') {
        const n = base(b.path);
        S.opts.readonly_dirs = S.opts.readonly_dirs.filter((x) => x !== n); S.opts.private_dirs = S.opts.private_dirs.filter((x) => x !== n);
        if (b.rule === 'readonly') S.opts.readonly_dirs.push(n); if (b.rule === 'private') S.opts.private_dirs.push(n);
        save(); return {};
      }
      if (b.op === 'rename') {
        const from = norm(b.path), to = join(parent(from), b.name);
        if (FS.has(to)) throw new Error('已經有同名的檔案或資料夾');
        for (const k of under(from)) {
          const nk = to + k.slice(from.length), v = await idbDo(() => store('readonly').get(k));
          FS.set(nk, FS.get(k)); FS.delete(k);
          await idbDo(() => store('readwrite').put(v, nk)); await idbDo(() => store('readwrite').delete(k));
        }
        return {};
      }
      throw new Error('不支援的動作');
    },
    import_preview: (b) => {
      const all = [];
      for (const k of b.sources || []) { const l = listSource(k); if (!l) throw new Error('「' + k + '」已經不在（重新整理網頁後要重選）'); all.push(...l); }
      return { n: all.length, size: all.reduce((a, x) => a + x.file.size, 0), sample: all.slice(0, 20).map((x) => x.rel) };
    },
    import_create: (b) => { if (S.opts.emergency) throw new Error('緊急控管中，暫停匯入'); const imp = createImport(b); return { id: imp.id, mark: imp.mark, total: imp.total }; },
    imports: () => S.imports.slice().reverse(),
    import_get: (b, q) => {
      const imp = findImport(q.id); if (!imp) throw new Error('找不到匯入標記「' + q.id + '」');
      return Object.assign({}, imp, { items: S.items.filter((x) => x.import_id === imp.id) });
    },
    import_control: (b) => {
      const imp = findImport(b.id); if (!imp) throw new Error('找不到匯入標記「' + b.id + '」');
      const a = b.action;
      if (a === 'pause') { imp.status = 'paused'; imp.message = '已暫停'; }
      else if (a === 'resume' || a === 'next') { imp.status = 'scheduled'; imp.run_at = null; imp.message = a === 'next' ? '下一步' : '繼續'; }
      else if (a === 'run_now') { imp.run_at = null; imp.message = '立即執行'; }
      else if (a === 'retry') {
        S.items.filter((x) => x.import_id === imp.id && ['failed', 'waiting'].includes(x.status)).forEach((x) => { x.status = 'pending'; imp.bad_n = Math.max(0, imp.bad_n - 1); });
        imp.options._retry = 0; imp.status = 'scheduled'; imp.run_at = null; imp.ended_at = null; imp.message = '重試';
      } else if (a === 'cancel') {
        S.items.filter((x) => x.import_id === imp.id && ['pending', 'waiting'].includes(x.status)).forEach((x) => { x.status = 'cancelled'; });
        imp.status = 'cancelled'; imp.ended_at = now(); imp.message = '已用匯入標記取消（admin）';
        event('🚫 ' + imp.mark + ' 已用匯入標記取消', 'warn', 'import');
      }
      save();
      return { message: imp.message };
    },
    import_delete: (b) => { S.imports = S.imports.filter((x) => x.id !== b.id); S.items = S.items.filter((x) => x.import_id !== b.id); save(); return {}; },
    scan_logs: (b, q) => S.scan_logs.filter((r) => !q.decision || r.decision === q.decision).slice(-300).reverse(),
    scan_status: () => ({ engines: { defender: false, kicom: false, builtin: true, platform: 'web' }, policy: { scan_uploads: S.opts.scan_uploads, scan_before_import: S.opts.scan_before_import, scan_after_import: S.opts.scan_after_import, block_suspicious: S.opts.block_suspicious, engines: S.opts.engines },
      quarantine: S.quarantine.slice().reverse(), pending: S.scan_logs.filter((r) => r.decision === 'pending').length }),
    scan_policy: (b) => { for (const k of ['scan_uploads', 'scan_before_import', 'scan_after_import', 'block_suspicious', 'engines']) if (k in b) S.opts[k] = b[k]; save(); return {}; },
    scan_decide: async (b) => {
      const out = [];
      for (const lid of b.ids || [b.id]) {
        const r = S.scan_logs.find((x) => x.id === lid); if (!r) continue;
        const q = S.quarantine.find((x) => x.key === r.hold);
        if (b.action === 'delete') { if (q) { S.quarantine.splice(S.quarantine.indexOf(q), 1); await idbDo(() => store('readwrite').delete('\u0000' + q.key)); } r.decision = 'deleted'; out.push({ id: lid, message: base(r.target) + ' 已永久刪除' }); }
        else if (b.action === 'keep') {
          if (q) { const v = await idbDo(() => store('readonly').get('\u0000' + q.key)); if (v) await putFile(uniqueName(norm(q.original)), v.blob); S.quarantine.splice(S.quarantine.indexOf(q), 1); await idbDo(() => store('readwrite').delete('\u0000' + q.key)); }
          r.decision = 'kept'; out.push({ id: lid, message: base(r.target) + ' 已放回分享區（誤判）' });
        } else { r.decision = 'quarantined'; out.push({ id: lid, message: base(r.target) + ' 留在隔離區' }); }
      }
      save();
      return out;
    },
    quarantine_act: async (b) => {
      for (const qid of b.ids || []) {
        const q = S.quarantine.find((x) => x.id === qid); if (!q) continue;
        if (b.action === 'restore') { const v = await idbDo(() => store('readonly').get('\u0000' + q.key)); if (v) await putFile(uniqueName(norm(q.original)), v.blob); }
        S.quarantine.splice(S.quarantine.indexOf(q), 1); await idbDo(() => store('readwrite').delete('\u0000' + q.key));
        S.scan_logs.filter((r) => r.hold === q.key && ['pending', 'quarantined'].includes(r.decision)).forEach((r) => { r.decision = b.action === 'restore' ? 'kept' : 'deleted'; });
      }
      save(); return {};
    },
    scan_manual: async (b) => {
      const list = [];
      if (b.share) { for (const [k, v] of FS) if (!v.dir) list.push({ name: k, get: () => getBlob(k) }); }
      else for (const k of b.paths || []) for (const x of (listSource(k) || [])) list.push({ name: x.rel, get: async () => x.file });
      const threats = [], warnings = [];
      for (const x of list) { const blob = await x.get(); if (!blob) continue; const r = await scanBlob(x.name, blob); threats.push(...r.threats); warnings.push(...r.warnings); }
      const st = threats.length ? 'infected' : warnings.length ? 'suspicious' : 'clean';
      scanLog({ phase: 'manual', target: b.share ? '整個分享區' : (b.paths || []).join('、'), status: st, threat_list: threats, warning_list: warnings });
      return { status: st, files: list.length, threats, warnings, results: [{ engine: '內建規則', message: '檢查 ' + list.length + ' 個檔案' }] };
    },
    kicom_update: () => { throw new Error('線上版只有內建規則，KicomAV 與 Defender 請用電腦版'); },
    space: async (b, q) => {
      await refreshEst();
      const w = q.what || 'status';
      if (w === 'status') return Object.assign(space(), { hist: [] });
      const files = [...FS.entries()].filter(([, v]) => !v.dir).map(([k, v]) => ({ path: k, size: v.size, mtime: (v.mtime || '').slice(0, 16) }));
      if (w === 'largest') return files.sort((a, c) => c.size - a.size).slice(0, 100);
      if (w === 'oldest') return files.sort((a, c) => a.mtime.localeCompare(c.mtime)).slice(0, 100);
      if (w === 'types') { const m = {}; files.forEach((f) => { const k = (f.path.match(/\.([^./]+)$/) || [, '（沒有副檔名）'])[1].toLowerCase(); m[k] = m[k] || { kind: k, n: 0, size: 0 }; m[k].n++; m[k].size += f.size; }); return Object.values(m).sort((a, c) => c.size - a.size); }
      if (w === 'accounts') return S.accounts.map((a) => ({ uname: a.uname, name: a.name, grp: a.grp, quota_mb: a.quota_mb, used: files.filter((f) => f.path.split('/').includes(a.uname)).reduce((s, f) => s + f.size, 0) }));
      const top = {}; files.forEach((f) => { const n = f.path.split('/')[1]; const isFile = f.path.split('/').length === 2; top[n] = top[n] || { name: n, n: 0, size: 0, file: isFile }; top[n].n++; top[n].size += f.size; });
      return Object.values(top).sort((a, c) => c.size - a.size);
    },
    space_act: async (b) => {
      if (b.action === 'emergency') { Object.assign(S.opts, { emergency: !!b.on, emergency_auto: false, emergency_reason: b.on ? (b.reason || '管理者手動啟動') : '' }); event(b.on ? '🚨 緊急控管已啟動：' + S.opts.emergency_reason : '緊急控管已解除', b.on ? 'error' : 'info', 'space'); save(); return {}; }
      if (b.action === 'settings') { for (const k of ['disk_warn_pct', 'disk_emergency_pct', 'min_free_mb', 'auto_emergency']) if (k in b) S.opts[k] = b[k]; save(); return {}; }
      if (b.action === 'clean_staging') return { freed: 0 };
      if (b.action === 'delete') { let f = 0; for (const p of b.paths || []) f += await remove(p); return { freed: f }; }
      if (b.action === 'move') throw new Error('線上版不能搬到別的磁碟，請先下載再刪除');
      throw new Error('不支援的動作');
    },
    company: (b) => { if (b.options) { Object.assign(S.opts, b.options); save(); } if ('name' in b) { S.company.name = b.name; save(); } return { name: S.company.name, out_dir: '', default_out: '下載資料夾', options: S.opts, share_root: ROOT_LABEL }; },
    shell_poll: () => [], shell_status: () => ({ installed: false, supported: false, helper: '', platform: 'web' }),
    firewall: () => ({ supported: false, exists: false, detail: '' }),
    update_check: () => ({ has_update: false }),
    helper_launch: () => { global.Platform.openUrl(HELPER_URL); return { launched: false, url: HELPER_URL }; },
    demo_make: demoMake, demo_clear: demoClear,
    users: () => [Object.assign({ active: 1, demo: 0, last_login: now() }, H.state().user, { is_admin: 1 })],
    audit: () => S.audit.slice().reverse(),
    native: () => null,
    save_file: () => { throw new Error('線上版請用瀏覽器下載'); },
    reset_all: async () => { await Promise.all([...FS.keys()].filter((k) => k !== '/').map((k) => remove(k))); S = DEF(); localStorage.removeItem(KEY); return {}; },
  };

  async function call(name, body, q) {
    await dbReady;
    const fn = H[name];
    if (!fn) throw new Error('線上版沒有這個功能（' + name + '），請用電腦版');
    return JSON.parse(JSON.stringify(await fn(body || {}, q || {}) ?? null));
  }

  async function download(abs) {
    const p = norm(String(abs || '').replace(/^web:/, ''));
    const v = FS.get(p);
    if (!v) return;
    if (v.dir) { global.UI.toast('線上版的檔案存在這台瀏覽器裡，請點檔案下載', 'ok'); return; }
    const blob = await getBlob(p);
    if (blob) { xfer({ account: 'admin', ip: '本機', via: 'web', op: 'download', path: p, size: blob.size, note: '從線上版下載' }); global.Platform.saveBlob(blob, base(p)); }
  }

  // 拖進視窗：檔案與資料夾變成匯入來源
  document.addEventListener('dragover', (e) => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) e.preventDefault(); });
  document.addEventListener('drop', async (e) => {
    if (!e.dataTransfer || !e.dataTransfer.files.length) return;
    e.preventDefault();
    const keys = await dropToSources(e.dataTransfer);
    if (keys.length && global.App && global.App.onDrop) global.App.onDrop(keys);
  });

  refreshEst();
  if (S.srv.on) startTicker();
  global.Local = { call, pick, download, scanBlob, ready: dbReady };
})(window);
