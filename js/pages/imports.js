/* 匯入排程：預先排定把很多檔案匯入分享區。每一批有「匯入標記」，可以用標記查詢、取消、暫停、逐步執行；
 * 每個檔案三個步驟：檢查來源 → 匯入前掃毒 → 複製 → 匯入後掃毒，逐步顯示結果。 */
(function (global) {
  'use strict';
  const { h } = global.UI;
  const P = global.Platform;
  const UI = global.UI;
  const F = global.F;

  const ACT = { forward: '↪ 轉到其他伺服器', cancel: '取消安排', pause: '暫停', resume: '繼續', next: '下一步', retry: '重試失敗的', run_now: '立刻執行' };

  const Page = {
    async render(main, arg) {
      this.main = main;
      this.cur = null;
      this.list = h('div');
      this.detail = h('div');
      const key = h('input', { placeholder: '輸入匯入標記，例如 IMP-20261210-001', style: { width: '300px' } });
      const findBtn = async () => { try { const r = await P.get('import_get', { id: key.value.trim() }); this.open(r.id); } catch (e) { UI.toast(e.message, 'err'); } };
      key.addEventListener('keydown', (e) => { if (e.key === 'Enter') findBtn(); });
      main.append(
        h('div', { class: 'card' }, h('div', { class: 'row-flex' }, h('h2', { class: 'grow', style: { margin: 0 } }, '📥 匯入排程'),
          key, h('button', { onclick: findBtn }, '🔍 用標記查詢'),
          P.can('IMP', 2) ? h('button', { class: 'primary', onclick: () => this.create() }, '＋ 新增匯入') : null),
          h('p', { class: 'hint small' }, '把電腦、隨身碟或網路磁碟上的檔案排定時間匯入分享區。每一批會得到一個「匯入標記」：遠方傳來的檔案訊息不見了、來源消失，或想改變主意時，都可以用匯入標記取消這一批安排，或打開逐步查看每個檔案的執行結果。也可以從檔案總管按右鍵「資料助秘FTP伺服器 → 匯入」。')),
        h('div', { class: 'grid2', style: { alignItems: 'start' } }, this.list, this.detail));
      await this.load();
      if (arg && arg.sources && arg.sources.length) this.create(arg.sources, arg.schedule, arg.target);
      else if (arg && arg.target !== undefined && P.can('IMP', 2)) this.create([], false, arg.target);
      this.timer = setInterval(() => this.refresh(), 2000);
    },
    leave() { clearInterval(this.timer); },
    async refresh() {
      if (!this.main.isConnected) return this.leave();
      if (document.querySelector('.dlg-back')) return;
      await this.load(true);
      if (this.cur) this.open(this.cur, true);
    },
    async load() {
      const rows = await P.get('imports');
      this.rows = rows;
      if (!rows.length) { this.list.replaceChildren(h('div', { class: 'card' }, h('p', { class: 'muted' }, '還沒有匯入排程。可以到「系統 → 虛擬範例」建立兩個示範的匯入排程。'))); return; }
      this.list.replaceChildren(...rows.map((r) => h('div', { class: 'imp-card' + (r.id === this.cur ? ' sel' : ''), onclick: () => this.open(r.id) },
        h('div', { class: 'row-flex' }, h('span', { class: 'mark' }, r.mark), h('b', { class: 'grow' }, r.name), F.pill(r.status)),
        h('div', { class: 'prog-bar thin' + (r.bad_n ? ' err' : '') }, h('i', { style: { width: F.pct(r.done_n + r.bad_n, r.total) + '%' } })),
        h('div', { class: 'small muted' }, (r.done_n + ' / ' + r.total + ' 個完成') + (r.bad_n ? '・' + r.bad_n + ' 個有問題' : '') + '・' + F.size(r.bytes) + '・' + (r.run_at ? '排定 ' + r.run_at.slice(5, 16) : '立即') + '・→ /' + (r.target || '')),
        r.message ? h('div', { class: 'small' }, r.message) : null)));
    },
    async open(id, quiet) {
      this.cur = id;
      let r;
      try { r = await P.get('import_get', { id }); } catch (e) { this.detail.replaceChildren(); return; }
      if (!quiet) UI.$$('.imp-card', this.list).forEach((c, i) => c.classList.toggle('sel', this.rows[i] && this.rows[i].id === id));
      const can = P.can('IMP', 2);
      const acts = [];
      const st = r.status;
      if (['scheduled', 'running', 'waiting'].includes(st)) acts.push('pause');
      if (['paused', 'waiting'].includes(st)) acts.push('resume');
      if (st === 'paused' && r.options.step) acts.push('next');
      if (st === 'scheduled' && r.run_at) acts.push('run_now');
      if (['partial', 'failed', 'waiting'].includes(st)) acts.push('retry');
      if (!['done', 'cancelled'].includes(st) && P.desktop) acts.push('forward');
      if (!['done', 'cancelled'].includes(st)) acts.push('cancel');
      const stepNames = ['檢查來源', '匯入前掃毒', '複製', '匯入後掃毒'];
      const tb = h('tbody');
      for (const it of r.items) {
        const done = {};
        it.steps.forEach((s) => { done[s.step] = s; });
        tb.append(h('tr', { class: ['blocked', 'infected', 'failed'].includes(it.status) ? 'bad' : it.status === 'done' ? 'ok' : '' },
          h('td', { title: it.src }, it.rel), h('td', { class: 'num' }, F.size(it.size)), h('td', {}, F.pill(it.status)),
          h('td', {}, h('div', { class: 'steps-line' }, stepNames.map((n) => h('span', { class: done[n] ? (done[n].ok ? 'ok' : 'bad') : '', title: done[n] ? done[n].t + ' ' + done[n].msg : '還沒執行' }, (done[n] ? (done[n].ok ? '✔ ' : '✘ ') : '') + n)))),
          h('td', { class: 'small' }, it.steps.length ? it.steps[it.steps.length - 1].msg : '')));
      }
      const o = r.options;
      this.detail.replaceChildren(h('div', { class: 'card' },
        h('div', { class: 'row-flex' }, h('span', { class: 'mark' }, r.mark), h('h3', { class: 'grow', style: { margin: 0 } }, r.name), F.pill(st)),
        h('p', { class: 'small' }, r.message || ''),
        h('div', { class: 'small muted' }, '來源：', r.sources.join('；')),
        h('div', { class: 'small muted' }, '匯入到：/' + (r.target || ''), '　建立：' + r.created_at.slice(5, 16) + '（' + r.uid + '）', r.started_at ? '　開始：' + r.started_at.slice(5, 16) : '', r.ended_at ? '　結束：' + r.ended_at.slice(5, 16) : ''),
        h('div', { class: 'small muted' }, '設定：', [o.pre_scan ? '匯入前掃毒' : '不做匯入前掃毒', o.post_scan ? '匯入後掃毒' : '不做匯入後掃毒',
          { rename: '同名自動改名', skip: '同名略過', overwrite: '同名覆蓋' }[o.conflict] || '', o.step ? '逐步模式（每個檔案完成後暫停）' : ''].filter(Boolean).join('、')),
        can && acts.length ? h('div', { class: 'acts' }, acts.map((a) => h('button', { class: a === 'next' ? 'primary' : a === 'cancel' ? 'danger' : '', onclick: () => this.act(r, a) }, ACT[a]))) : null,
        can && ['done', 'cancelled', 'failed', 'partial'].includes(st) ? h('div', { class: 'acts' }, h('button', { class: 'small', onclick: async () => {
          if (!(await UI.confirm('刪除這筆匯入紀錄？（已匯入的檔案不會刪除）', '刪除紀錄'))) return; await P.api('import_delete', { id: r.id }); this.cur = null; this.detail.replaceChildren(); this.load();
        } }, '刪除這筆紀錄')) : null,
        h('h3', {}, '逐步查看每個檔案（' + r.items.length + '）'),
        h('div', { class: 'table-wrap', style: { maxHeight: '520px', overflow: 'auto' } }, h('table', { class: 'grid small' },
          h('thead', {}, h('tr', {}, ['檔案', '大小', '狀態', '步驟', '最後結果'].map((x) => h('th', {}, x)))), tb))));
    },
    async act(r, a) {
      if (a === 'forward') return this.forward(r);
      if (a === 'cancel' && !(await UI.confirm('用匯入標記 ' + r.mark + ' 取消這一批？還沒匯入的檔案不會匯入（已經匯入的保留）。', '取消安排'))) return;
      try { const x = await P.api('import_control', { id: r.mark, action: a }); UI.toast(r.mark + '：' + (x.message || ACT[a]), 'ok'); } catch (e) { UI.toast(e.message, 'err'); }
      await this.load(); this.open(r.id);
    },
    create(sources, schedule, target) {
      const src = [...(sources || [])];
      const srcBox = h('div', { class: 'srclist' });
      const info = h('div', { class: 'hint small' });
      const drawSrc = async () => {
        srcBox.replaceChildren(...src.map((s, i) => h('div', { class: 'srcitem' }, /^(📄|📁)/.test(s) ? null : h('span', {}, '📄'), h('div', { class: 'grow' }, s), h('button', { class: 'small', onclick: () => { src.splice(i, 1); drawSrc(); } }, '移除'))));
        if (!src.length) { info.textContent = '還沒選擇來源。'; return; }
        try { const p = await P.api('import_preview', { sources: src }); info.textContent = '共 ' + p.n + ' 個檔案，' + F.size(p.size) + (p.n > p.sample.length ? '（只列出前幾個）' : '') + '：' + p.sample.slice(0, 8).join('、'); } catch (e) { info.textContent = e.message; }
      };
      const name = h('input', { placeholder: '例如 第三週講義（空白自動命名）' });
      const tgt = h('input', { value: (target || '').replace(/^\//, ''), placeholder: '分享區裡的資料夾，例如 講義/第三週（空白＝分享區最上層）' });
      const when = h('select', {}, h('option', { value: 'now' }, '立即執行'), h('option', { value: 'at', selected: !!schedule }, '排定時間'));
      const at = h('input', { type: 'datetime-local', value: new Date(Date.now() + 3600e3 - new Date().getTimezoneOffset() * 60e3).toISOString().slice(0, 16) });
      const atWrap = h('label', { class: schedule ? '' : 'hide' }, '執行時間', at);
      when.onchange = () => atWrap.classList.toggle('hide', when.value !== 'at');
      const pre = h('input', { type: 'checkbox', checked: true }), post = h('input', { type: 'checkbox', checked: true }), step = h('input', { type: 'checkbox' });
      const conflict = h('select', {}, h('option', { value: 'rename' }, '同名自動改名（保留兩個）'), h('option', { value: 'skip' }, '同名略過'), h('option', { value: 'overwrite' }, '同名覆蓋'));
      drawSrc();
      UI.dialog({ title: '📥 新增匯入排程', width: '700px', body: h('div', { class: 'form' },
        h('div', { class: 'row-flex' }, h('b', { class: 'grow' }, '來源'),
          h('button', { class: 'small', onclick: async () => { const r = await P.pickFiles('any', true); r.forEach((x) => src.includes(x) || src.push(x)); drawSrc(); } }, '＋ 檔案'),
          h('button', { class: 'small', onclick: async () => { const r = await P.pickFolder(); if (r && !src.includes(r)) { src.push(r); drawSrc(); } } }, '＋ 資料夾')),
        srcBox, info,
        P.local ? h('p', { class: 'hint small' }, '線上版：來源是這台電腦上選的檔案或資料夾（也可以直接拖進視窗）。重新整理網頁後瀏覽器會忘記選過的檔案，排定的匯入會顯示「等待來源」，請重選。') : h('p', { class: 'hint small' }, '來源可以是網路磁碟（例如 \\\\NAS\\共用）或隨身碟。執行時找不到來源（網路斷了、隨身碟拔掉），會顯示「等待來源」並每分鐘再試，一小時後還找不到才標成失敗。'),
        h('label', {}, '名稱', name), h('label', {}, '匯入到', tgt),
        h('div', { class: 'row-flex' }, h('label', {}, '什麼時候', when), atWrap),
        h('label', {}, '同名檔案', conflict),
        h('label', { class: 'small' }, pre, ' 匯入前偵測病毒與木馬（有問題的檔案不匯入）'),
        h('label', { class: 'small' }, post, ' 匯入後再偵測一次（有問題先隔離，並詢問是否刪除）'),
        h('label', { class: 'small' }, step, ' 逐步模式：每個檔案做完就暫停，按「下一步」才繼續（適合先看看結果）')),
      buttons: [{ text: '取消' }, { text: '建立匯入排程', cls: 'primary', onclick: async () => {
        try {
          const r = await P.api('import_create', { sources: src, target: tgt.value, name: name.value, run_at: when.value === 'at' ? at.value : null,
            options: { pre_scan: pre.checked, post_scan: post.checked, conflict: conflict.value, step: step.checked } });
          UI.alert('匯入標記：' + r.mark + '\n共 ' + r.total + ' 個檔案。\n\n之後可以用這個標記查詢進度或取消安排。', '✅ 已建立匯入排程');
          await this.load(); this.open(r.id);
        } catch (e) { UI.toast(e.message, 'err'); return false; }
      } }] });
    },
    async forward(r) {
      let d;
      try { d = await P.get('cluster'); } catch (e) { return UI.toast(e.message, 'err'); }
      const list = d.rows.filter((x) => !x.me && x.paired && x.online);
      if (!list.length) return UI.alert('還沒有已配對、在線上的其他伺服器。請到「🖧 多台伺服器」輸入對方的六碼配對。', '↪ 轉到其他伺服器');
      const to = h('select', {}, list.map((x) => h('option', { value: x.id }, x.name + '（' + x.ip + '・剩 ' + F.size(x.free || 0) + (x.emergency ? '・緊急控管中' : '') + '）')));
      UI.dialog({ title: '↪ 把匯入點轉到其他伺服器', width: '520px', body: h('div', { class: 'form' },
        h('p', {}, r.mark + '「' + r.name + '」還沒匯入的檔案，會在這台做匯入前掃毒後，送到另一台（由那一台掃毒後放進它的分享區，路徑相同）。'),
        h('label', {}, '轉到', to)),
      buttons: [{ text: '取消' }, { text: '轉移', cls: 'primary', onclick: async () => {
        try { const x = await P.api('import_forward', { import: r.id, id: to.value }); UI.toast(x.mark + ' 已轉到「' + x.to + '」', 'ok'); await this.load(); this.open(r.id); } catch (e) { UI.toast(e.message, 'err'); return false; }
      } }] });
    },
    onDrop(paths) { this.create(paths); },
  };

  global.App.register('imports', Page);
})(window);
