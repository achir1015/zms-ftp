/* 多台伺服器：同一個網域的資料助秘FTP伺服器總表、瓶頸分析、配對碼、多視窗觀測、空間不足轉移、搬移工作。
 * 目前這台一律標「📍 目前伺服器」，其他台標「🖧」。 */
(function (global) {
  'use strict';
  const { h } = global.UI;
  const P = global.Platform;
  const UI = global.UI;
  const F = global.F;

  const KIND = { space: '💽 空間', source: '🔌 來源', import: '📥 匯入', scan: '🛡️ 掃毒', conns: '👥 連線', offline: '📴 離線' };
  const JOB = { running: '進行中', done: '完成', partial: '部分完成', failed: '失敗', cancel: '取消中', cancelled: '已取消' };
  const IT = { sending: '傳送中', scanning: '對方掃毒中', moved: '已搬移', copied: '已複製', infected: '對方發現病毒', failed: '失敗' };

  const Page = {
    sel: new Set(),
    async render(main) {
      this.main = main;
      this.topDrawn = false; this.codeShown = '';
      this.top = h('div');
      this.tips = h('div');
      this.grid = h('div', { class: 'srv-grid' });
      this.jobs = h('div');
      this.side = h('div', { class: 'side-mon' });
      main.append(h('div', { class: 'row-flex', style: { marginBottom: '10px' } },
        h('h2', { class: 'grow', style: { margin: 0 } }, '🖧 多台伺服器（同一個網域）'),
        P.desktop ? h('button', { class: 'primary', onclick: () => this.openWindows() }, '🪟 開勾選的觀測視窗') : null,
        h('button', { onclick: () => this.sideBySide() }, '▦ 並排觀測勾選的'),
        P.can('SRV', 2) ? h('button', { onclick: () => this.pairByIp() }, '🔗 用位址配對') : null),
        h('p', { class: 'hint small' }, '同一台 Wi-Fi 分享器、熱點或教室網路裡開著本程式的電腦會自動出現在這裡。要觀測別台、把匯入轉過去、把檔案搬過去，要先輸入對方畫面上的六碼。'),
        this.top, this.tips, this.grid, this.side, this.jobs);
      await this.load();
      this.timer = setInterval(() => this.load(), 3000);
    },
    leave() { clearInterval(this.timer); },
    async load() {
      if (!this.main.isConnected) return this.leave();
      let d;
      try { d = await P.get('cluster'); } catch (e) { this.grid.replaceChildren(h('p', { class: 'err-msg' }, e.message)); return; }
      this.d = d;
      const can = P.can('SRV', 2);
      if (!this.topDrawn || this.codeShown !== d.code.code) { this.drawTop(d, can); this.codeShown = d.code.code; }
      else if (this.leftEl) this.leftEl.textContent = d.code.mode === 'random' ? '（' + Math.max(0, Math.ceil(d.code.left / 60)) + ' 分鐘後自動換一組；被用過也會換）' : '';
      this.drawTips(d, can);
      this.drawGrid(d, can);
      this.drawJobs(d.jobs || []);
    },
    drawTop(d, can) {
      this.topDrawn = true;
      const me = d.rows.find((r) => r.me) || {};
      const name = h('input', { value: d.my_name, style: { width: '180px' }, disabled: !can });
      const auto = h('input', { type: 'checkbox', checked: d.redirect_auto, disabled: !can });
      const to = h('select', { disabled: !can }, h('option', { value: '' }, '自動（剩餘空間最多的已配對伺服器）'),
        d.rows.filter((r) => !r.me && r.paired).map((r) => h('option', { value: r.id, selected: r.id === d.redirect_to }, r.name + '（' + (r.ip || '') + '）')));
      const save = async () => { try { await P.api('peer_settings', { server_name: name.value, redirect_auto: auto.checked, redirect_to: to.value }); UI.toast('已儲存', 'ok'); this.topDrawn = false; this.load(); } catch (e) { UI.toast(e.message, 'err'); } };
      const fixed = d.code.mode === 'fixed';
      this.leftEl = h('small', { class: 'muted' }, fixed ? '' : '（' + Math.max(0, Math.ceil(d.code.left / 60)) + ' 分鐘後自動換一組；被用過也會換）');
      this.top.replaceChildren(h('div', { class: 'grid2' },
        h('div', { class: 'card me-card' },
          h('div', { class: 'row-flex' }, h('span', { class: 'srv-tag me big' }, '📍 目前伺服器'), h('b', { class: 'grow', style: { fontSize: '18px' } }, d.my_name)),
          h('p', { class: 'small' }, '位址 ', h('b', { class: 'mono' }, (me.ip || '') + ':' + d.peer_port), '（伺服器之間連線用）', d.error ? h('span', { class: 'err-msg' }, '　' + d.error) : null),
          h('label', {}, '在網路上顯示的名稱 ', name),
          h('label', { class: 'small' }, auto, ' 這台空間不足（緊急控管）時，自動把上傳與匯入轉到其他已配對的伺服器，並同步 FTP 帳號'),
          h('label', {}, '轉到 ', to),
          can ? h('div', { class: 'acts' }, h('button', { class: 'primary', onclick: save }, '儲存')) : null),
        h('div', { class: 'card' },
          h('h3', { style: { marginTop: 0 } }, '🔢 這台的配對碼'),
          h('div', { class: 'pair-code' }, d.code.code.split('').map((c) => h('span', {}, c))),
          h('p', { class: 'small' }, fixed ? '固定六碼：別台輸入這組數字就能配對、搬檔案過來。' : '隨機六碼：', this.leftEl),
          h('p', { class: 'hint small' }, '別台要觀測這台、把匯入轉過來、把檔案搬過來時，請他們輸入這組數字（碼不會在網路上傳送，錯 5 次會鎖 10 分鐘）。'),
          can ? h('div', { class: 'acts' },
            !fixed ? h('button', { onclick: async () => { await P.api('peer_code', { refresh: true }); this.topDrawn = false; this.load(); } }, '🔄 換一組') : null,
            h('button', { onclick: () => this.setCode(d) }, fixed ? '改用隨機六碼／修改固定碼' : '改用固定六碼')) : null)));
    },
    setCode(d) {
      const mode = h('select', {}, h('option', { value: 'random', selected: d.code.mode === 'random' }, '隨機六碼（用過就換、10 分鐘自動換，比較安全）'),
        h('option', { value: 'fixed', selected: d.code.mode === 'fixed' }, '固定六碼（同一組碼一直有效，方便經常搬移）'));
      const fx = h('input', { maxlength: 6, inputmode: 'numeric', placeholder: '6 位數字', value: d.code.mode === 'fixed' ? d.code.code : '', class: 'mono' });
      UI.dialog({ title: '🔢 配對碼', width: '480px', body: h('div', { class: 'form' }, h('label', {}, '方式', mode), h('label', {}, '固定六碼', fx)),
        buttons: [{ text: '取消' }, { text: '儲存', cls: 'primary', onclick: async () => {
          try { await P.api('peer_code', { mode: mode.value, fixed: fx.value.trim() }); this.topDrawn = false; this.load(); } catch (e) { UI.toast(e.message, 'err'); return false; }
        } }] });
    },
    drawTips(d, can) {
      if (!d.tips.length) {
        this.tips.replaceChildren(h('div', { class: 'card ok-card' }, '✅ 瓶頸分析：' + (d.rows.length > 1 ? '目前各台都正常。' : '目前只有這一台。網路裡有其他台開著本程式時，會自動出現並一起分析。')));
        return;
      }
      this.tips.replaceChildren(h('div', { class: 'card tip-card' }, h('h3', { style: { marginTop: 0 } }, '🔎 瓶頸分析（越上面越需要先處理）'),
        h('ol', { class: 'tips' }, d.tips.map((t) => {
          const mine = d.rows.find((r) => r.id === t.id && r.me);
          return h('li', { class: t.score >= 90 ? 'bad' : t.score >= 60 ? 'warn' : '' }, mine ? h('span', { class: 'srv-tag me' }, '📍 目前伺服器') : h('span', { class: 'srv-tag other' }, '🖧'), ' ', t.text, ' ',
            mine && can && t.action === 'forward' ? [h('button', { class: 'small primary', onclick: () => this.forwardAll(t.to, t.to_name) }, '↪ 把匯入轉到「' + t.to_name + '」'),
              h('button', { class: 'small', onclick: () => global.App.go('space') }, '📦 挑檔案搬過去')] : null,
            !mine ? h('button', { class: 'small', onclick: () => this.observe(d.rows.find((r) => r.id === t.id)) }, '觀測') : null);
        }))));
    },
    drawGrid(d, can) {
      const rows = d.rows.slice().sort((a, b) => (b.me - a.me) || (b.score - a.score));
      this.grid.replaceChildren(...rows.map((r) => {
        const cb = h('input', { type: 'checkbox', checked: this.sel.has(r.id), onchange: (e) => (e.target.checked ? this.sel.add(r.id) : this.sel.delete(r.id)) });
        const pct = Math.round(r.pct || 0);
        const imp = r.imp || {};
        const level = !r.online ? 'off' : r.emergency ? 'emg' : r.score >= 60 ? 'warn' : 'ok';
        return h('div', { class: 'srv-card ' + level + (r.me ? ' me' : '') },
          h('div', { class: 'row-flex' }, cb, r.me ? h('span', { class: 'srv-tag me' }, '📍 目前伺服器') : h('span', { class: 'srv-tag other' }, '🖧 ' + (r.paired ? '已配對' : '未配對')),
            h('b', { class: 'grow' }, r.name || '（未命名）'), h('i', { class: 'dot ' + (level === 'ok' ? 'ok' : level === 'off' ? '' : 'warn') })),
          h('div', { class: 'small muted' }, (r.ip || '') + (r.ver ? '・v' + r.ver : '') + (r.online ? '' : '・📴 沒有回應'),
            r.online ? '・FTP ' + (r.ftp ? '🟢' : '⚪') + ' 網頁 ' + (r.web ? '🟢' : '⚪') : ''),
          r.online && r.total ? h('div', { class: 'gauge-line' }, h('div', { class: 'prog-bar' + (pct >= 95 ? ' err' : pct >= (r.warn_pct || 85) ? ' warn' : '') }, h('i', { style: { width: pct + '%' } })),
            h('small', {}, '已用 ' + pct + '%・剩 ' + F.size(r.free || 0))) : null,
          r.online ? h('div', { class: 'srv-kpis' },
            h('span', {}, '👥 ' + (r.conns || 0) + '/' + (r.max_cons || 60)),
            h('span', {}, '⬆ ' + F.speed(r.up || 0)), h('span', {}, '⬇ ' + F.speed(r.down || 0)),
            h('span', {}, '📥 ' + ((imp.running || 0) + (imp.scheduled || 0)) + ' 批' + (imp.waiting ? '・等來源 ' + imp.waiting : '') + (imp.paused ? '・暫停 ' + imp.paused : '') + (r.imp_left ? '・剩 ' + r.imp_left + ' 檔' : '')),
            h('span', {}, '🛡️ 掃毒佇列 ' + (r.scan_q || 0))) : null,
          r.redirect ? h('div', { class: 'small warn-text' }, '↪ 上傳與匯入已轉到「' + r.redirect.name + '」') : null,
          r.issues.length ? h('div', { class: 'issues' }, r.issues.map((x) => h('span', { class: 'issue' + (x.score >= 90 ? ' bad' : '') }, (KIND[x.kind] || '') + ' ' + x.text))) : h('div', { class: 'small ok-text' }, '✔ 沒有瓶頸'),
          h('div', { class: 'acts' },
            r.me ? h('button', { class: 'small', onclick: () => global.App.go('monitor') }, '📡 觀測') : [
              !r.paired && r.online && can ? h('button', { class: 'small primary', onclick: () => this.pair(r) }, '🔗 輸入六碼配對') : null,
              r.paired ? h('button', { class: 'small', onclick: () => this.observe(r) }, '📡 觀測') : null,
              r.paired && P.desktop ? h('button', { class: 'small', onclick: () => P.api('native', { what: 'mini_monitor', peer: r.id, name: r.name }) }, '🪟 視窗') : null,
              r.online && P.can('FILE', 2) ? h('button', { class: 'small', onclick: () => global.App.moveDialog([], r.id) }, '📦 搬檔案過去') : null,
              r.paired && can ? h('button', { class: 'small ghost', onclick: async () => { if (await UI.confirm('取消和「' + r.name + '」的配對？', '取消配對')) { await P.api('peer_unpair', { id: r.id }); this.topDrawn = false; this.load(); } } }, '取消配對') : null]));
      }));
    },
    drawJobs(jobs) {
      if (!jobs.length) { this.jobs.replaceChildren(); return; }
      this.jobs.replaceChildren(h('div', { class: 'card' }, h('h3', { style: { marginTop: 0 } }, '📦 搬移到其他伺服器'),
        jobs.map((j) => h('div', { class: 'job' },
          h('div', { class: 'row-flex' }, h('b', { class: 'grow' }, (j.mode === 'move' ? '搬移' : '複製') + ' → 「' + j.peer_name + '」　' + j.started),
            F.pill ? F.pill(j.status === 'running' ? 'running' : j.status === 'done' ? 'done' : j.status === 'partial' ? 'partial' : j.status) : JOB[j.status],
            j.status === 'running' ? h('button', { class: 'small', onclick: () => P.api('peer_jobs', { cancel: j.id }) }, '取消') : null),
          h('div', { class: 'prog-bar thin' + (j.bad ? ' err' : '') }, h('i', { style: { width: F.pct(j.done + j.bad, j.total) + '%' } })),
          h('div', { class: 'small' }, j.done + ' / ' + j.total + ' 個・傳送 ' + F.size(j.sent) + '／' + F.size(j.bytes) + '・空出 ' + F.size(j.freed) + '　' + j.message),
          h('details', {}, h('summary', { class: 'small' }, '逐檔結果'), h('table', { class: 'grid small' }, j.items.slice(-60).map((it) => h('tr', { class: ['infected', 'failed'].includes(it.status) ? 'bad' : '' },
            h('td', {}, it.path), h('td', { class: 'num' }, F.size(it.size)), h('td', {}, IT[it.status] || it.status), h('td', {}, it.note)))))))));
    },
    async pair(r) {
      const code = await UI.prompt('請輸入「' + r.name + '」畫面上（多台伺服器頁）的 6 位數配對碼', '', '🔗 配對');
      if (!code) return;
      try { const x = await P.api('peer_pair', { id: r.id, code }); UI.toast('已和「' + x.name + '」配對', 'ok'); this.topDrawn = false; this.load(); } catch (e) { UI.toast(e.message, 'err'); }
    },
    pairByIp() {
      const ip = h('input', { placeholder: '例如 192.168.1.23' }), port = h('input', { value: '8022', style: { width: '90px' } }), code = h('input', { maxlength: 6, placeholder: '6 位數', class: 'mono' });
      UI.dialog({ title: '🔗 用位址配對', width: '460px', body: h('div', { class: 'form' },
        h('p', { class: 'hint small' }, '沒有自動出現的伺服器（例如在不同網段，或路由器擋了廣播），可以直接輸入它的位址。'),
        h('div', { class: 'row-flex' }, h('label', { class: 'grow' }, 'IP 位址', ip), h('label', {}, '連接埠', port)), h('label', {}, '對方的六碼', code)),
      buttons: [{ text: '取消' }, { text: '配對', cls: 'primary', onclick: async () => {
        try { const x = await P.api('peer_pair', { ip: ip.value.trim(), port: +port.value, code: code.value.trim() }); UI.toast('已和「' + x.name + '」配對', 'ok'); this.topDrawn = false; this.load(); } catch (e) { UI.toast(e.message, 'err'); return false; }
      } }] });
    },
    observe(r) {
      if (!r) return;
      if (!r.paired) return this.pair(r);
      global.App.go('monitor', { peer: r.id, name: r.name });
    },
    openWindows() {
      const list = this.pickedRows();
      if (!list.length) return UI.toast('請先勾選要觀測的伺服器', 'err');
      for (const r of list) P.api('native', { what: 'mini_monitor', peer: r.me ? '' : r.id, name: r.name }).catch((e) => UI.toast(e.message, 'err'));
    },
    pickedRows() {
      const rows = (this.d && this.d.rows) || [];
      const list = rows.filter((r) => this.sel.has(r.id));
      const bad = list.filter((r) => !r.me && !r.paired);
      if (bad.length) UI.toast('「' + bad.map((r) => r.name).join('、') + '」還沒配對，請先輸入六碼', 'err');
      return list.filter((r) => r.me || r.paired);
    },
    sideBySide() {
      const list = this.pickedRows();
      if (!list.length) { this.side.replaceChildren(); return UI.toast('請先勾選要並排觀測的伺服器', 'err'); }
      const base = location.pathname + '?k=' + encodeURIComponent(P.key) + '&mini=1';
      this.side.replaceChildren(h('div', { class: 'card' }, h('div', { class: 'row-flex' }, h('h3', { class: 'grow', style: { margin: 0 } }, '▦ 並排觀測（' + list.length + ' 台）'),
        h('button', { class: 'small', onclick: () => this.side.replaceChildren() }, '關閉並排')),
        h('div', { class: 'side-grid', style: { gridTemplateColumns: 'repeat(' + Math.min(list.length, 3) + ', 1fr)' } },
          list.map((r) => h('div', { class: 'side-cell' }, h('div', { class: 'side-title' }, r.me ? '📍 目前伺服器：' + r.name : '🖧 ' + r.name),
            h('iframe', { src: base + (r.me ? '' : '&peer=' + encodeURIComponent(r.id)) + '#monitor', title: r.name }))))));
      this.side.scrollIntoView({ behavior: 'smooth' });
    },
    async forwardAll(to, toName) {
      const rows = (await P.get('imports')).filter((r) => !['done', 'cancelled'].includes(r.status));
      if (!rows.length) return UI.toast('目前沒有進行中或暫停的匯入', 'ok');
      if (!(await UI.confirm('把 ' + rows.length + ' 批還沒完成的匯入轉到「' + toName + '」？（還沒匯入的檔案會掃毒後送過去）', '轉移匯入點'))) return;
      for (const r of rows) await P.api('import_forward', { import: r.id, id: to }).catch((e) => UI.toast(r.mark + '：' + e.message, 'err'));
      UI.toast('已轉移到「' + toName + '」', 'ok');
    },
  };

  /** 共用：把分享區的檔案或資料夾搬／複製到其他伺服器（每次都要輸入對方六碼驗證）。 */
  global.App.moveDialog = async function (paths, preId) {
    let d;
    try { d = await P.get('cluster'); } catch (e) { return UI.toast(e.message, 'err'); }
    const others = d.rows.filter((r) => !r.me && r.online);
    if (!others.length) return UI.alert('同一個網域裡還沒找到其他「資料助秘FTP伺服器」。請在另一台電腦開啟本程式（並按首頁的「防火牆設定」），或到「多台伺服器」用位址配對。', '📦 搬到其他伺服器');
    const src = [...(paths || [])];
    const srcBox = h('div', { class: 'srclist' });
    const drawSrc = () => srcBox.replaceChildren(...(src.length ? src.map((s, i) => h('div', { class: 'srcitem' }, h('span', {}, '📄'), h('div', { class: 'grow' }, s), h('button', { class: 'small', onclick: () => { src.splice(i, 1); drawSrc(); } }, '移除')))
      : [h('p', { class: 'muted small' }, '還沒選擇。可以在「分享區」勾選後按「搬到其他伺服器」，或在下面輸入分享區裡的路徑。')]));
    drawSrc();
    const add = h('input', { placeholder: '分享區裡的路徑，例如 /大家的照片（按 Enter 加入）' });
    add.onkeydown = (e) => { if (e.key === 'Enter' && add.value.trim()) { src.push(add.value.trim()); add.value = ''; drawSrc(); } };
    const to = h('select', {}, others.map((r) => h('option', { value: r.id, selected: r.id === preId }, r.name + '（' + r.ip + '・剩 ' + F.size(r.free || 0) + (r.emergency ? '・緊急控管中' : '') + '）')));
    const code = h('input', { maxlength: 6, inputmode: 'numeric', placeholder: '對方畫面上的 6 位數', class: 'mono', style: { fontSize: '20px', letterSpacing: '6px', width: '180px' } });
    const mode = h('select', {}, h('option', { value: 'move' }, '搬移：對方掃毒確認收到後，刪除這台的檔案（空出空間）'), h('option', { value: 'copy' }, '複製：兩台都保留'));
    const dest = h('input', { placeholder: '空白＝放在對方分享區的相同位置' });
    UI.dialog({ title: '📦 搬到其他伺服器', width: '640px', body: h('div', { class: 'form' },
      h('b', {}, '要搬的檔案或資料夾'), srcBox, add,
      h('label', {}, '搬到', to), h('label', {}, '對方的六碼（隨機或固定）', code),
      h('p', { class: 'hint small' }, '六碼在對方的「🖧 多台伺服器」頁上。每次搬移都要重新驗證；碼不會在網路上傳送，錯 5 次對方會鎖 10 分鐘。'),
      h('label', {}, '方式', mode), h('label', {}, '放到對方的資料夾', dest),
      h('p', { class: 'hint small' }, '檔案會先在對方的暫存區掃毒，沒問題才放進對方的分享區；對方確認收到之前，這台的檔案不會被刪除。')),
    buttons: [{ text: '取消' }, { text: '驗證並開始', cls: 'primary', onclick: async () => {
      if (!src.length) { UI.toast('請先選擇要搬的檔案或資料夾', 'err'); return false; }
      try {
        const r = await P.api('peer_move', { id: to.value, code: code.value.trim(), paths: src, mode: mode.value, dest: dest.value.trim() });
        UI.toast('驗證成功，開始' + (mode.value === 'move' ? '搬移' : '複製') + ' ' + r.total + ' 個檔案到「' + r.peer_name + '」', 'ok');
        global.App.go('cluster');
      } catch (e) { UI.toast(e.message, 'err'); return false; }
    } }] });
  };

  global.App.register('cluster', Page);
})(window);
