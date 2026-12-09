/* 划词翻译 + 右键跳转 */
(function () {
  const popup = document.getElementById('selPopup');
  const menu = document.getElementById('ctxMenu');
  const toggle = document.getElementById('toggleSel');
  const store = {
    get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
    set(k, v) { localStorage.setItem(k, JSON.stringify(v)); },
  };
  const MYWORDS = 'cet6:mywords';

  const SITES = [
    ['有道词典', 'https://dict.youdao.com/search?q='],
    ['必应词典', 'https://cn.bing.com/dict/search?q='],
    ['柯林斯词典', 'https://www.collinsdictionary.com/dictionary/english/'],
    ['扇贝单词', 'https://web.shanbay.com/word?word='],
    ['百度翻译', 'https://fanyi.baidu.com/#en/zh/'],
    ['DeepL 翻译', 'https://www.deepl.com/translator#en/zh/'],
    ['Google 翻译', 'https://translate.google.com/?sl=en&tl=zh-CN&text='],
  ];

  let lastText = '';
  let reqId = 0;

  function esc(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function inEditable(node) {
    let el = node && node.nodeType === 3 ? node.parentElement : node;
    while (el) {
      if (el.tagName === 'TEXTAREA' || el.tagName === 'INPUT' || el.isContentEditable) return true;
      el = el.parentElement;
    }
    return false;
  }

  function hidePopup() { popup.classList.add('hidden'); lastText = ''; }
  function hideMenu() { menu.classList.add('hidden'); }

  function place(el, rect) {
    const top = window.scrollY + rect.bottom + 8;
    const left = Math.min(
      window.scrollX + rect.left,
      window.scrollX + document.documentElement.clientWidth - el.offsetWidth - 12
    );
    el.style.top = Math.max(top, window.scrollY + 8) + 'px';
    el.style.left = Math.max(left, 8) + 'px';
  }

  function render(data, text) {
    const isWord = !!data.word;
    let html = '';
    if (data.local) {
      html += `<span class="lv">真题高频 ${esc(data.local.lv)}</span>`;
    }
    html += `<div><span class="w">${esc(data.word || text)}</span>` +
      (data.phonetic ? `<span class="ph">/${esc(data.phonetic)}/</span>` : '') + '</div>';
    if (data.local && data.local.d) {
      html += `<div class="m"><b>本库</b>${esc(data.local.d)}</div>`;
    }
    for (const m of (data.means || []).slice(0, 4)) {
      html += `<div class="m">${m.pos ? `<b>${esc(m.pos)}</b>` : ''}${esc(m.text)}</div>`;
    }
    for (const e of (data.examples || []).slice(0, 2)) {
      html += `<div class="ex">${esc(e.en)}${e.cn ? '<br>' + esc(e.cn) : ''}</div>`;
    }
    if (data.synonyms && data.synonyms.length) {
      html += `<div class="ex">同义词：${esc(data.synonyms.join(', '))}</div>`;
    }
    if (!data.means || !data.means.length) {
      html += `<div class="ex">${esc(data.note || '没查到释义，右键可跳转词典网站')}</div>`;
    }
    html += '<div class="foot">' +
      '<button data-act="add">加入生词本</button>' +
      '<button data-act="youdao">有道</button>' +
      '<button data-act="bing">必应</button>' +
      '<span>右键看更多</span></div>';
    popup.innerHTML = html;
    popup.dataset.text = text;
  }

  async function lookup(text, rect) {
    const id = ++reqId;
    popup.innerHTML = '<div class="ex">查询中…</div>';
    popup.classList.remove('hidden');
    place(popup, rect);
    try {
      const r = await fetch('/api/dict?q=' + encodeURIComponent(text));
      const data = await r.json();
      if (id !== reqId) return;
      render(data, text);
      place(popup, rect);
    } catch (e) {
      if (id !== reqId) return;
      popup.innerHTML = '<div class="ex">查询失败，请确认本地服务在运行</div>';
    }
  }

  function currentSelection() {
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed) return null;
    const text = sel.toString().trim().replace(/\s+/g, ' ');
    if (!text || text.length > 300) return null;
    if (inEditable(sel.anchorNode)) return null;
    const range = sel.getRangeAt(0);
    const rect = range.getBoundingClientRect();
    if (!rect.width && !rect.height) return null;
    return { text, rect };
  }

  document.addEventListener('mouseup', (e) => {
    if (!toggle.checked) return;
    if (popup.contains(e.target) || menu.contains(e.target)) return;
    setTimeout(() => {
      const s = currentSelection();
      if (!s) { hidePopup(); return; }
      if (s.text === lastText) return;
      lastText = s.text;
      lookup(s.text, s.rect);
    }, 10);
  });

  document.addEventListener('mousedown', (e) => {
    if (!popup.contains(e.target)) hidePopup();
    if (!menu.contains(e.target)) hideMenu();
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { hidePopup(); hideMenu(); }
  });

  window.addEventListener('scroll', () => { hidePopup(); hideMenu(); }, true);

  popup.addEventListener('click', (e) => {
    const act = e.target.dataset && e.target.dataset.act;
    if (!act) return;
    const text = popup.dataset.text || '';
    if (act === 'add') {
      const list = store.get(MYWORDS, []);
      if (!list.some((w) => w.w.toLowerCase() === text.toLowerCase())) {
        list.unshift({ w: text, d: '', mine: true });
        store.set(MYWORDS, list);
        if (window.CET6_CLOUD) window.CET6_CLOUD.onLocalChange();
      }
      if (window.toast) window.toast('已加入生词本：' + text);
    } else if (act === 'youdao') {
      window.open('https://dict.youdao.com/search?q=' + encodeURIComponent(text), '_blank');
    } else if (act === 'bing') {
      window.open('https://cn.bing.com/dict/search?q=' + encodeURIComponent(text), '_blank');
    }
  });

  document.addEventListener('contextmenu', (e) => {
    const sel = window.getSelection();
    const text = sel ? sel.toString().trim().replace(/\s+/g, ' ') : '';
    if (!text || text.length > 300 || inEditable(sel.anchorNode)) return;
    e.preventDefault();
    hidePopup();
    let html = `<div class="head">${esc(text)}</div>`;
    for (const [name, base] of SITES) {
      html += `<a href="${base}${encodeURIComponent(text)}" target="_blank" rel="noopener">${name}</a>`;
    }
    html += '<div class="sep"></div>' +
      '<button data-act="copy">复制</button>' +
      '<button data-act="add">加入生词本</button>';
    menu.innerHTML = html;
    menu.classList.remove('hidden');
    const x = Math.min(e.pageX, window.scrollX + document.documentElement.clientWidth - menu.offsetWidth - 12);
    const y = Math.min(e.pageY, window.scrollY + document.documentElement.clientHeight - menu.offsetHeight - 12);
    menu.style.left = Math.max(x, 8) + 'px';
    menu.style.top = Math.max(y, 8) + 'px';
  });

  menu.addEventListener('click', (e) => {
    const act = e.target.dataset && e.target.dataset.act;
    if (!act) return;
    const text = (window.getSelection() || '').toString().trim();
    if (act === 'copy') {
      navigator.clipboard && navigator.clipboard.writeText(text);
      if (window.toast) window.toast('已复制');
    } else if (act === 'add') {
      const list = store.get(MYWORDS, []);
      if (text && !list.some((w) => w.w.toLowerCase() === text.toLowerCase())) {
        list.unshift({ w: text, d: '', mine: true });
        store.set(MYWORDS, list);
        if (window.CET6_CLOUD) window.CET6_CLOUD.onLocalChange();
      }
      if (window.toast) window.toast('已加入生词本：' + text);
    }
    hideMenu();
  });
})();
