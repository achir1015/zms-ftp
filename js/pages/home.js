/* 首頁：伺服器大開關、連線網址＋QR Code、一鍵情境、小柯機器人FTP助手、今日統計、匯入排程摘要 */
(function (global) {
  'use strict';
  const { h } = global.UI;
  const P = global.Platform;
  const UI = global.UI;
  const F = global.F;

  async function qrBox(text, cap) {
    const box = h('div', {}, h('div', { class: 'qr' }), h('div', { class: 'qr-cap' }, cap));
    try { box.firstChild.innerHTML = await P.qr(text); } catch (e) { box.firstChild.textContent = 'QR 失敗'; }
    return box;
  }

  const Page = {
    async render(main) {
      this.main = main;
      const d = await P.get('dashboard');
      this.draw(d);
    },
    async draw(d) {
      const main = this.main;
      main.innerHTML = '';
      const on = d.ftp || d.web;
      if (d.emergency) {
        main.append(h('div', { class: 'banner emg' }, h('b', {}, '🚨 緊急控管中：暫停所有上傳與匯入'), h('span', { class: 'grow' }, d.emergency_reason),
          P.can('SPACE', 2) ? h('button', { onclick: () => global.App.go('space') }, '前往空間控管') : null));
      } else if (d.space && d.space.level === 'warn') {
        main.append(h('div', { class: 'banner warn' }, h('b', {}, '⚠ 磁碟空間偏少'), h('span', { class: 'grow' }, '已用 ' + d.space.disk.pct + '%，剩 ' + F.size(d.space.disk.free)),
          h('button', { onclick: () => global.App.go('space') }, '整理空間')));
      }
      if (d.pending_threats) {
        main.append(h('div', { class: 'banner emg' }, h('b', {}, '🛡️ 有 ' + d.pending_threats + ' 個檔案發現病毒，等你決定是否刪除'), h('span', { class: 'grow' }),
          h('button', { class: 'primary', onclick: async () => global.App.threatDialog(await P.get('scan_logs', { decision: 'pending' })) }, '現在處理')));
      }
      const pbtn = h('button', { class: 'power-btn' + (on ? ' on' : ''), id: 'powerBtn', disabled: !P.can('SRV', 2), onclick: () => this.toggle(on) },
        h('span', { class: 'ic' }, '⏻'), on ? '運作中' : '啟動');
      const addrs = d.addresses || [];
      const ip = addrs[0] || '127.0.0.1';
      const webUrl = 'http://' + ip + ':' + d.web_port + '/';
      const ftpUrl = 'ftp://' + ip + ':' + d.ftp_port + '/';
      const addr = h('div', { class: 'addr grow' },
        h('div', {}, h('span', { class: 'lbl' }, 'FTP 位址'), d.ftp ? h('b', {}, ftpUrl) : h('span', { class: 'muted' }, '（未啟動）' + (d.error ? '　' + d.error : ''))),
        h('div', {}, h('span', { class: 'lbl' }, '網頁分享'), d.web ? h('b', {}, webUrl) : h('span', { class: 'muted' }, '（未啟動）' + (d.web_error ? '　' + d.web_error : ''))),
        addrs.length > 1 ? h('div', {}, h('span', { class: 'lbl' }, '其他網路'), addrs.slice(1).join('、')) : null,
        h('div', {}, h('span', { class: 'lbl' }, '分享區'), d.share_root),
        h('div', {}, h('span', { class: 'lbl' }, '開機時間'), on ? F.dur(d.since) : '—', h('span', { class: 'lbl', style: { marginLeft: '18px' } }, '連線中'), String(d.conns), ' 人'));
      const qrs = h('div', { class: 'row-flex', style: { gap: '14px' } });
      if (on) {
        if (d.web) qrs.append(await qrBox(webUrl, '手機掃描打開網頁分享'));
        if (d.ftp) qrs.append(await qrBox(ftpUrl, 'FTP 位址（小柯FTP助手）'));
      }
      const kp = (n, t, cls) => h('div', { class: 'kpi ' + (cls || '') }, h('b', {}, n), h('small', {}, t));
      const t = d.today || {};
      main.append(
        h('div', { class: 'card' }, h('h2', {}, '📡 伺服器'),
          h('div', { class: 'power' }, pbtn, addr, qrs),
          h('div', { class: 'acts' },
            h('button', { onclick: () => global.App.go('monitor') }, '📡 打開觀測視窗'),
            P.desktop ? h('button', { onclick: () => P.api('native', { what: 'mini_monitor' }).catch((e) => UI.toast(e.message, 'err')) }, '🪟 觀測小視窗（最上層）') : null,
            h('button', { onclick: () => navigator.clipboard.writeText(d.web ? webUrl : ftpUrl).then(() => UI.toast('已複製網址', 'ok')) }, '📋 複製網址'),
            P.can('SRV', 2) ? h('button', { onclick: () => this.firewall() }, '🧱 防火牆設定') : null),
          h('p', { class: 'hint small' }, '同一個網域（同一台 Wi-Fi 分享器、手機熱點或教室網路）的電腦和手機都能連：電腦用「小柯機器人FTP助手」或檔案總管輸入 FTP 位址；手機用瀏覽器開網頁分享網址（或掃 QR Code）。第一次使用如果別台連不進來，按「防火牆設定」。')),
        h('div', { class: 'mon-top' },
          kp(d.conns, '目前連線'), kp(d.accounts, '啟用中的 FTP 帳號'), kp(t.up_n || 0, '今天上傳檔案', 'up'), kp(t.down_n || 0, '今天下載檔案', 'down'),
          kp(F.size(t.up_b || 0), '今天上傳量', 'up'), kp(F.size(t.down_b || 0), '今天下載量', 'down'), kp(d.space ? d.space.disk.pct + '%' : '—', '磁碟已用')),
        P.can('ACC', 2) ? h('div', { class: 'card', id: 'scenCard' }, h('h2', {}, '⚡ 一鍵情境（臨時快速架設）'),
          h('p', { class: 'hint' }, '選一個情境，自動建立資料夾規則、老師／領隊帳號和成員帳號（密碼是 4 位數字，到期自動失效），還能列印帳號卡發給大家。'),
          h('div', { class: 'scen' }, Object.entries((P.state || {}).scenarios || {}).map(([k, s]) => h('button', { onclick: () => global.App.go('accounts', { scenario: k }) },
            h('span', { class: 'ic' }, s.icon), h('b', {}, s.name), h('small', {}, s.desc), h('small', {}, '預設 ' + s.count + ' 個帳號，' + s.hours + ' 小時後到期'))))) : null,
        global.App.helperBox(),
        d.imports && d.imports.length ? h('div', { class: 'card', style: { marginTop: '14px' } }, h('div', { class: 'row-flex' }, h('h2', { class: 'grow', style: { margin: 0 } }, '📥 進行中的匯入排程'), h('button', { onclick: () => global.App.go('imports') }, '前往匯入排程')),
          h('table', { class: 'grid' }, h('tr', {}, h('th', {}, '匯入標記'), h('th', {}, '名稱'), h('th', {}, '狀態'), h('th', {}, '進度'), h('th', {}, '排定時間'), h('th', {}, '訊息')),
            d.imports.map((r) => h('tr', {}, h('td', {}, h('span', { class: 'mark' }, r.mark)), h('td', {}, r.name), h('td', {}, F.pill(r.status)),
              h('td', {}, r.done_n + ' / ' + r.total + (r.bad_n ? '（' + r.bad_n + ' 有問題）' : '')), h('td', {}, r.run_at || '立即'), h('td', { class: 'small' }, r.message || ''))))) : null);
      this.on = on;
    },
    async toggle(on) {
      const b = document.getElementById('powerBtn');
      b.disabled = true;
      try {
        if (on) {
          if (!(await UI.confirm('停止伺服器？目前連線的人會被中斷。', '停止伺服器'))) { b.disabled = false; return; }
          await P.api('srv_stop');
          UI.toast('伺服器已停止', 'ok');
        } else {
          const r = await P.api('srv_start', {});
          if (r.errors && r.errors.length) UI.alert(r.errors.join('\n'), '有部分沒有啟動');
          else UI.toast('伺服器已啟動', 'ok');
        }
      } catch (e) { UI.toast(e.message, 'err'); }
      this.draw(await P.get('dashboard'));
    },
    async firewall() {
      let st = { supported: false };
      try { st = await P.get('firewall'); } catch (e) { /* 略過 */ }
      if (P.local) { UI.alert('線上版是在瀏覽器裡模擬，不需要設定防火牆。安裝電腦版後，再用這個按鈕讓區網的電腦和手機連得進來。', '🧱 防火牆'); return; }
      if (!st.supported) {
        UI.alert('Mac：第一次有別台電腦或手機連進來時，macOS 會問「是否允許接受連入連線」，請按「允許」。\n如果打開了「系統設定 → 網路 → 防火牆」並設成「阻擋所有連入連線」，請改成允許本程式。', '🧱 防火牆');
        return;
      }
      const pub = h('input', { type: 'checkbox' });
      UI.dialog({ title: '🧱 Windows 防火牆', width: '560px', body: h('div', {},
        h('p', {}, st.exists ? '✅ 已經有「資料助秘FTP伺服器」的防火牆規則。' : '還沒有防火牆規則，別台電腦、手機可能連不進來。'),
        h('p', { class: 'hint small' }, '按「允許連線」會跳出 Windows 的系統管理員確認，請按「是」。會開放 FTP、被動模式和網頁分享的連接埠，只對「私人」和「網域」網路。'),
        h('label', { class: 'small' }, pub, ' 也允許「公用網路」（在遊覽車、營隊用手機熱點時，Windows 常把熱點當成公用網路）')),
      buttons: [{ text: '關閉' }, { text: '允許連線', cls: 'primary', onclick: async () => {
        UI.toast('請在 Windows 跳出的視窗按「是」', 'ok');
        try { const r = await P.api('firewall', { add: true, public: pub.checked }); UI.toast(r.exists ? '防火牆規則已建立' : '沒有建立成功', r.exists ? 'ok' : 'err'); } catch (e) { UI.toast(e.message, 'err'); return false; }
      } }] });
    },
    onStatus(d) {
      const on = d.ftp || d.web;
      if (on !== this.on && this.main && this.main.isConnected) this.draw(d);
    },
  };

  global.App.register('home', Page);
})(window);
