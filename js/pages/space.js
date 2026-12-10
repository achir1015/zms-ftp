/* 空間控管：磁碟用量儀表、警戒線與自動緊急控管、手動緊急控管、找出大檔案／舊檔案／大資料夾／各帳號用量，刪除或搬到別的磁碟。 */
(function (global) {
  'use strict';
  const { h } = global.UI;
  const P = global.Platform;
  const UI = global.UI;
  const F = global.F;

  const Page = {
    async render(main) {
      this.main = main;
      this.top = h('div');
      this.tool = h('div');
      main.append(this.top, this.tool);
      await this.load();
      this.view('folders');
      this.timer = setInterval(() => { if (!document.querySelector('.dlg-back')) this.load(); }, 5000);
    },
    leave() { clearInterval(this.timer); },
    async load() {
      if (!this.main.isConnected) return this.leave();
      const s = await P.get('space', { what: 'status' });
      const can = P.can('SPACE', 2);
      const d = s.disk;
      const g = h('div', { class: 'gauge ' + (s.level === 'emergency' ? 'emg' : s.level === 'warn' ? 'warn' : '') }, h('i', { style: { width: d.pct + '%' } }),
        h('span', { class: 'mk', style: { left: s.warn_pct + '%' }, title: '警戒線' }), h('span', { class: 'mk', style: { left: s.emergency_pct + '%', background: '#b91c1c' }, title: '緊急線' }));
      const warn = h('input', { type: 'number', min: 50, max: 99, value: s.warn_pct, style: { width: '80px' } });
      const emg = h('input', { type: 'number', min: 50, max: 100, value: s.emergency_pct, style: { width: '80px' } });
      const minf = h('input', { type: 'number', min: 0, value: s.min_free_mb, style: { width: '100px' } });
      const auto = h('input', { type: 'checkbox', checked: s.auto });
      this.top.replaceChildren(
        s.emergency ? h('div', { class: 'banner emg' }, h('b', {}, '🚨 緊急控管中'), h('span', { class: 'grow' }, s.reason + '。所有上傳與匯入暫停，下載照常。'),
          can ? h('button', { class: 'primary', onclick: () => this.emg(false) }, '解除緊急控管') : null) : null,
        h('div', { class: 'card' }, h('h2', {}, '💽 磁碟空間'),
          h('div', { class: 'row-flex' }, h('b', { style: { fontSize: '28px' } }, d.pct + '%'), h('span', { class: 'grow' }, '已用 ' + F.size(d.used) + ' / 共 ' + F.size(d.total) + '，剩 ' + F.size(d.free) + '（磁碟 ' + (d.drive || '') + '）'),
            can && !s.emergency ? h('button', { class: 'danger', onclick: () => this.emg(true) }, '🚨 啟動緊急控管') : null),
          g,
          h('div', { class: 'mon-top', style: { marginTop: '12px' } },
            h('div', { class: 'kpi' }, h('b', {}, F.size(s.folder)), h('small', {}, '分享區大小')),
            h('div', { class: 'kpi' }, h('b', {}, F.size(s.staging)), h('small', {}, '上傳暫存區（等待掃毒）')),
            h('div', { class: 'kpi' }, h('b', {}, F.size(s.quarantine)), h('small', {}, '隔離區'))),
          h('p', { class: 'hint small' }, '分享區：' + s.share_root)),
        h('div', { class: 'card' }, h('h2', {}, '⚙️ 自動控管'),
          h('div', { class: 'row-flex' }, h('label', {}, '警戒線 ', warn, ' %'), h('label', {}, '緊急線 ', emg, ' %'), h('label', {}, '至少保留 ', minf, ' MB'),
            h('label', { class: 'small' }, auto, ' 超過緊急線（或剩餘空間太少）自動啟動緊急控管，降回警戒線以下自動解除'),
            can ? h('button', { class: 'primary', onclick: async () => { await P.api('space_act', { action: 'settings', disk_warn_pct: +warn.value, disk_emergency_pct: +emg.value, min_free_mb: +minf.value, auto_emergency: auto.checked }); UI.toast('已儲存', 'ok'); this.load(); } }, '儲存') : null),
          h('p', { class: 'hint small' }, '緊急控管時：FTP 上傳回覆「空間不足」、網頁分享無法上傳、匯入排程暫停；已連線的人還是可以下載。整理出空間後再解除。')));
    },
    async emg(on) {
      let reason = '';
      if (on) { reason = await UI.prompt('原因（會顯示給管理者看）', '管理者手動啟動', '啟動緊急控管'); if (reason === null) return; }
      await P.api('space_act', { action: 'emergency', on, reason }); UI.toast(on ? '緊急控管已啟動' : '緊急控管已解除', 'ok'); this.load();
    },
    async view(k) {
      const tabs = [['folders', '大資料夾'], ['largest', '最大的檔案'], ['oldest', '最舊的檔案'], ['types', '檔案類型'], ['accounts', '各帳號用量']];
      const bar = h('div', { class: 'subtabs' }, tabs.map(([x, t]) => h('button', { class: x === k ? 'on' : '', onclick: () => this.view(x) }, t)));
      const body = h('div', {}, h('p', {}, h('span', { class: 'spin' }), ' 計算中…'));
      const can = P.can('SPACE', 2);
      this.tool.replaceChildren(h('div', { class: 'card' }, h('h2', {}, '🧹 整理空間'), bar, body,
        can ? h('div', { class: 'acts' }, h('button', { onclick: async () => { const r = await P.api('space_act', { action: 'clean_staging' }); UI.toast('清掉 ' + F.size(r.freed || 0) + ' 中斷的上傳暫存檔', 'ok'); this.load(); } }, '清除中斷的上傳暫存檔')) : null));
      const rows = await P.get('space', { what: k });
      const sel = new Set();
      const cb = (p) => h('input', { type: 'checkbox', onchange: (e) => (e.target.checked ? sel.add(p) : sel.delete(p)) });
      let table;
      if (k === 'folders') table = h('table', { class: 'grid' }, h('tr', {}, h('th', {}), h('th', {}, '名稱'), h('th', {}, '檔案數'), h('th', {}, '大小')), rows.map((r) => h('tr', {}, h('td', {}, cb('/' + r.name)), h('td', {}, (r.file ? '📄 ' : '📁 ') + r.name), h('td', { class: 'num' }, r.n), h('td', { class: 'num' }, F.size(r.size)))));
      else if (k === 'largest' || k === 'oldest') table = h('table', { class: 'grid' }, h('tr', {}, h('th', {}), h('th', {}, '檔案'), h('th', {}, '大小'), h('th', {}, '修改時間')), rows.map((r) => h('tr', {}, h('td', {}, cb(r.path)), h('td', {}, r.path), h('td', { class: 'num' }, F.size(r.size)), h('td', {}, r.mtime))));
      else if (k === 'types') table = h('table', { class: 'grid' }, h('tr', {}, h('th', {}, '類型'), h('th', {}, '檔案數'), h('th', {}, '大小')), rows.map((r) => h('tr', {}, h('td', {}, r.kind), h('td', { class: 'num' }, r.n), h('td', { class: 'num' }, F.size(r.size)))));
      else table = h('table', { class: 'grid' }, h('tr', {}, h('th', {}, '帳號'), h('th', {}, '名稱'), h('th', {}, '群組'), h('th', {}, '已用'), h('th', {}, '配額')), rows.map((r) => h('tr', { class: r.quota_mb && r.used > r.quota_mb * 1048576 ? 'bad' : '' }, h('td', {}, r.uname), h('td', {}, r.name), h('td', {}, r.grp), h('td', { class: 'num' }, F.size(r.used)), h('td', { class: 'num' }, r.quota_mb ? r.quota_mb + ' MB' : '不限'))));
      const acts = can && ['folders', 'largest', 'oldest'].includes(k) ? h('div', { class: 'acts' },
        h('button', { class: 'danger', onclick: async () => { if (!sel.size) return UI.toast('請先勾選', 'err'); if (!(await UI.confirm('刪除勾選的 ' + sel.size + ' 項？', '刪除'))) return; const r = await P.api('space_act', { action: 'delete', paths: [...sel] }); UI.toast('釋放 ' + F.size(r.freed || 0), 'ok'); this.load(); this.view(k); } }, '🗑 刪除勾選'),
        P.desktop ? h('button', { class: 'primary', onclick: () => { if (!sel.size) return UI.toast('請先勾選', 'err'); global.App.moveDialog([...sel]); } }, '🖧 搬到其他伺服器（六碼驗證）') : null,
        h('button', { onclick: async () => { if (!sel.size) return UI.toast('請先勾選', 'err'); const dest = await P.pickFolder(); if (!dest) return; try { const r = await P.api('space_act', { action: 'move', paths: [...sel], dest }); UI.toast('已搬走，釋放 ' + F.size(r.freed || 0), 'ok'); } catch (e) { UI.toast(e.message, 'err'); } this.load(); this.view(k); } }, '📦 搬到別的磁碟')) : null;
      body.replaceChildren(rows.length ? h('div', { class: 'table-wrap', style: { maxHeight: '460px', overflow: 'auto' } }, table) : h('p', { class: 'muted' }, '沒有資料。'), acts || '');
    },
  };

  global.App.register('space', Page);
})(window);
