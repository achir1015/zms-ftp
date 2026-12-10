/* 分享區：管理者看分享區的檔案，建資料夾、改名、刪除，設定資料夾規則（唯讀／私人），匯入檔案。 */
(function (global) {
  'use strict';
  const { h } = global.UI;
  const P = global.Platform;
  const UI = global.UI;
  const F = global.F;

  const Page = {
    async render(main, arg) {
      this.main = main;
      this.path = (arg && arg.path) || '/';
      this.sel = new Set();
      this.box = h('div');
      main.append(this.box);
      await this.load();
    },
    async load() {
      let d;
      try { d = await P.get('files', { path: this.path }); } catch (e) { this.path = '/'; d = await P.get('files', { path: '/' }); }
      this.d = d;
      this.sel.clear();
      const can = P.can('FILE', 2);
      const parts = d.path.split('/').filter(Boolean);
      const crumbs = h('div', { class: 'crumbs' }, h('button', { onclick: () => this.cd('/') }, '🏠 分享區'),
        parts.map((p, i) => [' / ', h('button', { onclick: () => this.cd('/' + parts.slice(0, i + 1).join('/')) }, p)]));
      const tb = h('tbody');
      for (const it of d.items) {
        const rel = (d.path === '/' ? '' : d.path) + '/' + it.name;
        const cb = h('input', { type: 'checkbox', onchange: (e) => (e.target.checked ? this.sel.add(rel) : this.sel.delete(rel)) });
        tb.append(h('tr', { ondblclick: () => (it.dir ? this.cd(rel) : P.openPath(d.abs + '\\' + it.name)) },
          h('td', {}, cb), h('td', {}, h('span', { class: 'fic' }, F.icon(it.name, it.dir)), ' ', it.dir ? h('a', { href: '#', onclick: (e) => { e.preventDefault(); this.cd(rel); } }, it.name) : it.name,
            it.tag ? h('span', { class: 'dir-tag ' + it.tag }, it.tag === 'readonly' ? '唯讀（只有老師／領隊能放）' : '私人（每人一個子資料夾）') : null),
          h('td', { class: 'num' }, it.dir ? '' : F.size(it.size)), h('td', {}, it.mtime),
          h('td', { class: 'acts' }, can ? h('button', { class: 'small', onclick: (e) => this.menu(e.target, it, rel) }, '⋯') : null)));
      }
      this.box.replaceChildren(h('div', { class: 'card' },
        h('div', { class: 'row-flex' }, h('h2', { class: 'grow', style: { margin: 0 } }, '📂 分享區'),
          can ? h('button', { onclick: () => this.mkdir() }, '📁 新資料夾') : null,
          P.can('IMP', 2) ? h('button', { class: 'primary', onclick: () => global.App.go('imports', { target: d.path }) }, '📥 匯入檔案到這裡') : null,
          P.local ? null : h('button', { onclick: () => P.openPath(d.abs) }, '在檔案總管打開'),
          can && P.desktop ? h('button', { onclick: () => { if (!this.sel.size) return UI.toast('請先勾選', 'err'); global.App.moveDialog([...this.sel]); } }, '📦 搬到其他伺服器') : null,
          can ? h('button', { class: 'danger', onclick: () => this.del() }, '🗑 刪除勾選') : null),
        h('p', { class: 'hint small' }, P.local ? '線上版：檔案存在這台瀏覽器裡，按兩下檔案就會下載。要放檔案進來請用「匯入」（也可以直接把檔案或資料夾拖進視窗），會先掃毒。' : '位置：' + d.abs + '。這裡就是別人連進來看到的內容。要放檔案進來請用「匯入」，會先掃毒；直接複製進資料夾不會經過掃毒。'),
        crumbs,
        h('div', { class: 'table-wrap' }, h('table', { class: 'grid flist' }, h('thead', {}, h('tr', {}, h('th', {}), h('th', {}, '名稱'), h('th', {}, '大小'), h('th', {}, '修改時間'), h('th', {}))), tb)),
        !d.items.length ? h('p', { class: 'muted' }, '這個資料夾是空的。') : null));
    },
    cd(p) { this.path = p || '/'; this.load(); },
    menu(btn, it, rel) {
      const top = this.d.path === '/' && it.dir;
      UI.menu(btn, [
        { text: '✏️ 改名', run: async () => { const n = await UI.prompt('新名稱', it.name, '改名'); if (n && n !== it.name) { await P.api('file_op', { op: 'rename', path: rel, name: n }).catch((e) => UI.toast(e.message, 'err')); this.load(); } } },
        { text: '📂 在檔案總管顯示', run: () => P.reveal(this.d.abs + '\\' + it.name) },
        { text: '🛡️ 掃毒', run: () => global.App.go('antivirus', { scan: [this.d.abs + '\\' + it.name] }) },
        P.desktop ? { text: '📦 搬到其他伺服器', run: () => global.App.moveDialog([rel]) } : { hidden: true },
        top ? null : undefined,
        top ? { text: '🔒 設為唯讀資料夾', run: () => this.rule(rel, 'readonly') } : { hidden: true },
        top ? { text: '👤 設為私人資料夾', run: () => this.rule(rel, 'private') } : { hidden: true },
        top ? { text: '👥 設為一般資料夾', run: () => this.rule(rel, '') } : { hidden: true },
        null,
        { text: '🗑 刪除', run: async () => { if (await UI.confirm('刪除「' + it.name + '」？' + (it.dir ? '（連同裡面所有檔案）' : ''), '刪除')) { await P.api('file_op', { op: 'delete', paths: [rel] }).catch((e) => UI.toast(e.message, 'err')); this.load(); } } },
      ].filter((x) => x !== undefined));
    },
    async rule(rel, rule) { await P.api('file_op', { op: 'dir_rule', path: rel, rule }); UI.toast('資料夾規則已更新', 'ok'); this.load(); },
    async mkdir() {
      const n = await UI.prompt('資料夾名稱', '', '新資料夾');
      if (!n) return;
      try { await P.api('file_op', { op: 'mkdir', path: this.d.path, name: n }); this.load(); } catch (e) { UI.toast(e.message, 'err'); }
    },
    async del() {
      if (!this.sel.size) return UI.toast('請先勾選', 'err');
      if (!(await UI.confirm('刪除勾選的 ' + this.sel.size + ' 項？資料夾會連同裡面的檔案一起刪除。', '刪除'))) return;
      try { await P.api('file_op', { op: 'delete', paths: [...this.sel] }); UI.toast('已刪除', 'ok'); } catch (e) { UI.toast(e.message, 'err'); }
      this.load();
    },
    onDrop(paths) { global.App.go('imports', { sources: paths, target: this.d.path }); },
  };

  global.App.register('files', Page);
})(window);
