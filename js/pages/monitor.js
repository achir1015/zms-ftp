/* 觀測視窗：目前連線（正在傳哪個檔、速度）、即時速度圖、伺服器事件、最近傳輸、掃毒佇列。
 * 也是「觀測小視窗」（?mini=1，一直在最上層）的內容。 */
(function (global) {
  'use strict';
  const { h } = global.UI;
  const P = global.Platform;
  const UI = global.UI;
  const F = global.F;

  const URLPEER = new URLSearchParams(location.search).get('peer') || '';

  const Page = {
    async render(main, arg) {
      this.main = main;
      this.peer = URLPEER || (arg && arg.peer) || '';
      this.peerName = (arg && arg.name) || '';
      this.sinceEv = 0; this.sinceX = 0;
      this.kpis = h('div', { class: 'mon-top' });
      this.cv = h('canvas', { class: 'speed-chart', width: 900, height: 170 });
      this.connBox = h('div');
      this.evBox = h('div', { class: 'evlist' });
      this.xBody = h('tbody');
      this.scanNote = h('div', { class: 'hint small' });
      const mini = global.App.mini;
      this.simBtn = h('button', { class: 'full-only', onclick: () => this.simulate() }, '🧪 模擬連線');
      main.append(
        h('div', { class: 'row-flex', style: { marginBottom: '10px' } },
          this.titleEl = h('h2', { class: 'grow', style: { margin: 0 } }, this.peer ? '🖧 ' + (this.peerName || '其他伺服器') : (mini ? '📡 FTP 觀測' : '📡 觀測視窗')),
          this.peer ? h('span', { class: 'srv-tag other' }, '🖧 其他伺服器（唯讀觀測）') : h('span', { class: 'srv-tag me' }, '📍 目前伺服器'),
          !mini && P.desktop ? h('button', { onclick: () => P.api('native', { what: 'mini_monitor', peer: this.peer, name: this.peerName }) }, '🪟 觀測小視窗') : null,
          !mini && this.peer ? h('button', { onclick: () => global.App.go('cluster') }, '↩ 回多台伺服器') : null,
          !mini && !this.peer && P.can('SRV', 2) ? this.simBtn : null),
        this.kpis,
        h('div', { class: 'card' }, h('h3', { style: { marginTop: 0 } }, '即時速度（最近 2 分鐘）'), this.cv,
          h('div', { class: 'legend' }, h('span', {}, h('i', { style: { background: '#60a5fa' } }), '上傳'), h('span', {}, h('i', { style: { background: '#2dd4bf' } }), '下載'),
            h('span', {}, h('i', { style: { background: '#fbbf24' } }), '連線數'))),
        h('div', { class: mini ? '' : 'grid2' },
          h('div', { class: 'card' }, h('h3', { style: { marginTop: 0 } }, '👥 目前連線'), this.connBox),
          h('div', { class: 'card' }, h('h3', { style: { marginTop: 0 } }, '📰 伺服器事件'), this.scanNote, this.evBox)),
        h('div', { class: 'card full-only' }, h('div', { class: 'row-flex' }, h('h3', { class: 'grow', style: { margin: 0 } }, '最近傳輸'),
          h('button', { class: 'small', onclick: () => this.exportCsv() }, '匯出 CSV')),
          h('div', { class: 'table-wrap', style: { maxHeight: '420px', overflow: 'auto', marginTop: '8px' } },
            h('table', { class: 'grid small' }, h('thead', {}, h('tr', {}, ['時間', '帳號', '位址', '方式', '動作', '檔案', '大小', '秒數', '結果', '說明'].map((x) => h('th', {}, x)))), this.xBody))));
      await this.tick();
      this.timer = setInterval(() => this.tick(), 1500);
    },
    leave() { clearInterval(this.timer); },
    async tick() {
      if (!this.main.isConnected) return this.leave();
      let d;
      try {
        d = this.peer ? await P.get('peer_monitor', { id: this.peer, since_event: this.sinceEv, since_xfer: this.sinceX })
          : await P.get('monitor', { since_event: this.sinceEv, since_xfer: this.sinceX });
      } catch (e) {
        if (this.peer) this.kpis.replaceChildren(h('div', { class: 'kpi', style: { gridColumn: '1/-1' } }, h('b', {}, '⚠ 連不到'), h('small', {}, e.message)));
        return;
      }
      if (this.peer && d.peer && d.peer.name && !this.peerName) { this.peerName = d.peer.name; this.titleEl.textContent = '🖧 ' + d.peer.name; document.title = '觀測：' + d.peer.name; }
      const st = d.status;
      const last = d.speed[d.speed.length - 1] || [0, 0, 0, 0];
      const kp = (n, t, cls) => h('div', { class: 'kpi ' + (cls || '') }, h('b', {}, n), h('small', {}, t));
      this.kpis.replaceChildren(
        kp(st.emergency ? '🚨 緊急' : (st.ftp || st.web) ? '🟢 運作中' : '⚪ 停止', st.emergency ? st.emergency_reason.slice(0, 30) : 'FTP ' + (st.ftp ? st.ftp_port : '關') + '・網頁 ' + (st.web ? st.web_port : '關')),
        kp(d.conns.length, '目前連線'), kp(F.speed(last[1]), '上傳速度', 'up'), kp(F.speed(last[2]), '下載速度', 'down'),
        kp(F.size(d.today.up_b || 0), '今天上傳（' + (d.today.up_n || 0) + ' 個）', 'up'), kp(F.size(d.today.down_b || 0), '今天下載（' + (d.today.down_n || 0) + ' 個）', 'down'),
        kp(d.scanning, '等待掃毒'), kp(d.today.bad || 0, '擋下的威脅'));
      this.chart(d.speed);
      this.conns(d.conns);
      this.scanNote.textContent = d.scan_note ? '🛡️ ' + d.scan_note : '';
      if (d.events.length) {
        this.sinceEv = Math.max(this.sinceEv, ...d.events.map((e) => e.id));
        d.events.slice().reverse().forEach((e) => this.evBox.prepend(h('div', { class: 'ev ' + e.level }, h('time', {}, e.at.slice(11)), h('span', {}, e.message))));
        while (this.evBox.children.length > 200) this.evBox.lastChild.remove();
      }
      if (d.transfers.length) {
        const first = this.sinceX === 0;
        this.sinceX = Math.max(this.sinceX, ...d.transfers.map((e) => e.id));
        d.transfers.slice().reverse().forEach((x) => {
          const tr = h('tr', { class: 'xfrow ' + x.status + (first ? '' : ' new-row') },
            h('td', {}, x.at.slice(5)), h('td', {}, x.account || '—'), h('td', {}, x.ip), h('td', {}, x.via === 'web' ? '網頁' : x.via === 'ftp' ? 'FTP' : x.via),
            h('td', {}, F.OPS[x.op] || x.op), h('td', { title: x.path }, F.base(x.path)), h('td', { class: 'num' }, x.size ? F.size(x.size) : ''),
            h('td', { class: 'num' }, x.secs ? x.secs.toFixed(1) : ''), h('td', {}, F.pill(x.status)), h('td', { class: 'small' }, x.note));
          this.xBody.prepend(tr);
        });
        while (this.xBody.children.length > 300) this.xBody.lastChild.remove();
      }
      this.simBtn.textContent = (global.App.status && global.App.status.sim) ? '⏹ 停止模擬' : '🧪 模擬連線';
    },
    conns(list) {
      if (!list.length) { this.connBox.replaceChildren(h('p', { class: 'muted' }, '目前沒有人連線。')); return; }
      this.connBox.replaceChildren(...list.map((c) => h('div', { class: 'conn' },
        h('div', { class: 'av' + (c.via === 'web' ? ' web' : '') }, c.via === 'web' ? '📱' : '💻'),
        h('div', {}, h('b', {}, c.name || c.user || '（尚未登入）'), ' ', h('small', {}, (c.user ? c.user + '・' : '') + c.ip + '・' + (c.via === 'web' ? '網頁' : 'FTP') + '・' + F.dur(c.since)),
          c.xfer ? h('div', { class: 'xfer' + (c.xfer.op === 'download' ? ' dn' : '') }, (c.xfer.op === 'download' ? '⬇ ' : '⬆ ') + F.base(c.xfer.path) + '　' + F.size(c.xfer.bytes) + '　' + F.speed(c.xfer.speed))
            : h('div', { class: 'small muted' }, c.cwd ? '在 ' + c.cwd : '閒置')),
        P.can('SRV', 2) && !global.App.mini && !this.peer ? h('button', { class: 'small', onclick: async () => {
          if (!(await UI.confirm('中斷「' + (c.name || c.user || c.ip) + '」的連線？', '中斷連線'))) return;
          await P.api('kick', { id: c.id }); UI.toast('已中斷', 'ok');
        } }, '中斷') : h('span'))));
    },
    chart(hist) {
      const cv = this.cv;
      const W = cv.clientWidth || 900, H = 170;
      if (cv.width !== W) cv.width = W;
      const g = cv.getContext('2d');
      g.clearRect(0, 0, W, H);
      const n = 120;
      const data = hist.slice(-n);
      const max = Math.max(64 * 1024, ...data.map((x) => Math.max(x[1], x[2])));
      const maxC = Math.max(4, ...data.map((x) => x[3]));
      g.strokeStyle = 'rgba(148,163,184,.15)'; g.lineWidth = 1;
      for (let i = 1; i < 4; i++) { g.beginPath(); g.moveTo(0, (H * i) / 4); g.lineTo(W, (H * i) / 4); g.stroke(); }
      g.fillStyle = '#94a3b8'; g.font = '12px Consolas'; g.fillText(F.speed(max), 6, 14);
      const X = (i) => W - (data.length - 1 - i) * (W / (n - 1));
      const line = (k, color, m, fill) => {
        g.beginPath();
        data.forEach((x, i) => { const y = H - 4 - (x[k] / m) * (H - 22); if (i) g.lineTo(X(i), y); else g.moveTo(X(i), y); });
        g.strokeStyle = color; g.lineWidth = 2; g.stroke();
        if (fill && data.length) { g.lineTo(X(data.length - 1), H); g.lineTo(X(0), H); g.closePath(); g.fillStyle = fill; g.fill(); }
      };
      line(1, '#60a5fa', max, 'rgba(96,165,250,.15)');
      line(2, '#2dd4bf', max, 'rgba(45,212,191,.12)');
      line(3, '#fbbf24', maxC);
    },
    async simulate() {
      const running = global.App.status && global.App.status.sim;
      if (running) { await P.api('demo_simulate', { stop: true }); UI.toast('模擬會在目前的傳輸結束後停止', 'ok'); return; }
      const min = h('select', {}, [1, 2, 5, 10].map((m) => h('option', { value: m, selected: m === 2 }, m + ' 分鐘')));
      const virus = h('input', { type: 'checkbox', checked: true });
      UI.dialog({ title: '🧪 模擬連線', body: h('div', { class: 'form' },
        h('p', { class: 'hint' }, '用「虛擬範例」的學生帳號（student01～05）在這台電腦上模擬 FTP 與網頁分享的登入、上傳、下載，觀測視窗會即時出現動態。伺服器要先啟動、先建立虛擬範例。'),
        h('label', {}, '模擬多久', min), h('label', { class: 'small' }, virus, ' 中間讓 student03 上傳一個測試病毒檔（EICAR，無害），看掃毒攔截與詢問刪除')),
      buttons: [{ text: '取消' }, { text: '開始模擬', cls: 'primary', onclick: async () => {
        try { await P.api('demo_simulate', { minutes: +min.value, virus: virus.checked }); UI.toast('模擬開始', 'ok'); } catch (e) { UI.toast(e.message, 'err'); return false; }
      } }] });
    },
    async exportCsv() {
      const rows = await P.get('transfers', { limit: 5000 });
      const csv = ['時間,帳號,位址,方式,動作,檔案,大小,秒數,結果,說明'].concat(rows.map((x) => [x.at, x.account, x.ip, x.via, x.op, x.path, x.size, x.secs, x.status, x.note]
        .map((v) => '"' + String(v ?? '').replace(/"/g, '""') + '"').join(','))).join('\r\n');
      P.saveText(csv, '傳輸紀錄-' + new Date().toISOString().slice(0, 10) + '.csv');
    },
  };

  global.App.register('monitor', Page);
})(window);
