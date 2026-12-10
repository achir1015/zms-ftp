/* 系統：關於與更新、伺服器設定、右鍵選單與捷徑、FTP MCP、虛擬範例、使用者與權限、公司與備份、操作紀錄。 */
(function (global) {
  'use strict';
  const { h } = global.UI;
  const P = global.Platform;
  const UI = global.UI;

  const Page = {
    async render(main, arg) {
      this.main = main;
      const tabs = [['about', '關於與更新']];
      if (P.desktop && P.can('SRV', 2)) tabs.push(['server', '伺服器設定']);
      if (P.desktop) tabs.push(['shell', /Mac/.test(navigator.userAgent) ? 'Finder 與 Dock' : '右鍵選單與捷徑'], ['mcp', 'FTP MCP（AI 助理）']);
      if ((P.desktop || P.local) && P.can('SYS', 2)) tabs.push(['demo', '虛擬範例']);
      if (P.local) tabs.push(['online', '線上版資料']);
      if (P.desktop && P.can('SYS', 1)) tabs.push(['users', '管理程式的使用者'], ['company', '公司與備份'], ['audit', '操作紀錄']);
      this.bar = h('div', { class: 'subtabs' }, tabs.map(([k, t]) => h('button', { 'data-s': k, onclick: () => this.show(k) }, t)));
      this.body = h('div');
      main.append(this.bar, this.body);
      this.show(tabs.some((t) => t[0] === arg) ? arg : 'about');
    },
    show(k) {
      UI.$$('button', this.bar).forEach((b) => b.classList.toggle('on', b.dataset.s === k));
      this.body.innerHTML = '';
      this[k]();
    },
    online() {
      this.card('線上版的資料',
        h('p', {}, '線上版沒有伺服器，所有資料（分享區的檔案、FTP 帳號、匯入排程、紀錄）都存在這台瀏覽器。換瀏覽器或清除網站資料就會不見。'),
        h('p', {}, '真正要讓同一個網路的電腦和手機連進來，請安裝電腦版（Windows／Mac），手機和電腦再用「小柯機器人FTP助手」或瀏覽器連線。'),
        h('div', { class: 'acts' },
          h('button', { class: 'primary', onclick: () => P.openUrl('https://github.com/achir1015/zms-ftp/releases/latest') }, '⬇ 下載電腦版'),
          h('button', { class: 'danger', onclick: async () => { if (!(await UI.confirm('清除這台瀏覽器裡線上版的全部資料（檔案、帳號、匯入排程、紀錄）？清除後無法復原。', '全部清除'))) return; await P.api('reset_all'); location.reload(); } }, '🗑 清除線上版全部資料')));
    },
    card(title, ...kids) { const c = h('div', { class: 'card' }, h('h2', {}, title), ...kids); this.body.append(c); return c; },

    about() {
      this.card('資料助秘FTP伺服器',
        h('div', { class: 'about' }, h('img', { src: 'icons/icon-192.png', alt: '' }), h('div', {},
          h('p', {}, '版本 ', h('b', {}, global.ZF_VERSION), P.local ? '　線上版（資料存在這台瀏覽器）' : '　電腦版（內建 MariaDB 資料庫）'),
          h('p', {}, '開發：吳玉柱 先生 與 Claude AI Opus 5.5'),
          h('p', { class: 'muted small' }, 'FTP 引擎：pyftpdlib（MIT）。設計理念參考 SFTPGo（帳號虛擬資料夾、配額、事件與觀測），程式為自行撰寫。掃毒：Microsoft Defender、KicomAV（MIT）與內建規則。教學語音以 IndexTTS 依真人聲音樣本產生。'))),
        h('div', { class: 'acts' },
          h('button', { class: 'primary', onclick: () => global.App.checkUpdate(true) }, '🔄 檢查更新'),
          h('button', { onclick: async () => { try { await P.api('shortcut'); UI.toast('已在桌面建立捷徑', 'ok'); } catch (e) { UI.toast(e.message, 'err'); } } }, '🖥 建立桌面捷徑'),
          h('button', { onclick: () => { Object.keys(localStorage).filter((k) => k.startsWith('zf.guideSeen')).forEach((k) => localStorage.removeItem(k)); if (global.Guide) global.Guide.menu(); } }, '🔊 播放語音教學')));
      this.body.append(global.App.helperBox());
    },

    async server() {
      const c = await P.get('company');
      const o = c.options;
      const f = {
        root: h('input', { value: o.share_root || c.share_root }),
        ftp: h('input', { type: 'checkbox', checked: o.ftp_enabled !== false }), ftp_port: h('input', { type: 'number', value: o.ftp_port, style: { width: '100px' } }),
        pf: h('input', { type: 'number', value: o.passive_from, style: { width: '100px' } }), pt: h('input', { type: 'number', value: o.passive_to, style: { width: '100px' } }),
        web: h('input', { type: 'checkbox', checked: o.web_enabled !== false }), web_port: h('input', { type: 'number', value: o.web_port, style: { width: '100px' } }),
        mc: h('input', { type: 'number', value: o.max_cons, style: { width: '90px' } }), mci: h('input', { type: 'number', value: o.max_cons_per_ip, style: { width: '90px' } }),
        mu: h('input', { type: 'number', value: o.max_upload_mb || 0, style: { width: '110px' } }),
        banner: h('input', { value: o.banner || '' }),
        enc: h('select', {}, [['auto', '自動（UTF-8，舊用戶端 Big5 也看得懂）'], ['utf-8', '只用 UTF-8']].map(([v, t]) => h('option', { value: v, selected: o.ftp_encoding === v }, t))),
        auto: h('input', { type: 'checkbox', checked: !!o.autostart_server }),
        ro: h('input', { value: (o.readonly_dirs || []).join('，') }), pv: h('input', { value: (o.private_dirs || []).join('，') }),
      };
      this.card('伺服器設定', h('div', { class: 'form' },
        h('label', {}, '分享區（別人連進來看到的資料夾）', h('div', { class: 'row-flex' }, f.root, h('button', { class: 'small', onclick: async () => { const d = await P.pickFolder(f.root.value); if (d) f.root.value = d; } }, '選資料夾'))),
        h('div', { class: 'row-flex' }, h('label', { class: 'small' }, f.ftp, ' FTP 伺服器'), h('label', {}, '連接埠 ', f.ftp_port), h('label', {}, '被動模式連接埠 ', f.pf, ' ～ ', f.pt)),
        h('div', { class: 'row-flex' }, h('label', { class: 'small' }, f.web, ' 網頁分享（手機用瀏覽器上傳下載）'), h('label', {}, '連接埠 ', f.web_port)),
        h('div', { class: 'row-flex' }, h('label', {}, '最多同時連線 ', f.mc), h('label', {}, '每個位址最多 ', f.mci), h('label', {}, '單一檔案上限（MB，0 不限） ', f.mu)),
        h('label', {}, '歡迎訊息', f.banner), h('label', {}, '檔名編碼', f.enc),
        h('label', {}, '唯讀資料夾（只有老師／領隊能放檔，用逗號分開）', f.ro), h('label', {}, '私人資料夾（每人一個子資料夾，只看得到自己的）', f.pv),
        h('label', { class: 'small' }, f.auto, ' 打開程式時自動啟動伺服器')),
      h('p', { class: 'hint small' }, '改了連接埠或分享區，執行中的伺服器會自動重新啟動（連線中的人會斷線）。手機熱點或教室網路連不進來時，到首頁按「防火牆設定」。'),
      h('div', { class: 'acts' }, h('button', { class: 'primary', onclick: async () => {
        try {
          await P.api('company', { options: { share_root: f.root.value.trim(), ftp_enabled: f.ftp.checked, ftp_port: f.ftp_port.value, passive_from: f.pf.value, passive_to: f.pt.value,
            web_enabled: f.web.checked, web_port: f.web_port.value, max_cons: f.mc.value, max_cons_per_ip: f.mci.value, max_upload_mb: f.mu.value, banner: f.banner.value,
            ftp_encoding: f.enc.value, autostart_server: f.auto.checked, readonly_dirs: f.ro.value, private_dirs: f.pv.value } });
          UI.toast('已儲存', 'ok');
        } catch (e) { UI.toast(e.message, 'err'); }
      } }, '儲存')));
    },

    async shell() {
      const s = await P.get('shell_status');
      if (!s.supported) {
        this.card('Mac 版的檔案整合',
          h('p', {}, 'Mac 沒有 Windows 檔案總管的右鍵選單。要匯入檔案，可以直接把 Finder 裡的檔案或資料夾拖到本程式視窗，會自動開啟「新增匯入排程」。'),
          h('p', {}, '小柯機器人FTP助手：', s.helper ? '✅ 已安裝（' + s.helper + '）' : '⚪ 這台 Mac 還沒安裝'),
          h('div', { class: 'acts' }, h('button', { class: 'primary', onclick: async () => { const r = await P.api('helper_launch'); if (!r.launched) UI.toast('這台 Mac 還沒安裝，已打開下載頁', 'ok'); } }, s.helper ? '🧩 打開小柯機器人FTP助手' : '⬇ 下載小柯機器人FTP助手')));
        this.card('Dock 與桌面', h('p', {}, '把「資料助秘FTP伺服器」從「應用程式」拖到 Dock 就能快速開啟；也可以按下面建立桌面替身。'),
          h('div', { class: 'acts' }, h('button', { onclick: async () => { try { await P.api('shortcut'); UI.toast('已在桌面建立替身', 'ok'); } catch (e) { UI.toast(e.message, 'err'); } } }, '🖥 建立桌面替身')));
        return;
      }
      this.card('檔案總管右鍵選單',
        h('p', {}, '開啟後，在檔案總管按右鍵會出現兩個選單：'),
        h('ul', {},
          h('li', {}, h('img', { src: 'icons/icon-192.png', style: { width: '18px', verticalAlign: 'middle' } }), ' ', h('b', {}, '資料助秘FTP伺服器'), '：匯入到分享區、排定時間匯入、掃毒；對資料夾還有「設為 FTP 分享區並啟動」。'),
          h('li', {}, h('img', { src: 'icons/helper.png', style: { width: '18px', verticalAlign: 'middle' } }), ' ', h('b', {}, '小柯機器人FTP助手'), '：打開小柯機器人FTP助手（這台電腦還沒安裝會打開下載頁）。')),
        h('p', { class: 'hint small' }, 'Windows 11 的新式右鍵選單要先按「顯示其他選項」（或 Shift＋右鍵）才看得到。選單只裝在目前登入的使用者，不需要系統管理員權限。'),
        h('p', { class: 'small' }, '小柯機器人FTP助手：', s.helper ? '✅ 已安裝（' + s.helper + '）' : '⚪ 這台電腦還沒安裝'),
        h('div', { class: 'acts' }, s.installed ? h('span', { class: 'pill ok' }, '✅ 已啟用') : h('span', { class: 'pill' }, '未啟用'),
          h('button', { class: s.installed ? '' : 'primary', onclick: async () => { try { const r = await P.api('shell_install', { on: !s.installed }); UI.toast(r.installed ? '右鍵選單已啟用' : '右鍵選單已移除', 'ok'); this.show('shell'); } catch (e) { UI.toast(e.message, 'err'); } } }, s.installed ? '移除右鍵選單' : '啟用右鍵選單')));
      this.card('桌面捷徑', h('p', {}, '在桌面建立「資料助秘FTP伺服器」的捷徑。'),
        h('div', { class: 'acts' }, h('button', { class: 'primary', onclick: async () => { try { await P.api('shortcut'); UI.toast('已在桌面建立捷徑', 'ok'); } catch (e) { UI.toast(e.message, 'err'); } } }, '🖥 建立桌面捷徑')));
    },

    async mcp() {
      const m = await P.get('mcp_info');
      const copy = (t) => navigator.clipboard.writeText(t).then(() => UI.toast('已複製', 'ok'));
      this.card('FTP MCP：讓 AI 助理幫你管伺服器',
        h('p', {}, '把下面的設定加到 Claude Desktop（或其他支援 MCP 的 AI 助理），就可以用說的：「幫我開一個 30 人的上課 FTP」、「今天誰上傳了檔案？」、「把 D:\\講義 排在明天早上 8 點匯入」、「取消 IMP-20261210-001」、「有沒有病毒檔？」。AI 助理還可以當通用 FTP 用戶端，連別的 FTP 伺服器下載、上傳。'),
        h('h3', {}, 'Claude Desktop 設定（claude_desktop_config.json）'), h('pre', { class: 'notes' }, m.config),
        h('div', { class: 'acts' }, h('button', { onclick: () => copy(m.config) }, '📋 複製設定')),
        h('h3', {}, 'Claude Code 指令'), h('pre', { class: 'notes' }, m.claude_cmd),
        h('div', { class: 'acts' }, h('button', { onclick: () => copy(m.claude_cmd) }, '📋 複製指令')),
        h('p', { class: 'hint small' }, 'AI 助理的每個動作都記在「操作紀錄」（身分：AI 助理（MCP））。發現病毒要刪除前，AI 助理會先問你。程式沒開時，MCP 會自動打開程式。'));
      this.card('可以用的工具（' + m.tools.length + '）', h('table', { class: 'grid small' }, m.tools.map((t) => h('tr', {}, h('td', { class: 'mono' }, t.name), h('td', {}, t.desc)))));
    },

    demo() {
      const out = h('div', { class: 'hint' });
      this.card('虛擬範例（練習與測試用）',
        h('p', {}, '一鍵建立練習用的資料：'),
        h('ul', {},
          h('li', {}, '分享區資料夾：示範-講義（唯讀）、示範-作業繳交（私人）、示範-大家的照片（共用），放好範例檔案'),
          h('li', {}, 'FTP 帳號：teacher（老師）、student01～student05（學生），密碼都是 ', h('code', {}, '1234')),
          h('li', {}, '兩批匯入排程：一批 2 分鐘後執行（含一個測試病毒檔，看匯入前掃毒怎麼擋下），一批逐步模式'),
          h('li', {}, '80 筆示範傳輸紀錄，觀測視窗和報表馬上有東西看')),
        h('p', { class: 'small muted' }, '建立後到「觀測視窗」按「模擬連線」，虛擬學生會真的連線上傳下載。測試病毒檔是業界標準的 EICAR 無害測試碼。'),
        h('div', { class: 'acts' },
          h('button', { class: 'primary', onclick: async (e) => { const b = e.currentTarget; b.disabled = true; out.textContent = '建立中…'; try { const r = await P.api('demo_make'); out.textContent = '✅ 已建立 ' + r.accounts.length + ' 個 FTP 帳號（密碼 ' + r.password + '）、' + r.imports.length + ' 批匯入排程。分享區：' + r.root; } catch (er) { out.textContent = ''; UI.toast(er.message, 'err'); } b.disabled = false; } }, '建立／重建虛擬範例'),
          h('button', { onclick: async () => { if (!(await UI.confirm('清除虛擬範例的帳號、資料夾、匯入排程和示範紀錄？（真正的資料不會被刪）', '清除'))) return; try { const r = await P.api('demo_clear'); out.textContent = '已清除 ' + r.accounts + ' 個範例帳號、' + r.imports + ' 批匯入、' + r.transfers + ' 筆紀錄。'; } catch (e) { UI.toast(e.message, 'err'); } } }, '清除虛擬範例')),
        out);
    },

    async users() {
      const st = P.state || {};
      const list = h('div');
      this.card('管理程式的使用者（助教、領隊、查看者）', h('p', { class: 'hint small' }, '這裡是登入「這個管理程式」的帳號；給別人連 FTP 用的帳號在「FTP 帳號」分頁。'), h('div', { class: 'acts' }, P.can('SYS', 2) ? h('button', { class: 'primary', onclick: () => this.editUser({ is_new: true, role: '助教／領隊', perms: st.roles['助教／領隊'], active: 1 }) }, '＋ 新增使用者') : null), list);
      const rows = await P.get('users');
      list.append(h('div', { class: 'tbl-wrap' }, h('table', { class: 'grid' }, h('tr', {}, ['帳號', '姓名', '角色', '部門', '狀態', '最近登入', ''].map((t) => h('th', {}, t))),
        rows.map((u) => h('tr', { class: u.demo ? 'demo' : '' }, h('td', {}, u.uid), h('td', {}, u.name + (u.demo ? '（範例）' : '')), h('td', {}, u.is_admin ? '系統管理員' : u.role), h('td', {}, u.dept),
          h('td', {}, u.active ? '啟用' : '停用'), h('td', {}, u.last_login), h('td', {}, P.can('SYS', 2) ? h('button', { class: 'small', onclick: () => this.editUser(u) }, '修改') : null))))));
    },
    editUser(u) {
      const st = P.state;
      const uid = h('input', { value: u.uid || '', placeholder: '帳號', disabled: !u.is_new });
      const name = h('input', { value: u.name || '', placeholder: '姓名' });
      const dept = h('input', { value: u.dept || '', placeholder: '部門' });
      const pw = h('input', { type: 'password', placeholder: u.is_new ? '密碼（至少 6 個字）' : '新密碼（不改請留白）' });
      const role = h('select', {}, Object.keys(st.roles).map((r) => h('option', { selected: r === (u.is_admin ? '系統管理員' : u.role) }, r)));
      const active = h('input', { type: 'checkbox', checked: u.active !== 0 });
      const perms = Object.assign({}, u.perms || st.roles[role.value]);
      const grid = h('table', { class: 'grid small' });
      const drawPerms = () => {
        grid.innerHTML = '';
        grid.append(h('tr', {}, h('th', {}, '功能'), ['無', '使用', '維護'].map((t) => h('th', {}, t))), st.funcs.map((f) => h('tr', { title: f.desc }, h('td', {}, f.name, h('div', { class: 'muted small' }, f.desc)),
          [0, 1, 2].map((l) => h('td', {}, h('input', { type: 'radio', name: 'p_' + f.id, checked: Number(perms[f.id] || 0) === l, onchange: () => { perms[f.id] = l; } }))))));
      };
      role.onchange = () => { Object.assign(perms, st.roles[role.value]); drawPerms(); };
      drawPerms();
      UI.dialog({ title: u.is_new ? '新增使用者' : '修改使用者', width: '640px', body: h('div', { class: 'form' }, uid, name, dept, pw, h('label', {}, '角色範本 ', role), h('label', { class: 'chk' }, active, '啟用'), grid),
        buttons: [!u.is_new ? { text: '刪除', onclick: async () => { if (!(await UI.confirm('刪除帳號 ' + u.uid + '？', '刪除'))) return false; try { await P.api('user_delete', { uid: u.uid }); this.show('users'); } catch (e) { UI.toast(e.message, 'err'); return false; } } } : null,
          { text: '取消' }, { text: '儲存', cls: 'primary', onclick: async () => {
            try { await P.api('user_save', { uid: uid.value, name: name.value, dept: dept.value, pw: pw.value, role: role.value, is_admin: role.value === '系統管理員', active: active.checked ? 1 : 0, perms, is_new: !!u.is_new }); UI.toast('已儲存', 'ok'); this.show('users'); }
            catch (e) { UI.toast(e.message, 'err'); return false; }
          } }].filter(Boolean) });
    },

    async company() {
      const c = await P.get('company');
      const name = h('input', { value: c.name, placeholder: '公司名稱' });
      const out = h('input', { value: c.out_dir, placeholder: c.default_out });
      this.card('公司設定', h('div', { class: 'form' }, h('label', {}, '公司名稱 ', name), h('label', {}, '匯出檔案資料夾（報表、站台檔、備份） ', out)),
        h('div', { class: 'acts' }, h('button', { class: 'primary', onclick: async () => { try { await P.api('company', { name: name.value, out_dir: out.value }); P.state.company = { name: name.value }; UI.toast('已儲存', 'ok'); } catch (e) { UI.toast(e.message, 'err'); } } }, '儲存'),
          h('button', { onclick: async () => { const d = await P.pickFolder(out.value || c.default_out); if (d) out.value = d; } }, '選資料夾…')));
      this.card('備份與還原', h('p', {}, '備份會把管理帳號、FTP 帳號、匯入排程、傳輸與掃毒紀錄、設定存成一個 .sql.gz 檔。分享區的檔案本身不在備份裡，請另外複製。'),
        h('div', { class: 'acts' }, h('button', { class: 'primary', onclick: async () => { try { const r = await P.api('backup'); UI.toast('已備份：' + r.paths[0], 'ok'); } catch (e) { UI.toast(e.message, 'err'); } } }, '💾 立即備份'),
          h('button', { onclick: async () => {
            const paths = await P.pickFiles('backup', false);
            if (!paths || !paths[0]) return;
            if (!(await UI.confirm('還原會用備份檔的內容取代目前的資料，確定嗎？', '還原'))) return;
            try { await P.api('restore', { path: paths[0] }); UI.toast('還原完成，請重新登入', 'ok'); setTimeout(() => location.reload(), 1500); } catch (e) { UI.toast(e.message, 'err'); }
          } }, '♻ 從備份還原')));
    },

    async audit() {
      const rows = await P.get('audit');
      this.card('操作紀錄（最近 400 筆）', h('div', { class: 'tbl-wrap' }, h('table', { class: 'grid' }, h('tr', {}, ['時間', '帳號', '動作', '對象', '內容'].map((t) => h('th', {}, t))),
        rows.map((r) => h('tr', {}, h('td', {}, r.at), h('td', {}, r.uid), h('td', {}, r.action), h('td', {}, r.target), h('td', { class: 'small' }, (r.detail || '').slice(0, 120)))))));
    },
  };
  global.App.register('admin', Page);
})(window);
