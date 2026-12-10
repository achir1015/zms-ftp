/* 格式化小工具：檔案大小、時間、路徑 */
(function (global) {
  'use strict';
  const F = {};
  F.size = (n) => {
    n = Number(n || 0);
    if (n < 1024) return n + ' B';
    const u = ['KB', 'MB', 'GB', 'TB'];
    let i = -1;
    do { n /= 1024; i++; } while (n >= 1024 && i < u.length - 1);
    return (n >= 100 ? n.toFixed(0) : n.toFixed(1)) + ' ' + u[i];
  };
  const BS = String.fromCharCode(92);
  const TRAIL = new RegExp('[' + BS + BS + '/]+$');
  const SEP = new RegExp('[' + BS + BS + '/]');
  F.base = (p) => String(p || '').replace(TRAIL, '').split(SEP).pop();
  F.dir = (p) => { const s = String(p || '').replace(TRAIL, ''); const i = Math.max(s.lastIndexOf(BS), s.lastIndexOf('/')); return i > 0 ? s.slice(0, i) : s; };
  F.join = (a, b) => (a ? a.replace(TRAIL, '') + BS + b : b);
  F.BS = BS;
  F.pct = (d, t) => (t ? Math.max(0, Math.min(100, Math.round((d * 100) / t))) : 0);
  F.icon = (name, isDir) => {
    if (isDir) return '📁';
    if (isDir !== false && !/\.[A-Za-z0-9]{1,5}$/.test(F.base(name))) return '📁';
    const e = (String(name).split('.').pop() || '').toLowerCase();
    if (/^(zip|zipx|7z|rar|tar|gz|tgz|bz2|xz|zst|lz4|wim|cab|iso|arj|lzh|alz|egg|001)$/.test(e)) return '🗜️';
    if (/^(jpg|jpeg|png|gif|webp|bmp|svg|tif|tiff|heic|ico)$/.test(e)) return '🖼️';
    if (/^(mp4|mov|avi|mkv|wmv|webm|m4v|flv)$/.test(e)) return '🎞️';
    if (/^(mp3|wav|flac|aac|m4a|ogg)$/.test(e)) return '🎵';
    if (e === 'pdf') return '📕';
    if (/^(doc|docx|odt|rtf)$/.test(e)) return '📘';
    if (/^(xls|xlsx|csv|ods)$/.test(e)) return '📗';
    if (/^(ppt|pptx|odp)$/.test(e)) return '📙';
    if (/^(exe|msi|bat|cmd|com|scr|ps1|vbs|js|jar|lnk)$/.test(e)) return '⚙️';
    if (/^(txt|md|log|json|xml|ini|html|htm|css|py)$/.test(e)) return '📄';
    return '📄';
  };
  F.status = {
    queued: ['排隊中', ''], running: ['執行中', 'run'], done: ['完成', 'ok'], failed: ['失敗', 'bad'], cancelled: ['已取消', ''],
    need_password: ['需要密碼', 'warn'], blocked: ['掃毒擋下', 'bad'], infected: ['發現病毒', 'bad'], partial: ['部分失敗', 'warn'],
    clean: ['乾淨', 'ok'], suspicious: ['可疑', 'warn'], error: ['無法檢查', ''], skipped: ['略過', ''],
    scheduled: ['已排定', ''], paused: ['暫停', 'warn'], waiting: ['等待來源', 'warn'], pending: ['等待', ''], scanning: ['掃毒中', 'run'],
    copying: ['複製中', 'run'], checking: ['匯入後掃毒', 'run'], missing: ['來源消失', 'warn'], ok: ['成功', 'ok'], incomplete: ['中斷', 'warn'],
  };
  F.speed = (bps) => F.size(bps) + '/s';
  F.dur = (s) => { s = Math.max(0, Math.round(s || 0)); if (s < 60) return s + ' 秒'; if (s < 3600) return Math.floor(s / 60) + ' 分 ' + (s % 60) + ' 秒'; return Math.floor(s / 3600) + ' 小時 ' + Math.floor((s % 3600) / 60) + ' 分'; };
  F.OPS = { login: '🔑 登入', logout: '🚪 離開', fail: '⛔ 登入失敗', upload: '⬆️ 上傳', download: '⬇️ 下載', delete: '🗑 刪除', mkdir: '📁 建資料夾', rename: '✏️ 改名', blocked: '🚫 被擋' };
  F.pill = (st) => { const s = F.status[st] || [st, '']; return global.UI.h('span', { class: 'pill ' + s[1] }, s[0]); };
  global.F = F;
})(window);
