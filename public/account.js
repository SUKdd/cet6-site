/* 昵称登录 + 云端存档 */
(function () {
  const AKEY = 'cet6:acct';
  const DKEY = 'cet6:v1';
  const WKEY = 'cet6:mywords';

  const btn = document.getElementById('acctBtn');
  const panel = document.getElementById('acctPanel');
  if (!btn || !panel) return;

  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const toast = (m) => { if (window.toast) window.toast(m); };

  let acct = null;
  try { acct = JSON.parse(localStorage.getItem(AKEY) || 'null'); } catch { acct = null; }
  if (!acct || typeof acct.nickname !== 'string' || !acct.nickname) acct = null;

  let pushTimer = null;

  const saveAcct = () => {
    if (acct) localStorage.setItem(AKEY, JSON.stringify(acct));
    else localStorage.removeItem(AKEY);
  };

  function snapshot() {
    let v = {}, words = [];
    try { v = JSON.parse(localStorage.getItem(DKEY) || '{}') || {}; } catch { v = {}; }
    try { words = JSON.parse(localStorage.getItem(WKEY) || '[]') || []; } catch { words = []; }
    return { v, words };
  }

  function isEmpty(s) {
    if (!s) return true;
    const noV = !s.v || Object.keys(s.v).length === 0;
    const noW = !s.words || s.words.length === 0;
    return noV && noW;
  }

  function apply(save) {
    localStorage.setItem(DKEY, JSON.stringify(save.v || {}));
    localStorage.setItem(WKEY, JSON.stringify(save.words || []));
  }

  function fmt(ts) {
    if (!ts) return '';
    const d = new Date(ts);
    const p = (n) => String(n).padStart(2, '0');
    return (d.getMonth() + 1) + '/' + d.getDate() + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
  }

  function api(method, url, body) {
    return fetch(url, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    }).then(async (r) => {
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.error || ('HTTP ' + r.status));
      return d;
    });
  }

  async function push(silent) {
    if (!acct) return;
    try {
      const d = await api('PUT', '/api/account/save', { nickname: acct.nickname, save: snapshot() });
      acct.syncedAt = d.updated_at;
      saveAcct();
      if (!silent) toast('已同步到云端');
      render();
    } catch (e) {
      if (!silent) toast('同步失败：' + e.message);
      else btn.textContent = '☁ ' + acct.nickname + ' !';
    }
  }

  function debouncedPush() {
    if (!acct) return;
    clearTimeout(pushTimer);
    pushTimer = setTimeout(() => push(true), 4000);
  }

  async function doLogin() {
    const input = panel.querySelector('#acctName');
    const msg = panel.querySelector('#acctMsg');
    const nickname = (input.value || '').trim();
    if (!nickname) { msg.textContent = '请输入昵称'; return; }
    const btnEl = panel.querySelector('#acctLogin');
    btnEl.disabled = true;
    try {
      const d = await api('POST', '/api/account', { nickname });
      acct = { nickname: d.nickname, syncedAt: 0 };
      saveAcct();
      if (d.save && !isEmpty(d.save)) {
        if (isEmpty(snapshot())) {
          apply(d.save);
          acct.syncedAt = d.updated_at || Date.now();
          saveAcct();
          toast('已恢复云端存档');
          setTimeout(() => location.reload(), 300);
          return;
        }
        renderConflict(d.save, d.updated_at);
        return;
      }
      await push(true);
      toast('注册成功，本机进度已存入云端');
      render();
    } catch (e) {
      msg.textContent = e.message;
      btnEl.disabled = false;
    }
  }

  function renderConflict(save, updatedAt) {
    panel.innerHTML =
      '<h4>云端已有存档</h4>' +
      '<p class="hint">' + esc(acct.nickname) + ' · 云端更新于 ' + fmt(updatedAt) +
      '<br>本机也有进度，选一个作为最终存档：</p>' +
      '<div class="row">' +
        '<button class="btn primary" id="acctUseCloud">恢复云端存档</button>' +
        '<button class="btn" id="acctUseLocal">用本机覆盖云端</button>' +
      '</div>' +
      '<p class="msg" id="acctMsg"></p>';
    panel.querySelector('#acctUseCloud').addEventListener('click', () => {
      apply(save);
      acct.syncedAt = updatedAt || Date.now();
      saveAcct();
      toast('已恢复云端存档');
      setTimeout(() => location.reload(), 300);
    });
    panel.querySelector('#acctUseLocal').addEventListener('click', () => push(false));
  }

  function render() {
    btn.textContent = acct ? ('☁ ' + acct.nickname) : '登录';
    if (!acct) {
      panel.innerHTML =
        '<h4>昵称登录 / 注册</h4>' +
        '<p class="hint">用昵称注册即可，不需要密码。换设备用同一个昵称登录就能恢复进度。</p>' +
        '<div class="row">' +
          '<input id="acctName" maxlength="20" placeholder="输入昵称" autocomplete="off">' +
          '<button class="btn primary" id="acctLogin">登录 / 注册</button>' +
        '</div>' +
        '<p class="msg" id="acctMsg"></p>';
      panel.querySelector('#acctLogin').addEventListener('click', doLogin);
      panel.querySelector('#acctName').addEventListener('keydown', (e) => { if (e.key === 'Enter') doLogin(); });
      return;
    }
    panel.innerHTML =
      '<h4>已登录：' + esc(acct.nickname) + '</h4>' +
      '<p class="hint">' + (acct.syncedAt ? '上次同步 ' + fmt(acct.syncedAt) : '尚未同步') + '</p>' +
      '<div class="row">' +
        '<button class="btn primary" id="acctSync">立即同步</button>' +
        '<button class="btn" id="acctPull">从云端恢复</button>' +
      '</div>' +
      '<div class="row">' +
        '<button class="btn" id="acctDel">删除存档</button>' +
        '<button class="btn" id="acctOut">退出登录</button>' +
      '</div>' +
      '<p class="msg" id="acctMsg"></p>';
    panel.querySelector('#acctSync').addEventListener('click', () => push(false));
    panel.querySelector('#acctPull').addEventListener('click', pull);
    panel.querySelector('#acctDel').addEventListener('click', del);
    panel.querySelector('#acctOut').addEventListener('click', () => {
      acct = null;
      saveAcct();
      render();
      toast('已退出登录（本机进度保留）');
    });
  }

  async function pull() {
    if (!acct) return;
    const msg = panel.querySelector('#acctMsg');
    try {
      const d = await api('POST', '/api/account', { nickname: acct.nickname });
      if (!d.save || isEmpty(d.save)) { msg.textContent = '云端还没有存档'; return; }
      if (!confirm('用云端存档覆盖本机进度？')) return;
      apply(d.save);
      acct.syncedAt = d.updated_at || Date.now();
      saveAcct();
      toast('已恢复云端存档');
      setTimeout(() => location.reload(), 300);
    } catch (e) {
      msg.textContent = '恢复失败：' + e.message;
    }
  }

  async function del() {
    if (!acct) return;
    if (!confirm('删除云端存档？本机当前进度不会被删除。')) return;
    const msg = panel.querySelector('#acctMsg');
    try {
      await api('DELETE', '/api/account/save?nickname=' + encodeURIComponent(acct.nickname));
      acct.syncedAt = 0;
      saveAcct();
      render();
      toast('云端存档已删除');
    } catch (e) {
      msg.textContent = '删除失败：' + e.message;
    }
  }

  btn.addEventListener('click', () => {
    const hidden = panel.classList.toggle('hidden');
    if (!hidden) {
      render();
      const input = panel.querySelector('#acctName');
      if (input) input.focus();
    }
  });

  document.addEventListener('mousedown', (e) => {
    if (panel.classList.contains('hidden')) return;
    if (panel.contains(e.target) || btn.contains(e.target)) return;
    panel.classList.add('hidden');
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') panel.classList.add('hidden');
  });

  // 供 app.js / translate.js 在本机进度变化时调用
  window.CET6_CLOUD = {
    onLocalChange() { debouncedPush(); },
  };

  render();

  // 已登录时启动校验：云端没存档就用本机补一份；云端比本机新则提示
  (async function boot() {
    if (!acct) return;
    try {
      const d = await api('POST', '/api/account', { nickname: acct.nickname });
      if (!d.exists) {
        if (!isEmpty(snapshot())) await push(true);
      } else if ((d.updated_at || 0) > (acct.syncedAt || 0) + 2000) {
        btn.textContent = '☁ ' + acct.nickname + ' •';
        toast('云端存档有更新，点右上角「☁ ' + acct.nickname + ' •」可恢复');
      }
    } catch (e) { /* 离线时静默 */ }
  })();
})();
