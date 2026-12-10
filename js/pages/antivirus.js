/* 防毒中心：掃毒政策（上傳後、匯入前、匯入後）、等待決定的病毒檔（是否刪除）、手動掃描、掃描紀錄、隔離區。 */
(function (global) {
  'use strict';
  const { h } = global.UI;
  const P = global.Platform;
  const UI = global.UI;
  const F = global.F;
  const PHASE = { upload: '上傳後', pre_import: '匯入前', post_import: '匯入後', manual: '手動' };

  const Page = {
    async render(main, arg) {
      this.main = main;
      this.box = h('div');
      main.append(this.box);
      await this.load();
      if (arg && arg.scan) this.scan(arg.scan);
    },
    async load() {
      const s = await P.get('scan_status');
      const pend = await P.get('scan_logs', { decision: 'pending' });
      const logs = await P.get('scan_logs');
      const can = P.can('SCAN', 2);
      const e = s.engines, pol = s.policy;
      const eng = pol.engines || ['defender', 'kicom', 'builtin'];
      const sw = (k, t, d) => h('label', { class: 'chk' }, h('input', { type: 'checkbox', checked: !!pol[k], disabled: !can, onchange: async (ev) => { await P.api('scan_policy', { [k]: ev.target.checked }); UI.toast('已儲存', 'ok'); } }), ' ', h('b', {}, t), h('div', { class: 'small muted' }, d));
      const engSw = (k, t, ok, d) => h('label', { class: 'chk' }, h('input', { type: 'checkbox', checked: eng.includes(k), disabled: !can || !ok, onchange: async (ev) => {
        const set = new Set(eng); if (ev.target.checked) set.add(k); else set.delete(k); await P.api('scan_policy', { engines: [...set] }); this.load();
      } }), ' ', h('i', { class: 'dot ' + (ok ? 'ok' : 'warn') }), h('b', {}, t), h('div', { class: 'small muted' }, d));
      this.box.replaceChildren(
        pend.length ? h('div', { class: 'card', style: { borderColor: '#fca5a5' } }, h('div', { class: 'row-flex' }, h('h2', { class: 'grow', style: { margin: 0, color: '#b91c1c' } }, '⚠ 等待決定（' + pend.length + '）'),
          can ? h('button', { class: 'primary', onclick: () => global.App.threatDialog(pend) }, '逐一決定') : null,
          can ? h('button', { class: 'danger', onclick: async () => { if (!(await UI.confirm('全部 ' + pend.length + ' 個病毒檔都刪除？', '全部刪除'))) return; await P.api('scan_decide', { ids: pend.map((x) => x.id), action: 'delete' }); this.load(); } }, '全部刪除') : null),
          h('table', { class: 'grid small' }, h('tr', {}, ['時間', '階段', '誰', '檔案', '威脅'].map((x) => h('th', {}, x))),
            pend.map((r) => h('tr', { class: 'bad' }, h('td', {}, r.at.slice(5)), h('td', {}, PHASE[r.phase] || r.phase), h('td', {}, r.uid), h('td', {}, r.target), h('td', {}, (r.threat_list.length ? r.threat_list : r.warning_list).map((t) => t.name).join('、')))))) : null,
        h('div', { class: 'grid2' },
          h('div', { class: 'card' }, h('h2', {}, '🛡️ 掃毒政策'),
            h('div', { class: 'opts' },
              sw('scan_uploads', '上傳後掃毒', '別人上傳的檔案先放在暫存區，掃過沒問題才放進分享區；有問題就隔離並詢問是否刪除。'),
              sw('scan_before_import', '匯入前掃毒', '匯入排程複製之前先掃描來源，有病毒或木馬的不匯入。'),
              sw('scan_after_import', '匯入後再掃一次', '複製完成後再掃描，有問題先隔離並詢問是否刪除。'),
              sw('block_suspicious', '可疑也擋下', '例如偽裝成文件的執行檔（報告.pdf.exe）、含巨集的 Office 檔，也當成有問題。'))),
          h('div', { class: 'card' }, h('h2', {}, '掃描引擎'),
            h('div', { class: 'opts' },
              engSw('defender', 'Microsoft Defender', e.defender, e.defender ? 'Windows 內建防毒' : P.local ? '線上版沒有（電腦版才有）' : '這台電腦找不到 Defender'),
              engSw('kicom', 'KicomAV', e.kicom, e.kicom ? '開源防毒引擎，病毒碼：' + ((e.kicom_db && e.kicom_db.updated) || '尚未下載') : P.local ? '線上版沒有（電腦版才有）' : '沒有安裝'),
              engSw('builtin', '內建規則', true, '偽裝副檔名、EICAR 測試碼、可疑腳本與巨集')),
            can && e.kicom ? h('div', { class: 'acts' }, h('button', { onclick: async (ev) => { ev.target.disabled = true; UI.toast('下載 KicomAV 病毒碼中…', 'ok'); try { await P.api('kicom_update'); UI.toast('病毒碼已更新', 'ok'); } catch (x) { UI.toast(x.message, 'err'); } this.load(); } }, '🔄 更新 KicomAV 病毒碼')) : null)),
        h('div', { class: 'card' }, h('div', { class: 'row-flex' }, h('h2', { class: 'grow', style: { margin: 0 } }, '🔍 手動掃描'),
          h('button', { class: 'primary', onclick: () => this.scan(null, true) }, '掃描整個分享區'),
          P.desktop || P.local ? h('button', { onclick: async () => { const r = await P.pickFiles('any', true); if (r.length) this.scan(r); } }, '選擇檔案掃描') : null,
          P.desktop || P.local ? h('button', { onclick: async () => { const r = await P.pickFolder(); if (r) this.scan([r]); } }, '選擇資料夾掃描') : null),
        this.res = h('div')),
        h('div', { class: 'card' }, h('h2', {}, '📜 掃描紀錄'),
          h('div', { class: 'table-wrap', style: { maxHeight: '420px', overflow: 'auto' } }, h('table', { class: 'grid small' },
            h('tr', {}, ['時間', '階段', '誰', '目標', '結果', '威脅', '處理'].map((x) => h('th', {}, x))),
            logs.map((r) => h('tr', { class: r.status === 'infected' ? 'bad' : '' }, h('td', {}, r.at.slice(5)), h('td', {}, PHASE[r.phase] || r.phase), h('td', {}, r.uid),
              h('td', { title: r.target }, F.base(r.target)), h('td', {}, F.pill(r.status)), h('td', { class: 'small' }, r.threat_list.map((t) => t.name).join('、')),
              h('td', {}, { pending: '等待決定', deleted: '已刪除', kept: '已放回', quarantined: '隔離中', blocked: '擋下不匯入' }[r.decision] || r.decision || '')))))),
        h('div', { class: 'card' }, h('h2', {}, '🔒 隔離區（' + s.quarantine.length + '）'),
          h('p', { class: 'hint small' }, '隔離的檔案經過加密變形，不會被誤開啟。確定是誤判可以還原（放回原本位置）。'),
          s.quarantine.length ? h('table', { class: 'grid small' }, h('tr', {}, ['隔離時間', '原本位置', '大小', ''].map((x) => h('th', {}, x))),
            s.quarantine.map((q) => h('tr', {}, h('td', {}, q.at), h('td', {}, q.original), h('td', { class: 'num' }, F.size(q.size)),
              h('td', { class: 'acts' }, can ? [h('button', { class: 'small', onclick: () => this.qact(q.id, 'restore') }, '還原'), h('button', { class: 'small danger', onclick: () => this.qact(q.id, 'delete') }, '刪除')] : null)))) : h('p', { class: 'muted' }, '隔離區是空的。')));
    },
    async qact(id, action) {
      if (!(await UI.confirm(action === 'restore' ? '還原這個檔案到原本位置？（確定是誤判才這樣做）' : '永久刪除這個隔離檔？', action === 'restore' ? '還原' : '刪除'))) return;
      try { await P.api('quarantine_act', { ids: [id], action }); UI.toast('完成', 'ok'); } catch (e) { UI.toast(e.message, 'err'); }
      this.load();
    },
    async scan(paths, share) {
      const res = this.res || h('div');
      res.replaceChildren(h('p', {}, h('span', { class: 'spin' }), ' 掃描中，檔案多會比較久…'));
      try {
        const r = await P.api('scan_manual', share ? { share: true } : { paths });
        const cls = r.status === 'clean' ? 'clean' : r.status === 'infected' ? 'infected' : 'suspicious';
        res.replaceChildren(h('div', { class: 'scan-res ' + cls },
          h('h3', {}, r.status === 'clean' ? '✅ 沒有發現病毒或木馬' : r.status === 'infected' ? '⛔ 發現 ' + r.threats.length + ' 個威脅' : '⚠ 有可疑的檔案'),
          h('p', { class: 'small' }, '檢查了 ' + r.files + ' 個檔案：' + r.results.map((x) => x.engine + '「' + x.message + '」').join('；')),
          r.threats.concat(r.warnings).length ? h('ul', {}, r.threats.concat(r.warnings).map((t) => h('li', { class: 'bad' }, t.name + '：' + t.file))) : null));
      } catch (e) { res.replaceChildren(h('p', { class: 'err-msg' }, e.message)); }
    },
  };

  global.App.register('antivirus', Page);
})(window);
