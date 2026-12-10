/* FTP 帳號：給別人連線用的帳號（和登入管理程式的使用者分開）。
 * 新增／修改、批次建立、一鍵情境、啟用停用、列印帳號卡、匯出給小柯機器人FTP助手的站台檔、匿名訪客。 */
(function (global) {
  'use strict';
  const { h } = global.UI;
  const P = global.Platform;
  const UI = global.UI;
  const F = global.F;

  const PERM_DESC = { read: '只能下載', upload: '上傳＋下載（不能刪別人的）', dropbox: '只能上傳（看不到別人的檔）', full: '完整（含刪除、改名）' };

  const Page = {
    async render(main, arg) {
      this.main = main;
      this.grp = '';
      this.sel = new Set();
      this.box = h('div');
      main.append(this.box);
      await this.load();
      if (arg && arg.scenario) this.scenario(arg.scenario);
    },
    async load() {
      const d = await P.get('accounts', { grp: this.grp });
      this.data = d;
      const can = P.can('ACC', 2);
      const now = new Date();
      const grpSel = h('select', { onchange: (e) => { this.grp = e.target.value; this.load(); } },
        h('option', { value: '' }, '全部群組'), d.groups.map((g) => h('option', { value: g, selected: g === this.grp }, g)));
      const all = h('input', { type: 'checkbox', onchange: (e) => { d.rows.forEach((r) => (e.target.checked ? this.sel.add(r.uname) : this.sel.delete(r.uname))); this.load(); } });
      const tb = h('tbody');
      for (const r of d.rows) {
        const exp = r.expires_at ? new Date(r.expires_at.replace(' ', 'T')) : null;
        const expired = exp && exp < now;
        const cb = h('input', { type: 'checkbox', checked: this.sel.has(r.uname), onchange: (e) => (e.target.checked ? this.sel.add(r.uname) : this.sel.delete(r.uname)) });
        tb.append(h('tr', { class: (r.demo ? 'demo ' : '') + (!r.active || expired ? 'bad' : '') },
          h('td', {}, cb), h('td', {}, h('b', {}, r.uname), r.leader ? h('span', { class: 'pill run', style: { marginLeft: '6px' } }, '老師／領隊') : null),
          h('td', {}, r.name), h('td', { class: 'mono' }, r.pw_hint || h('span', { class: 'muted' }, '（不顯示）')),
          h('td', {}, d.perms[r.perm] || r.perm), h('td', {}, r.grp), h('td', { class: 'num' }, r.quota_mb ? r.quota_mb + ' MB' : '不限'),
          h('td', {}, r.expires_at ? (expired ? h('span', { style: { color: 'var(--bad)' } }, '已到期 ' + r.expires_at.slice(5, 16)) : r.expires_at.slice(5, 16)) : '永久'),
          h('td', {}, r.active ? '✅' : '⛔'), h('td', { class: 'small' }, r.last_login ? r.last_login.slice(5, 16) + '・' + r.last_ip : '—'),
          h('td', { class: 'acts' }, can ? h('button', { class: 'small', onclick: () => this.edit(r) }, '修改') : null)));
      }
      const bar = h('div', { class: 'row-flex' },
        h('h2', { class: 'grow', style: { margin: 0 } }, '👥 FTP 帳號（' + d.rows.length + '）'), grpSel,
        can ? h('button', { class: 'primary', onclick: () => this.edit(null) }, '＋ 新增帳號') : null,
        can ? h('button', { onclick: () => this.batch() }, '👥 批次建立') : null,
        can ? h('button', { onclick: () => this.scenario() }, '⚡ 一鍵情境') : null);
      const selBar = h('div', { class: 'row-flex', style: { marginTop: '10px' } }, h('span', { class: 'muted small' }, '勾選後：'),
        h('button', { class: 'small', onclick: () => this.cards() }, '🖨 列印帳號卡'),
        can ? h('button', { class: 'small', onclick: () => this.helperSites() }, '🧩 匯出小柯FTP助手站台檔') : null,
        can ? h('button', { class: 'small', onclick: () => this.active(true) }, '啟用') : null,
        can ? h('button', { class: 'small', onclick: () => this.active(false) }, '停用') : null,
        can ? h('button', { class: 'small danger', onclick: () => this.del() }, '刪除') : null,
        h('span', { class: 'muted small' }, '（沒勾選＝目前清單全部）'));
      this.box.replaceChildren(
        h('div', { class: 'card' }, bar, selBar,
          h('div', { class: 'table-wrap', style: { marginTop: '10px' } }, h('table', { class: 'grid' },
            h('thead', {}, h('tr', {}, h('th', {}, all), ['帳號', '名稱', '密碼', '權限', '群組', '配額', '到期', '啟用', '最近登入', ''].map((x) => h('th', {}, x)))), tb)),
          !d.rows.length ? h('p', { class: 'muted' }, '還沒有 FTP 帳號。按「一鍵情境」最快：選上課、遊覽車或營隊，自動建立好全部帳號。') : null,
          h('p', { class: 'hint small' }, '這裡的帳號是給別人連到 FTP 伺服器和網頁分享用的。批次建立和情境建立的帳號會顯示密碼，方便列印帳號卡發給大家；自己新增的帳號可以選擇要不要顯示密碼。')),
        await this.anonCard(), global.App.helperBox());
    },
    pick() { return this.sel.size ? [...this.sel] : this.data.rows.map((r) => r.uname); },
    async anonCard() {
      const c = await P.get('company');
      const o = c.options;
      const sw = h('input', { type: 'checkbox', checked: !!o.anonymous, disabled: !P.can('ACC', 2), onchange: async (e) => {
        await P.api('company', { options: { anonymous: e.target.checked } }); UI.toast(e.target.checked ? '已開放匿名訪客' : '已關閉匿名訪客', 'ok');
      } });
      return h('div', { class: 'card' }, h('h3', { style: { marginTop: 0 } }, '🙋 匿名訪客（anonymous）'),
        h('label', {}, sw, ' 允許不用帳號密碼登入（帳號打 anonymous）'),
        h('p', { class: 'hint small' }, '匿名訪客只能看到、下載「唯讀資料夾」（目前：' + ((o.readonly_dirs || []).join('、') || '沒有') + '），不能上傳。適合發放講義、行程表。'));
    },
    edit(r) {
      const isNew = !r;
      r = r || { perm: 'upload', active: 1 };
      const f = {
        uname: h('input', { value: r.uname || '', disabled: !isNew, placeholder: '英文或數字，例如 amy' }),
        name: h('input', { value: r.name || '', placeholder: '顯示名稱，例如 王小美' }),
        pw: h('input', { value: '', placeholder: isNew ? '至少 4 個字' : '不改請留空白' }),
        show: h('input', { type: 'checkbox', checked: isNew || !!r.pw_hint }),
        perm: h('select', {}, Object.entries(PERM_DESC).map(([k, v]) => h('option', { value: k, selected: r.perm === k }, (this.data.perms[k] || k) + '：' + v))),
        grp: h('input', { value: r.grp || '', list: 'grpList', placeholder: '例如 三年二班' }),
        home: h('input', { value: r.home || '', placeholder: '空白＝整個分享區；例如 /三年二班' }),
        quota: h('input', { type: 'number', min: 0, value: r.quota_mb || 0, style: { width: '110px' } }),
        speed: h('input', { type: 'number', min: 0, value: r.speed_kb || 0, style: { width: '110px' } }),
        exp: h('input', { type: 'datetime-local', value: r.expires_at ? r.expires_at.slice(0, 16).replace(' ', 'T') : '' }),
        leader: h('input', { type: 'checkbox', checked: !!r.leader }),
        active: h('input', { type: 'checkbox', checked: !!r.active }),
        note: h('input', { value: r.note || '' }),
      };
      const gen = h('button', { class: 'small', onclick: () => { f.pw.value = String(Math.floor(Math.random() * 10000)).padStart(4, '0'); } }, '產生 4 位數');
      const body = h('div', { class: 'form' },
        h('datalist', { id: 'grpList' }, this.data.groups.map((g) => h('option', { value: g }))),
        h('label', {}, '帳號', f.uname), h('label', {}, '名稱', f.name),
        h('label', {}, '密碼', h('div', { class: 'row-flex' }, f.pw, gen)), h('label', { class: 'small' }, f.show, ' 在清單與帳號卡顯示密碼（臨時帳號建議勾選）'),
        h('label', {}, '權限', f.perm), h('label', {}, '群組', f.grp), h('label', {}, '只能看到的資料夾', f.home),
        h('div', { class: 'grid2' }, h('label', {}, '配額（MB，0 不限）', f.quota), h('label', {}, '速度上限（KB/s，0 不限）', f.speed)),
        h('label', {}, '到期時間（空白＝永久）', f.exp),
        h('label', { class: 'small' }, f.leader, ' 老師／領隊（可以看所有人的私人資料夾，可以寫入唯讀資料夾）'),
        h('label', { class: 'small' }, f.active, ' 啟用'), h('label', {}, '備註', f.note));
      const btns = [{ text: '取消' }];
      if (!isNew) btns.unshift({ text: '刪除', cls: 'danger', onclick: async () => { if (!(await UI.confirm('刪除帳號 ' + r.uname + '？（分享區的檔案不會刪除）', '刪除'))) return false; await P.api('account_delete', { unames: [r.uname] }); this.load(); } });
      btns.push({ text: '儲存', cls: 'primary', onclick: async () => {
        try {
          await P.api('account_save', { is_new: isNew, uname: f.uname.value.trim(), name: f.name.value, pw: f.pw.value, show_pw: f.show.checked, perm: f.perm.value,
            grp: f.grp.value, home: f.home.value, quota_mb: +f.quota.value, speed_kb: +f.speed.value, expires_at: f.exp.value, leader: f.leader.checked,
            active: f.active.checked, note: f.note.value });
          UI.toast('已儲存', 'ok'); this.load();
        } catch (e) { UI.toast(e.message, 'err'); return false; }
      } });
      UI.dialog({ title: isNew ? '新增 FTP 帳號' : '修改 ' + r.uname, body, buttons: btns, width: '560px' });
    },
    batch() {
      const f = {
        prefix: h('input', { value: 'user', style: { width: '120px' } }), count: h('input', { type: 'number', value: 10, min: 1, max: 200, style: { width: '90px' } }),
        start: h('input', { type: 'number', value: 1, min: 0, style: { width: '90px' } }),
        perm: h('select', {}, Object.entries(PERM_DESC).map(([k, v]) => h('option', { value: k, selected: k === 'upload' }, (this.data.perms[k] || k) + '：' + v))),
        grp: h('input', { placeholder: '例如 三年二班' }), quota: h('input', { type: 'number', value: 200, min: 0, style: { width: '110px' } }),
        exp: h('input', { type: 'datetime-local', value: new Date(Date.now() + 8 * 3600e3 - new Date().getTimezoneOffset() * 60e3).toISOString().slice(0, 16) }),
        home: h('input', { placeholder: '空白＝整個分享區；{u} 代表帳號，例如 /作業/{u}' }),
      };
      UI.dialog({ title: '👥 批次建立臨時帳號', width: '560px', body: h('div', { class: 'form' },
        h('div', { class: 'row-flex' }, h('label', {}, '帳號開頭', f.prefix), h('label', {}, '數量', f.count), h('label', {}, '起始號碼', f.start)),
        h('p', { class: 'hint small' }, '例如開頭 student、數量 30 → student01～student30，密碼都是隨機 4 位數字。'),
        h('label', {}, '權限', f.perm), h('label', {}, '群組', f.grp), h('label', {}, '只能看到的資料夾', f.home),
        h('div', { class: 'grid2' }, h('label', {}, '每人配額（MB）', f.quota), h('label', {}, '到期時間', f.exp))),
      buttons: [{ text: '取消' }, { text: '建立', cls: 'primary', onclick: async () => {
        try {
          const r = await P.api('account_batch', { prefix: f.prefix.value, count: +f.count.value, start: +f.start.value, perm: f.perm.value, grp: f.grp.value,
            quota_mb: +f.quota.value, expires_at: f.exp.value, home: f.home.value });
          this.grp = f.grp.value; await this.load(); this.showMade(r, null, '批次建立完成');
        } catch (e) { UI.toast(e.message, 'err'); return false; }
      } }] });
    },
    scenario(pre) {
      const scs = (P.state || {}).scenarios || {};
      let cur = pre && scs[pre] ? pre : Object.keys(scs)[0];
      const cnt = h('input', { type: 'number', min: 1, max: 200, style: { width: '90px' } });
      const grp = h('input', { placeholder: '空白＝用情境名稱' });
      const lpw = h('input', { placeholder: '老師／領隊密碼（空白＝自動產生 6 位數）' });
      const list = h('div', { class: 'scen' });
      const draw = () => {
        list.replaceChildren(...Object.entries(scs).map(([k, s]) => h('button', { class: k === cur ? 'primary' : '', onclick: () => { cur = k; cnt.value = s.count; draw(); } },
          h('span', { class: 'ic' }, s.icon), h('b', {}, s.name), h('small', { style: k === cur ? { color: '#e0e7ff' } : {} }, s.desc))));
      };
      cnt.value = scs[cur].count;
      draw();
      UI.dialog({ title: '⚡ 一鍵情境', width: '760px', body: h('div', { class: 'form' }, list,
        h('div', { class: 'row-flex', style: { marginTop: '10px' } }, h('label', {}, '成員人數', cnt), h('label', { class: 'grow' }, '群組名稱', grp)), h('label', {}, '老師／領隊密碼', lpw),
        h('p', { class: 'hint small' }, '會在分享區建立資料夾並設定規則（唯讀資料夾只有老師／領隊能放檔案；私人資料夾每人一個，只看得到自己的），建立帳號並設定到期時間。已經存在的帳號不會重建。')),
      buttons: [{ text: '取消' }, { text: '套用', cls: 'primary', onclick: async () => {
        try {
          const r = await P.api('scenario', { id: cur, count: +cnt.value, grp: grp.value, leader_pw: lpw.value });
          this.grp = grp.value || r.name; await this.load(); this.showMade(r.accounts, r.leader, '「' + r.name + '」已設定好', r);
        } catch (e) { UI.toast(e.message, 'err'); return false; }
      } }] });
    },
    showMade(list, leader, title, sc) {
      const st = global.App.status || {};
      const ip = (st.addresses || [])[0] || '本機位址';
      UI.dialog({ title: '✅ ' + title, width: '640px', body: h('div', {},
        sc ? h('p', {}, '資料夾：', [sc.readonly && '「' + sc.readonly + '」唯讀', sc.private && '「' + sc.private + '」私人', sc.shared && '「' + sc.shared + '」共用'].filter(Boolean).join('、'), '；到期 ' + sc.expires_at) : null,
        leader ? h('p', {}, '老師／領隊帳號 ', h('b', {}, leader.uname), '　密碼 ', h('b', { class: 'mono' }, leader.pw), h('span', { class: 'muted small' }, '（請記下來）')) : null,
        h('p', {}, '建立了 ' + list.length + ' 個帳號。連線位址 ftp://' + ip + ':' + (st.ftp_port || 2121) + '，手機用 http://' + ip + ':' + (st.web_port || 8021) + '/'),
        h('div', { style: { maxHeight: '260px', overflow: 'auto' } }, h('table', { class: 'grid small' }, h('tr', {}, h('th', {}, '帳號'), h('th', {}, '密碼')),
          list.map((x) => h('tr', {}, h('td', {}, x.uname), h('td', { class: 'mono' }, x.pw)))))),
      buttons: [{ text: '關閉' }, { text: '🖨 列印帳號卡', cls: 'primary', onclick: () => { this.sel = new Set(list.map((x) => x.uname).concat(leader ? [leader.uname] : [])); this.cards(); } }] });
      if (!(st.ftp || st.web) && P.can('SRV', 2)) {
        UI.confirm('伺服器還沒啟動，要現在啟動嗎？', '啟動伺服器').then(async (ok) => { if (ok) { await P.api('srv_start', {}); UI.toast('伺服器已啟動', 'ok'); } });
      }
    },
    async cards() {
      const names = new Set(this.pick());
      const rows = (await P.get('accounts')).rows.filter((r) => names.has(r.uname));
      const st = global.App.status || await P.get('dashboard');
      const ip = (st.addresses || [])[0] || '';
      const web = 'http://' + ip + ':' + st.web_port + '/';
      let qr = '';
      try { qr = await P.qr(web); } catch (e) { /* 略過 */ }
      const w = window.open('', '_blank');
      const esc = UI.esc;
      const html = '<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8"><title>FTP 帳號卡</title><style>body{font-family:"Microsoft JhengHei",sans-serif;margin:16px}'
        + '.g{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.c{border:2px dashed #888;border-radius:10px;padding:10px 12px;font-size:14px;line-height:1.7;display:flex;gap:8px;break-inside:avoid}'
        + '.c b{font-size:17px}.q{width:90px;height:90px;flex:none}.q svg{width:100%;height:100%}.m{font-family:Consolas,monospace;font-size:17px;font-weight:700}@media print{button{display:none}}</style></head><body>'
        + '<button onclick="print()">🖨 列印</button><h3>資料助秘FTP伺服器　帳號卡</h3><div class="g">'
        + rows.map((r) => '<div class="c"><div class="q">' + qr + '</div><div><b>' + esc(r.name || r.uname) + '</b><br>帳號 <span class="m">' + esc(r.uname) + '</span><br>密碼 <span class="m">'
          + esc(r.pw_hint || '（請向管理者索取）') + '</span><br><small>手機掃 QR 或開 ' + esc(web) + '<br>電腦 ftp://' + esc(ip) + ':' + st.ftp_port + '</small></div></div>').join('')
        + '</div><p style="font-size:12px;color:#666">電腦建議安裝「小柯機器人FTP助手」：' + esc(st.helper_url || '') + '</p></body></html>';
      if (w) { w.document.write(html); w.document.close(); } else P.saveText(html, 'FTP帳號卡.html', 'text/html');
    },
    async helperSites() {
      try { const r = await P.api('helper_sites', { unames: this.pick() }); UI.alert('已產生 ' + r.n + ' 個站台：\n' + r.path + '\n\n在「小柯機器人FTP助手」的站台管理按「匯入」選這個檔，就能一按連線。', '小柯FTP助手站台檔'); } catch (e) { UI.toast(e.message, 'err'); }
    },
    async active(on) {
      await P.api('account_active', { unames: this.pick(), on }); UI.toast(on ? '已啟用' : '已停用', 'ok'); this.load();
    },
    async del() {
      const u = this.pick();
      if (!(await UI.confirm('刪除 ' + u.length + ' 個帳號？（分享區裡他們的檔案不會刪除）', '刪除'))) return;
      await P.api('account_delete', { unames: u }); this.sel.clear(); UI.toast('已刪除', 'ok'); this.load();
    },
  };

  global.App.register('accounts', Page);
})(window);
