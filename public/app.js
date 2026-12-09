/* 六级刷题站主逻辑 */
(function () {
  const KEY = 'cet6:v1';
  const store = {
    get() {
      try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch { return {}; }
    },
    set(v) { localStorage.setItem(KEY, JSON.stringify(v)); },
  };
  let state = Object.assign({ answers: {}, graded: {}, drafts: {}, wrong: [], known: [], time: {} }, store.get());
  const save = () => {
    store.set(state);
    if (window.CET6_CLOUD) window.CET6_CLOUD.onLocalChange();
  };

  const cache = {};
  let papers = [];
  let paper = null;
  let tab = null;
  let timerId = null;

  const $ = (s, r) => (r || document).querySelector(s);
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  window.toast = function (msg) {
    const t = $('#toast');
    t.textContent = msg;
    t.classList.remove('hidden');
    clearTimeout(t._h);
    t._h = setTimeout(() => t.classList.add('hidden'), 1800);
  };

  const qKey = (type, no) => `${paper.id}|${type}|${no}`;
  const getAns = (type, no) => state.answers[qKey(type, no)] || '';
  const setAns = (type, no, v) => { state.answers[qKey(type, no)] = v; save(); };
  const isGraded = (type) => !!state.graded[`${paper.id}|${type}`];

  /* ---------- 视图切换 ---------- */
  function show(view) {
    for (const v of document.querySelectorAll('.view')) v.classList.add('hidden');
    $('#view-' + view).classList.remove('hidden');
    for (const b of document.querySelectorAll('.nav button')) {
      b.classList.toggle('active', b.dataset.view === view);
    }
    window.scrollTo(0, 0);
  }

  document.querySelector('.nav').addEventListener('click', (e) => {
    const v = e.target.dataset && e.target.dataset.view;
    if (!v) return;
    if (v === 'papers') loadPapers();
    if (v === 'wrong') renderWrong();
    if (v === 'words') renderWords();
    show(v);
  });
  $('#goHome').addEventListener('click', () => { loadPapers(); show('papers'); });

  /* ---------- 题库列表 ---------- */
  async function loadPapers() {
    const box = $('#view-papers');
    if (!papers.length) {
      box.innerHTML = '<div class="empty">加载中…</div>';
      papers = await (await fetch('/api/papers')).json();
    }
    renderPapers();
  }

  function statOf(p) {
    let done = 0, right = 0, total = p.count;
    for (const [k, v] of Object.entries(state.answers)) {
      if (!k.startsWith(p.id + '|') || !v) continue;
      done++;
    }
    return { done, total };
  }

  function renderPapers() {
    const box = $('#view-papers');
    box.innerHTML = '';
    const groups = [
      ['真题（2022-06 ~ 2026-06）', papers.filter((p) => p.kind === 'real')],
      ['模拟卷（新东方 10 套 · 含听力音频 / 环球青藤 3 套）', papers.filter((p) => p.kind !== 'real')],
    ];
    for (const [title, list] of groups) {
      if (!list.length) continue;
      const h = el('div', 'group-title');
      h.appendChild(el('h2', null, title));
      h.appendChild(el('span', 'hint', list.length + ' 套'));
      box.appendChild(h);
      const grid = el('div', 'papers');
      for (const p of list) {
        const card = el('div', 'paper-card');
        const t = el('div', 't');
        t.appendChild(el('span', null, p.title));
        if (p.audio) t.appendChild(el('span', 'chip', '有音频'));
        card.appendChild(t);
        const chips = el('div', 'chips');
        const s = p.sections;
        const defs = [['听力', s.listening], ['选词', s.cloze], ['匹配', s.matching], ['阅读', s.reading]];
        for (const [name, n] of defs) {
          chips.appendChild(el('span', n ? 'chip' : 'chip off', n ? `${name} ${n}` : name));
        }
        chips.appendChild(el('span', s.writing ? 'chip' : 'chip off', '写作'));
        chips.appendChild(el('span', s.translation ? 'chip' : 'chip off', '翻译'));
        card.appendChild(chips);
        const { done, total } = statOf(p);
        const bar = el('div', 'progress');
        const i = el('i');
        i.style.width = (total ? (done / total) * 100 : 0) + '%';
        bar.appendChild(i);
        card.appendChild(bar);
        const st = el('div', 'stat');
        st.appendChild(el('span', null, `已答 ${done}/${total}`));
        st.appendChild(el('span', null, state.time[p.id] ? `用时 ${fmtTime(state.time[p.id])}` : '未开始'));
        card.appendChild(st);
        card.addEventListener('click', () => openPaper(p.id));
        grid.appendChild(card);
      }
      box.appendChild(grid);
    }
  }

  const fmtTime = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;

  /* ---------- 打开试卷 ---------- */
  async function openPaper(id) {
    const box = $('#view-paper');
    box.innerHTML = '<div class="empty">加载中…</div>';
    show('paper');
    if (!cache[id]) cache[id] = await (await fetch('/api/paper/' + id)).json();
    paper = cache[id];
    const order = ['listening', 'cloze', 'matching', 'reading', 'writing', 'translation'];
    const names = { listening: '听力', cloze: '选词填空', matching: '段落匹配', reading: '仔细阅读', writing: '写作', translation: '汉译英' };
    const avail = order.filter((k) => {
      if (k === 'writing') return !!paper.writing;
      if (k === 'translation') return !!paper.translation;
      if (k === 'listening') return (paper.listening || []).length;
      if (k === 'cloze') return ((paper.cloze || {}).questions || []).length;
      if (k === 'matching') return ((paper.matching || {}).questions || []).length;
      if (k === 'reading') return (paper.reading || []).length;
      return false;
    });
    paper._tabs = avail.map((k) => [k, names[k]]);
    tab = avail[0];
    startTimer();
    renderPaper();
  }

  function startTimer() {
    clearInterval(timerId);
    timerId = setInterval(() => {
      state.time[paper.id] = (state.time[paper.id] || 0) + 1;
      const t = $('#timer');
      if (t) t.textContent = fmtTime(state.time[paper.id]);
      if (state.time[paper.id] % 10 === 0) save();
    }, 1000);
  }

  function renderPaper() {
    const box = $('#view-paper');
    box.innerHTML = '';
    const head = el('div', 'paper-head');
    head.appendChild(el('div', 'title', paper.title));
    const tm = el('div', 'timer');
    tm.id = 'timer';
    tm.textContent = fmtTime(state.time[paper.id] || 0);
    head.appendChild(tm);
    head.appendChild(el('div', 'spacer'));
    const back = el('button', 'btn', '返回题库');
    back.addEventListener('click', () => { clearInterval(timerId); save(); loadPapers(); show('papers'); });
    head.appendChild(back);
    box.appendChild(head);

    const tabs = el('div', 'tabs');
    for (const [k, name] of paper._tabs) {
      const b = el('button', k === tab ? 'active' : '');
      b.appendChild(document.createTextNode(name));
      if (isGraded(k)) b.appendChild(el('span', 'dot'));
      b.addEventListener('click', () => { tab = k; renderPaper(); });
      tabs.appendChild(b);
    }
    box.appendChild(tabs);

    const layout = el('div', 'layout');
    const main = el('div');
    main.id = 'qmain';
    const side = el('div', 'card sheet');
    side.id = 'qside';
    layout.appendChild(main);
    layout.appendChild(side);
    box.appendChild(layout);

    if (tab === 'listening') renderListening(main, side);
    else if (tab === 'cloze') renderCloze(main, side);
    else if (tab === 'matching') renderMatching(main, side);
    else if (tab === 'reading') renderReading(main, side);
    else if (tab === 'writing') renderWriting(main, side);
    else if (tab === 'translation') renderTranslation(main, side);
  }

  /* ---------- 通用题目渲染 ---------- */
  function optionBlock(q, type) {
    const wrap = el('div');
    const graded = isGraded(type);
    for (const k of ['A', 'B', 'C', 'D']) {
      if (!q.options[k]) continue;
      const lab = el('label', 'opt');
      const input = el('input');
      input.type = 'radio';
      input.name = qKey(type, q.no);
      input.value = k;
      input.checked = getAns(type, q.no) === k;
      input.disabled = graded;
      input.addEventListener('change', () => {
        setAns(type, q.no, k);
        for (const o of wrap.querySelectorAll('.opt')) o.classList.remove('sel');
        lab.classList.add('sel');
        refreshSheet();
      });
      lab.appendChild(input);
      lab.appendChild(document.createTextNode(k + ') ' + q.options[k]));
      if (getAns(type, q.no) === k) lab.classList.add('sel');
      if (graded) {
        if (k === q.answer) lab.classList.add('right');
        else if (getAns(type, q.no) === k) lab.classList.add('wrong');
      }
      wrap.appendChild(lab);
    }
    return wrap;
  }

  function explanation(q, type) {
    const graded = isGraded(type);
    if (!graded) return null;
    const mine = getAns(type, q.no);
    const box = el('div', 'exp');
    const head = el('div');
    const ok = mine === q.answer;
    const ans = el('span', 'ans ' + (ok ? 'ok' : 'bad'), `答案 ${q.answer}` + (mine ? `　你的答案 ${mine}` : '　未作答'));
    head.appendChild(ans);
    box.appendChild(head);
    if (q.explanation) {
      const body = el('div');
      body.innerHTML = esc(q.explanation).replace(/【([^】]+)】/g, '<span class="tag">【$1】</span>');
      box.appendChild(body);
    }
    return box;
  }

  function questionBlock(q, type, withStem) {
    const d = el('div', 'q');
    d.id = `q-${type}-${q.no}`;
    const stem = el('div', 'stem');
    stem.appendChild(el('span', 'no', q.no + '.'));
    if (withStem && q.stem) stem.appendChild(document.createTextNode(q.stem));
    d.appendChild(stem);
    d.appendChild(optionBlock(q, type));
    const e = explanation(q, type);
    if (e) d.appendChild(e);
    return d;
  }

  /* ---------- 侧栏答题卡 ---------- */
  function questionsOf(type) {
    if (type === 'listening') return paper.listening || [];
    if (type === 'cloze') return ((paper.cloze || {}).questions) || [];
    if (type === 'matching') return ((paper.matching || {}).questions) || [];
    if (type === 'reading') return (paper.reading || []).flatMap((p) => p.questions);
    return [];
  }

  function refreshSheet() {
    const side = $('#qside');
    if (!side) return;
    side.innerHTML = '';
    const qs = questionsOf(tab);
    if (!qs.length) {
      side.appendChild(el('div', 'hint', '本题型为输出型，无标准答案'));
      return;
    }
    side.appendChild(el('h3', null, '答题卡'));
    const grid = el('div', 'grid');
    const graded = isGraded(tab);
    for (const q of qs) {
      const c = el('div', 'cell', String(q.no));
      const mine = getAns(tab, q.no);
      if (graded) c.classList.add(mine === q.answer ? 'ok' : 'bad');
      else if (mine) c.classList.add('done');
      c.addEventListener('click', () => {
        const t = document.getElementById(`q-${tab}-${q.no}`);
        if (t) t.scrollIntoView({ behavior: 'smooth', block: 'center' });
      });
      grid.appendChild(c);
    }
    side.appendChild(grid);
    const res = el('div', 'result');
    if (graded) {
      let right = 0;
      for (const q of qs) if (getAns(tab, q.no) === q.answer) right++;
      res.textContent = `得分 ${right}/${qs.length}　正确率 ${Math.round((right / qs.length) * 100)}%`;
    } else {
      const done = qs.filter((q) => getAns(tab, q.no)).length;
      res.textContent = `已答 ${done}/${qs.length}`;
    }
    side.appendChild(res);
    const btn = el('button', 'btn primary', graded ? '重新作答' : '提交本部分');
    btn.style.marginTop = '12px';
    btn.style.width = '100%';
    btn.addEventListener('click', () => {
      if (graded) {
        delete state.graded[`${paper.id}|${tab}`];
        for (const q of qs) delete state.answers[qKey(tab, q.no)];
      } else {
        state.graded[`${paper.id}|${tab}`] = true;
        collectWrong();
      }
      save();
      renderPaper();
    });
    side.appendChild(btn);
  }

  function collectWrong() {
    for (const q of questionsOf(tab)) {
      const mine = getAns(tab, q.no);
      const k = `${paper.id}|${tab}|${q.no}`;
      state.wrong = state.wrong.filter((w) => `${w.pid}|${w.type}|${w.no}` !== k);
      if (mine && mine !== q.answer) {
        state.wrong.push({ pid: paper.id, type: tab, no: q.no, mine });
      }
    }
  }

  /* ---------- 听力 ---------- */
  function renderListening(main, side) {
    const c = el('div', 'card');
    c.appendChild(el('h3', null, 'Part II Listening Comprehension'));
    if (paper.audio) {
      const a = el('audio');
      a.controls = true;
      a.src = '/' + paper.audio;
      a.preload = 'none';
      c.appendChild(a);
      const tts = /^audio\/\d{4}-\d{2}-\d\.mp3$/.test(paper.audio);
      c.appendChild(el('div', 'hint', tts
        ? 'AI 合成听力（Edge 神经语音，男女声分角色，含题干朗读与答题停顿）。建议先做题再对答案。'
        : '官方音频。建议先做题再对答案。'));
    } else {
      const p = el('div', 'hint');
      p.innerHTML = '本套没有本地音频。真题听力原声可在 <a href="https://lazynote.cn/cet6" target="_blank" rel="noopener">lazynote.cn/cet6</a> 免费在线听（按套次查找）。';
      c.appendChild(p);
    }
    if (paper.sharedFrom) {
      const m = /^(\d{4})-(\d{2})-(\d)$/.exec(paper.sharedFrom);
      const name = m ? `${m[1]}年${Number(m[2])}月 第${m[3]}套` : paper.sharedFrom;
      c.appendChild(el('div', 'hint', `本套客观题与 ${name} 共用（题目相同），写作与翻译为独立题目。`));
    }
    main.appendChild(c);

    const qs = el('div', 'card');
    for (const q of paper.listening) qs.appendChild(questionBlock(q, 'listening', !!q.stem));
    main.appendChild(qs);

    if (paper.listeningScript && paper.listeningScript.length) {
      const det = el('details');
      det.className = 'card';
      det.appendChild(el('summary', null, '听力原文（分角色 + 逐段中译）'));
      const body = el('div', 'script');
      for (const run of paper.listeningScript) {
        body.appendChild(el('div', 'script-head',
          `Section ${run.section} · Questions ${run.from}-${run.to}`));
        for (const l of run.lines) {
          const row = el('div', 'script-line');
          row.appendChild(el('span', 'spk' + (l.speaker ? ' spk-' + l.speaker : ''), l.speaker || '·'));
          const tx = el('div', 'tx');
          tx.appendChild(el('div', 'en', l.text));
          if (l.cn) tx.appendChild(el('div', 'cn', l.cn));
          row.appendChild(tx);
          body.appendChild(row);
        }
      }
      det.appendChild(body);
      main.appendChild(det);
    } else if (paper.listeningTranscript) {
      const det = el('details');
      det.className = 'card';
      det.appendChild(el('summary', null, '听力原文（含逐段中译）'));
      const body = el('div', 'passage');
      body.style.fontSize = '14px';
      body.textContent = paper.listeningTranscript;
      det.appendChild(body);
      main.appendChild(det);
    }
    refreshSheet();
  }

  /* ---------- 选词填空 ---------- */
  function renderCloze(main, side) {
    const cz = paper.cloze;
    const c = el('div', 'card');
    c.appendChild(el('h3', null, 'Part III Section A 选词填空'));
    const pass = el('div', 'passage');
    const parts = cz.passage.split(/(__\d{2}__)/);
    for (const part of parts) {
      const m = /^__(\d{2})__$/.exec(part);
      if (!m) {
        if (part.trim()) pass.appendChild(el('span', null, part));
        continue;
      }
      const no = Number(m[1]);
      const b = el('button', 'blank');
      b.type = 'button';
      b.dataset.no = no;
      b.id = `q-cloze-${no}`;
      const letter = getAns('cloze', no);
      b.textContent = letter ? `${letter}) ${cz.bank[letter]}` : `__${no}__`;
      if (letter) b.classList.add('filled');
      if (isGraded('cloze')) {
        const right = (cz.questions.find((q) => q.no === no) || {}).answer;
        b.classList.add(letter === right ? 'right' : 'wrong');
      }
      b.addEventListener('click', () => {
        if (isGraded('cloze')) return;
        for (const x of pass.querySelectorAll('.blank')) x.classList.remove('active');
        b.classList.add('active');
      });
      pass.appendChild(b);
    }
    c.appendChild(pass);

    const bank = el('div', 'bank');
    for (const [letter, word] of Object.entries(cz.bank)) {
      const btn = el('button', null, `${letter}) ${word}`);
      if (isLetterUsed(letter)) btn.classList.add('used');
      btn.disabled = isGraded('cloze');
      btn.addEventListener('click', () => {
        const act = pass.querySelector('.blank.active');
        if (!act) { window.toast('先点一个空，再点词库里的词'); return; }
        const no = Number(act.dataset.no);
        setAns('cloze', no, letter);
        renderPaper();
      });
      bank.appendChild(btn);
    }
    c.appendChild(bank);
    c.appendChild(el('div', 'hint', '点空位选中，再点词库填入；再点一次空位可取消选中'));
    main.appendChild(c);

    if (isGraded('cloze')) {
      const ex = el('div', 'card');
      ex.appendChild(el('h3', null, '逐空解析'));
      for (const q of cz.questions) {
        const d = el('div', 'q');
        d.appendChild(el('div', 'stem', `${q.no}. ${cz.bank[q.answer] || ''}`));
        const e = explanation(q, 'cloze');
        if (e) d.appendChild(e);
        ex.appendChild(d);
      }
      main.appendChild(ex);
    }
    refreshSheet();

    function isLetterUsed(letter) {
      return cz.questions.some((q) => getAns('cloze', q.no) === letter);
    }
  }

  /* ---------- 段落匹配 ---------- */
  function renderMatching(main, side) {
    const m = paper.matching;
    const c = el('div', 'card');
    c.appendChild(el('h3', null, 'Part III Section B 段落匹配'));
    if (m.title) c.appendChild(el('h3', null, m.title));
    const labels = m.paragraphs.map((p) => p.label);
    for (const p of m.paragraphs) {
      const row = el('div', 'para');
      row.appendChild(el('div', 'lab', p.label + ')'));
      row.appendChild(el('div', null, p.text));
      c.appendChild(row);
    }
    main.appendChild(c);

    const sc = el('div', 'card');
    sc.appendChild(el('h3', null, '陈述句'));
    const graded = isGraded('matching');
    for (const q of m.questions) {
      const row = el('div', 'stmt');
      row.id = `q-matching-${q.no}`;
      const left = el('div');
      left.appendChild(el('span', 'no', q.no + '.'));
      left.appendChild(document.createTextNode(q.statement));
      row.appendChild(left);
      const sel = el('select');
      sel.appendChild(new Option('—', ''));
      for (const l of labels) sel.appendChild(new Option(l, l));
      sel.value = getAns('matching', q.no);
      sel.disabled = graded;
      sel.addEventListener('change', () => { setAns('matching', q.no, sel.value); refreshSheet(); });
      row.appendChild(sel);
      const e = explanation(q, 'matching');
      if (e) {
        row.style.gridTemplateColumns = '1fr 96px';
        const full = el('div');
        full.style.gridColumn = '1 / -1';
        full.appendChild(e);
        row.appendChild(full);
      }
      sc.appendChild(row);
    }
    main.appendChild(sc);
    refreshSheet();
  }

  /* ---------- 仔细阅读 ---------- */
  function renderReading(main, side) {
    for (const part of paper.reading) {
      const c = el('div', 'card');
      c.appendChild(el('h3', null, part.title));
      const p = el('div', 'passage');
      p.textContent = part.passage;
      c.appendChild(p);
      main.appendChild(c);
      const qc = el('div', 'card');
      for (const q of part.questions) qc.appendChild(questionBlock(q, 'reading', true));
      main.appendChild(qc);
    }
    refreshSheet();
  }

  /* ---------- 写作 ---------- */
  function renderWriting(main, side) {
    const w = paper.writing;
    const c = el('div', 'card');
    c.appendChild(el('h3', null, 'Part I Writing'));
    const p = el('div', 'passage');
    p.textContent = w.prompt;
    c.appendChild(p);
    main.appendChild(c);

    const d = el('div', 'card');
    d.appendChild(el('h3', null, '你的作文'));
    const ta = el('textarea', 'answer');
    ta.placeholder = '在这里写，写完再看范文…';
    ta.value = state.drafts[paper.id + '|writing'] || '';
    const cnt = el('div', 'hint');
    const upd = () => {
      const n = ta.value.trim() ? ta.value.trim().split(/\s+/).length : 0;
      cnt.textContent = `词数 ${n}（要求 150–200）`;
      state.drafts[paper.id + '|writing'] = ta.value;
      save();
    };
    ta.addEventListener('input', upd);
    d.appendChild(ta);
    d.appendChild(cnt);
    upd();
    main.appendChild(d);

    const m = el('div', 'card');
    const btn = el('button', 'btn primary', '看参考范文与解析');
    const body = el('div');
    body.className = 'hidden';
    btn.addEventListener('click', () => {
      body.classList.toggle('hidden');
      btn.textContent = body.classList.contains('hidden') ? '看参考范文与解析' : '收起';
    });
    m.appendChild(btn);
    body.appendChild(el('h3', null, '参考范文'));
    const mp = el('div', 'passage');
    mp.textContent = w.model || '（本套未提供范文）';
    body.appendChild(mp);
    if (w.analysis) {
      body.appendChild(el('h3', null, '解析'));
      const ap = el('div', 'exp');
      ap.innerHTML = esc(w.analysis).replace(/【([^】]+)】/g, '<span class="tag">【$1】</span>');
      body.appendChild(ap);
    }
    m.appendChild(body);
    main.appendChild(m);
    refreshSheet();
  }

  /* ---------- 汉译英 ---------- */
  function renderTranslation(main, side) {
    const t = paper.translation;
    const c = el('div', 'card');
    c.appendChild(el('h3', null, 'Part IV Translation'));
    const p = el('div', 'passage');
    p.style.fontFamily = 'var(--sans)';
    p.textContent = t.source;
    c.appendChild(p);
    main.appendChild(c);

    const d = el('div', 'card');
    d.appendChild(el('h3', null, '你的译文'));
    const ta = el('textarea', 'answer');
    ta.placeholder = '在这里写，写完再看参考译文…';
    ta.value = state.drafts[paper.id + '|translation'] || '';
    ta.addEventListener('input', () => { state.drafts[paper.id + '|translation'] = ta.value; save(); });
    d.appendChild(ta);
    main.appendChild(d);

    const m = el('div', 'card');
    const btn = el('button', 'btn primary', '看参考译文与解析');
    const body = el('div');
    body.className = 'hidden';
    btn.addEventListener('click', () => {
      body.classList.toggle('hidden');
      btn.textContent = body.classList.contains('hidden') ? '看参考译文与解析' : '收起';
    });
    m.appendChild(btn);
    body.appendChild(el('h3', null, '参考译文'));
    const rp = el('div', 'passage');
    rp.textContent = t.reference || '（本套未提供参考译文）';
    body.appendChild(rp);
    if (t.analysis) {
      body.appendChild(el('h3', null, '逐句解析'));
      const ap = el('div', 'exp');
      ap.innerHTML = esc(t.analysis).replace(/【([^】]+)】/g, '<span class="tag">【$1】</span>');
      body.appendChild(ap);
    }
    m.appendChild(body);
    main.appendChild(m);
    refreshSheet();
  }

  /* ---------- 错题本 ---------- */
  async function renderWrong() {
    const box = $('#view-wrong');
    box.innerHTML = '';
    const h = el('div', 'group-title');
    h.appendChild(el('h2', null, '错题本'));
    h.appendChild(el('span', 'hint', state.wrong.length + ' 题'));
    box.appendChild(h);
    if (!state.wrong.length) {
      box.appendChild(el('div', 'empty', '还没有错题。提交某个部分后，答错的题会自动收进来。'));
      return;
    }
    const ids = [...new Set(state.wrong.map((w) => w.pid))];
    for (const id of ids) {
      if (!cache[id]) cache[id] = await (await fetch('/api/paper/' + id)).json();
    }
    const byPaper = {};
    for (const w of state.wrong) (byPaper[w.pid] = byPaper[w.pid] || []).push(w);
    for (const [pid, list] of Object.entries(byPaper)) {
      const p = cache[pid];
      const c = el('div', 'card');
      c.appendChild(el('h3', null, p.title));
      for (const w of list) {
        const qs = questionsOfType(p, w.type);
        const q = qs.find((x) => x.no === w.no);
        if (!q) continue;
        const d = el('div', 'q');
        d.id = `w-${pid}-${w.type}-${w.no}`;
        const stem = el('div', 'stem');
        stem.appendChild(el('span', 'no', w.no + '.'));
        stem.appendChild(document.createTextNode(w.type === 'matching' ? q.statement : (q.stem || '')));
        d.appendChild(stem);
        if (q.options) {
          for (const k of ['A', 'B', 'C', 'D']) {
            if (!q.options[k]) continue;
            const lab = el('div', 'opt' + (k === q.answer ? ' right' : (k === w.mine ? ' wrong' : '')));
            lab.textContent = k + ') ' + q.options[k];
            d.appendChild(lab);
          }
        }
        if (w.type === 'cloze') {
          d.appendChild(el('div', 'hint', '正确答案：' + q.answer + ') ' + (p.cloze.bank[q.answer] || '')));
        }
        if (w.type === 'matching') {
          d.appendChild(el('div', 'hint', `正确答案：${q.answer}　你的答案：${w.mine || '未作答'}`));
        }
        if (q.explanation) {
          const e = el('div', 'exp');
          e.innerHTML = esc(q.explanation).replace(/【([^】]+)】/g, '<span class="tag">【$1】</span>');
          d.appendChild(e);
        }
        const rm = el('button', 'btn', '移出错题本');
        rm.addEventListener('click', () => {
          state.wrong = state.wrong.filter((x) => !(x.pid === w.pid && x.type === w.type && x.no === w.no));
          save();
          renderWrong();
        });
        d.appendChild(rm);
        c.appendChild(d);
      }
      box.appendChild(c);
    }
  }

  function questionsOfType(p, type) {
    if (type === 'listening') return p.listening || [];
    if (type === 'cloze') return ((p.cloze || {}).questions) || [];
    if (type === 'matching') return ((p.matching || {}).questions) || [];
    if (type === 'reading') return (p.reading || []).flatMap((x) => x.questions);
    return [];
  }

  /* ---------- 单词本 ---------- */
  let vocab = null;
  async function renderWords() {
    const box = $('#view-words');
    box.innerHTML = '';
    if (!vocab) {
      box.innerHTML = '<div class="empty">加载中…</div>';
      vocab = await (await fetch('/api/vocab')).json();
    }
    const mine = JSON.parse(localStorage.getItem('cet6:mywords') || '[]');
    const all = [...mine.map((m) => ({ w: m.w, d: m.d, lv: '生词', mine: true })), ...vocab];
    const h = el('div', 'group-title');
    h.appendChild(el('h2', null, '单词本'));
    h.appendChild(el('span', 'hint', `${all.length} 词 · 真题高频词 + 我划词收藏的生词`));
    box.appendChild(h);

    const tools = el('div', 'words-tools');
    const search = el('input');
    search.placeholder = '搜索单词或释义…';
    const lv = el('select');
    for (const v of ['全部', '生词', 'A1', 'A2', 'B1', 'B2', 'C1', 'C2']) lv.appendChild(new Option(v, v));
    const hideKnown = el('label', 'switch');
    const cb = el('input');
    cb.type = 'checkbox';
    hideKnown.appendChild(cb);
    hideKnown.appendChild(el('span', null, '隐藏已掌握'));
    tools.appendChild(search);
    tools.appendChild(lv);
    tools.appendChild(hideKnown);
    box.appendChild(tools);

    const list = el('div', 'word-list');
    box.appendChild(list);

    const known = new Set(state.known);
    function draw() {
      list.innerHTML = '';
      const kw = search.value.trim().toLowerCase();
      const pick = lv.value;
      let n = 0;
      for (const w of all) {
        if (pick !== '全部' && w.lv !== pick) continue;
        if (kw && !w.w.toLowerCase().includes(kw) && !(w.d || '').toLowerCase().includes(kw)) continue;
        if (cb.checked && known.has(w.w.toLowerCase())) continue;
        if (n++ > 400) break;
        const d = el('div', 'word' + (known.has(w.w.toLowerCase()) ? ' known' : '') + (w.mine ? ' mine' : ''));
        d.appendChild(el('span', 'lv', w.lv));
        d.appendChild(el('div', 'w', w.w));
        d.appendChild(el('div', 'd', w.d || '（点击查询释义）'));
        d.title = '点击切换「已掌握」；双击查询在线释义';
        d.addEventListener('click', () => {
          const k = w.w.toLowerCase();
          if (known.has(k)) { known.delete(k); state.known = state.known.filter((x) => x !== k); }
          else { known.add(k); state.known.push(k); }
          save();
          draw();
        });
        d.addEventListener('dblclick', () => {
          window.open('https://dict.youdao.com/search?q=' + encodeURIComponent(w.w), '_blank');
        });
        list.appendChild(d);
      }
      if (!n) list.appendChild(el('div', 'empty', '没有匹配的单词'));
    }
    search.addEventListener('input', draw);
    lv.addEventListener('change', draw);
    cb.addEventListener('change', draw);
    draw();
  }

  loadPapers();
})();
