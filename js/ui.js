/**
 * 畫面小工具：建立元素、對話框、提示訊息、確認、輸入。
 * 線上版與電腦版共用（不使用瀏覽器內建的 alert / confirm / prompt，WebView 裡會很醜也不能自訂按鈕文字）。
 */
(function (global) {
  'use strict';

  const UI = {};

  // 各頁常寫 el.append(a, 條件 ? b : null, [c, d])：瀏覽器原生 append 會把 null 印成文字「null」、
  // 陣列印成逗號字串，這裡統一改成略過空值、展開陣列。
  const nativeAppend = Element.prototype.append;
  Element.prototype.append = function (...xs) {
    return nativeAppend.apply(this, xs.flat(Infinity).filter((x) => x != null && x !== false && x !== true));
  };
  const nativeReplace = Element.prototype.replaceChildren;
  Element.prototype.replaceChildren = function (...xs) {
    return nativeReplace.apply(this, xs.flat(Infinity).filter((x) => x != null && x !== false && x !== true));
  };

  UI.$ = (s, el) => (el || document).querySelector(s);
  UI.$$ = (s, el) => Array.from((el || document).querySelectorAll(s));

  /** 建立元素：UI.h('button', { class: 'x', onclick }, '文字', 子元素…) */
  UI.h = function (tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
      else if (k === 'html') el.innerHTML = v;
      else if (k === 'value') el.value = v;
      else if (k === 'checked') el.checked = !!v;
      else el.setAttribute(k, v === true ? '' : v);
    }
    for (const c of kids.flat(3)) if (c !== null && c !== undefined && c !== false) el.append(c.nodeType ? c : document.createTextNode(String(c)));
    return el;
  };
  const h = UI.h;

  UI.esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  /** 提示訊息（右下角，幾秒後自動消失） */
  UI.toast = function (msg, type = '') {
    let box = UI.$('#toasts');
    if (!box) { box = h('div', { id: 'toasts' }); document.body.append(box); }
    const t = h('div', { class: 'toast ' + type }, msg);
    box.append(t);
    setTimeout(() => t.classList.add('out'), type === 'err' ? 5200 : 3200);
    setTimeout(() => t.remove(), type === 'err' ? 5800 : 3800);
  };

  /**
   * 對話框
   * @param {Object} o { title, body(元素或文字), buttons:[{text, cls, onclick(close)→false 不關}], width, onOpen(body, close), onClose }
   */
  UI.dialog = function (o) {
    const back = h('div', { class: 'dlg-back' });
    const body = h('div', { class: 'dlg-body' });
    if (o.body) body.append(typeof o.body === 'string' ? h('div', { html: o.body }) : o.body);
    const foot = h('div', { class: 'dlg-foot' });
    let closed = false;
    const close = (v) => {
      if (closed) return; closed = true;
      back.remove(); document.removeEventListener('keydown', onKey, true);
      if (o.onClose) o.onClose(v);
    };
    (o.buttons || [{ text: '關閉' }]).forEach((b) => {
      foot.append(h('button', {
        class: b.cls || '',
        onclick: async () => { const r = b.onclick ? await b.onclick(close) : undefined; if (r !== false) close(b.value); },
      }, b.text));
    });
    const box = h('div', { class: 'dlg', role: 'dialog', 'aria-modal': 'true', style: { width: o.width || '520px' } },
      h('div', { class: 'dlg-title' }, h('span', {}, o.title || ''), h('button', { class: 'dlg-x', title: '關閉', onclick: () => close() }, '✕')),
      body, foot.childNodes.length ? foot : null);
    back.append(box);
    if (!o.modal) back.addEventListener('mousedown', (e) => { if (e.target === back) close(); });
    const onKey = (e) => { if (e.key === 'Escape' && !o.modal) { e.stopPropagation(); close(); } };
    document.addEventListener('keydown', onKey, true);
    document.body.append(back);
    if (o.onOpen) o.onOpen(body, close);
    const first = body.querySelector('input:not([type=checkbox]),select,textarea');
    if (first) setTimeout(() => first.focus(), 30);
    return close;
  };

  UI.alert = (msg, title = '提示') => new Promise((res) => UI.dialog({ title, body: h('p', { class: 'msg' }, msg), buttons: [{ text: '知道了', cls: 'primary' }], onClose: () => res() }));

  UI.confirm = (msg, okText = '確定', title = '請確認') => new Promise((res) => {
    let v = false;
    UI.dialog({
      title, body: h('p', { class: 'msg' }, msg),
      buttons: [{ text: '取消' }, { text: okText, cls: 'primary', onclick: () => { v = true; } }],
      onClose: () => res(v),
    });
  });

  UI.prompt = (msg, def = '', title = '請輸入') => new Promise((res) => {
    let v = null;
    const inp = h('input', { type: 'text', value: def, class: 'wide' });
    inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') { v = inp.value; close(); } });
    const close = UI.dialog({
      title, body: h('div', {}, h('p', { class: 'msg' }, msg), inp),
      buttons: [{ text: '取消' }, { text: '確定', cls: 'primary', onclick: () => { v = inp.value; } }],
      onClose: () => res(v),
    });
  });

  /** 下拉選單（按鈕下方） */
  UI.menu = function (anchor, items) {
    UI.$$('.pop-menu').forEach((m) => m.remove());
    const m = h('div', { class: 'pop-menu', role: 'menu' });
    items.forEach((it) => {
      if (!it) { m.append(h('div', { class: 'sep' })); return; }
      if (it.hidden) return;
      m.append(h('button', { role: 'menuitem', disabled: it.disabled, onclick: () => { m.remove(); it.run(); } }, it.text));
    });
    document.body.append(m);
    const r = anchor.getBoundingClientRect();
    const w = m.offsetWidth;
    m.style.left = Math.max(6, Math.min(window.innerWidth - w - 6, r.left)) + 'px';
    m.style.top = r.bottom + 4 + 'px';
    setTimeout(() => {
      const off = (e) => { if (!m.contains(e.target)) { m.remove(); document.removeEventListener('mousedown', off, true); } };
      document.addEventListener('mousedown', off, true);
    }, 0);
    return m;
  };

  global.UI = UI;
})(window);
