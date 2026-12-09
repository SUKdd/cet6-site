// 六级刷题站本地服务：静态文件 + 音频 + 划词翻译代理（避免浏览器跨域）+ 昵称云存档
const http = require('http');
const fs = require('fs');
const os = require('os');
const path = require('path');

const PORT = Number(process.env.PORT) || 8360;
const ROOT = path.join(__dirname, 'public');
const AUDIO_DIR = path.join('D:', 'CET6', 'pdf', '01_新东方10套_完整卷含听力');

/* ---------- 昵称云存档 ---------- */
const SAVE_DIR = path.join(process.env.TMPDIR || os.tmpdir(), 'cet6-saves');
const NICK_RE = /^[\u4e00-\u9fa5A-Za-z0-9_-]{2,20}$/;

const savePathOf = (nickname) =>
  path.join(SAVE_DIR, Buffer.from(nickname, 'utf8').toString('hex') + '.json');

function readAccount(nickname) {
  const f = savePathOf(nickname);
  if (!fs.existsSync(f)) return null;
  try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch { return null; }
}

function writeAccount(record) {
  fs.mkdirSync(SAVE_DIR, { recursive: true });
  const f = savePathOf(record.nickname);
  const tmp = f + '.' + process.pid + '.tmp';
  fs.writeFileSync(tmp, JSON.stringify(record));
  fs.renameSync(tmp, f);
}

function readBody(req, limit = 4 * 1024 * 1024) {
  return new Promise((resolve, reject) => {
    let size = 0;
    const chunks = [];
    req.on('data', (c) => {
      size += c.length;
      if (size > limit) { req.destroy(); reject(new Error('请求体过大')); return; }
      chunks.push(c);
    });
    req.on('end', () => {
      if (!chunks.length) return resolve({});
      try { resolve(JSON.parse(Buffer.concat(chunks).toString('utf8'))); } catch { reject(new Error('JSON 格式错误')); }
    });
    req.on('error', reject);
  });
}

const normNick = (v) => String(v == null ? '' : v).trim();

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.mp3': 'audio/mpeg',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
};

let vocabIndex = null;
function loadVocab() {
  if (vocabIndex) return vocabIndex;
  vocabIndex = new Map();
  const f = path.join(ROOT, 'data', 'vocab.json');
  if (fs.existsSync(f)) {
    for (const w of JSON.parse(fs.readFileSync(f, 'utf8'))) {
      vocabIndex.set(w.w.toLowerCase(), w);
    }
  }
  return vocabIndex;
}

function listPapers() {
  const out = [];
  for (const kind of ['real', 'mock']) {
    const dir = path.join(ROOT, 'data', kind);
    if (!fs.existsSync(dir)) continue;
    for (const name of fs.readdirSync(dir)) {
      if (!name.endsWith('.json')) continue;
      const d = JSON.parse(fs.readFileSync(path.join(dir, name), 'utf8'));
      const count = (d.listening || []).length
        + ((d.cloze || {}).questions || []).length
        + ((d.matching || {}).questions || []).length
        + (d.reading || []).reduce((n, p) => n + p.questions.length, 0);
      out.push({
        id: d.id,
        kind: d.kind,
        title: d.title,
        audio: d.audio || '',
        sections: {
          writing: !!d.writing,
          listening: (d.listening || []).length,
          cloze: ((d.cloze || {}).questions || []).length,
          matching: ((d.matching || {}).questions || []).length,
          reading: (d.reading || []).reduce((n, p) => n + p.questions.length, 0),
          translation: !!d.translation,
        },
        count,
      });
    }
  }
  out.sort((a, b) => (a.kind === b.kind ? a.id.localeCompare(b.id) : a.kind === 'real' ? -1 : 1));
  return out;
}

function sendJson(res, obj, status = 200) {
  const body = JSON.stringify(obj);
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
  });
  res.end(body);
}

async function getJson(url, timeout = 6000) {
  const r = await fetch(url, {
    signal: AbortSignal.timeout(timeout),
    headers: { 'User-Agent': 'Mozilla/5.0' },
  });
  if (!r.ok) throw new Error('HTTP ' + r.status);
  return r.json();
}

const isWord = (s) => /^[A-Za-z][A-Za-z'’\-]*$/.test(s);
const clean = (s) => String(s || '').replace(/<[^>]*>/g, '').replace(/\s+/g, ' ').trim();

async function lookupWord(q) {
  const result = { q, word: q, local: null, phonetic: '', audio: '', means: [], examples: [], synonyms: [], note: '' };
  const local = loadVocab().get(q.toLowerCase());
  if (local) result.local = local;

  try {
    const d = await getJson('https://dict-mobile.iciba.com/interface/index.php?c=word&m=index&type=json&word=' + encodeURIComponent(q));
    const msg = d.message || {};
    const sym = ((msg.baesInfo || {}).symbols || [])[0] || {};
    result.phonetic = sym.ph_en || sym.ph_am || '';
    result.audio = sym.ph_en_mp3 || sym.ph_am_mp3 || '';
    for (const p of ((msg.bidec || {}).parts || [])) {
      const text = clean((p.means || []).map((m) => m.word_mean).join('；'));
      if (text) result.means.push({ pos: p.part_name, text });
      for (const m of p.means || []) {
        for (const s of m.sentences || []) {
          if (s.en && result.examples.length < 3) result.examples.push({ en: s.en, cn: s.cn || '' });
        }
      }
    }
    for (const s of (msg.sentence || []).slice(0, 3)) {
      if (s.Network_en && result.examples.length < 5) {
        result.examples.push({ en: s.Network_en, cn: s.Network_cn || '' });
      }
    }
    for (const g of msg.synonym || []) {
      for (const m of g.means || []) {
        if (m.cis) result.synonyms.push(...m.cis);
      }
    }
    result.synonyms = [...new Set(result.synonyms)].slice(0, 8);
  } catch (e) {
    result.note = 'iciba: ' + e.message;
  }

  if (!result.means.length) {
    try {
      const d = await getJson('https://dict.youdao.com/suggest?num=3&ver=3.0&doctype=json&cache=false&le=en&q=' + encodeURIComponent(q));
      for (const e of (d.data || {}).entries || []) {
        if (e.explain) result.means.push({ pos: '', text: clean(e.explain) });
      }
    } catch (e) {
      result.note = (result.note ? result.note + ' | ' : '') + 'youdao: ' + e.message;
    }
  }
  return result;
}

async function lookupPhrase(q) {
  const result = { q, means: [], examples: [], note: '' };
  try {
    const d = await getJson('https://dict.youdao.com/jsonapi?doctype=json&q=' + encodeURIComponent(q));
    const wt = (d.web_trans || {})['web-translation'] || [];
    for (const item of wt.slice(0, 3)) {
      const value = clean((item.trans || []).map((t) => t.value).filter(Boolean).join('；'));
      if (value && !result.means.some((m) => m.text === value)) result.means.push({ pos: '', text: value });
    }
    const blng = (d.blng_sents_part || {})['sentence-pair'] || [];
    for (const s of blng.slice(0, 3)) {
      if (s.sentence) result.examples.push({ en: s.sentence, cn: s['sentence-translation'] || '' });
    }
  } catch (e) {
    result.note = 'youdao: ' + e.message;
  }
  if (!result.means.length) {
    const pair = /[\u4e00-\u9fff]/.test(q) ? 'zh-CN|en' : 'en|zh-CN';
    try {
      const d = await getJson('https://api.mymemory.translated.net/get?q=' + encodeURIComponent(q) + '&langpair=' + encodeURIComponent(pair));
      const t = (d.responseData || {}).translatedText;
      if (t) result.means.push({ pos: '', text: clean(t) });
    } catch (e) {
      result.note = (result.note ? result.note + ' | ' : '') + 'mymemory: ' + e.message;
    }
  }
  return result;
}

function serveFile(req, res, file) {
  const stat = fs.statSync(file);
  const type = MIME[path.extname(file).toLowerCase()] || 'application/octet-stream';
  const range = req.headers.range;
  if (range) {
    const m = /bytes=(\d*)-(\d*)/.exec(range);
    let start = m[1] ? parseInt(m[1], 10) : 0;
    let end = m[2] ? parseInt(m[2], 10) : stat.size - 1;
    if (Number.isNaN(start) || start >= stat.size) start = 0;
    if (Number.isNaN(end) || end >= stat.size) end = stat.size - 1;
    res.writeHead(206, {
      'Content-Type': type,
      'Content-Range': `bytes ${start}-${end}/${stat.size}`,
      'Accept-Ranges': 'bytes',
      'Content-Length': end - start + 1,
    });
    fs.createReadStream(file, { start, end }).pipe(res);
    return;
  }
  res.writeHead(200, {
    'Content-Type': type,
    'Content-Length': stat.size,
    'Accept-Ranges': 'bytes',
    'Cache-Control': 'no-cache',
  });
  fs.createReadStream(file).pipe(res);
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://localhost');
  const p = decodeURIComponent(url.pathname);

  try {
    if (p === '/api/papers') return sendJson(res, listPapers());
    if (p.startsWith('/api/paper/')) {
      const id = p.slice('/api/paper/'.length);
      for (const kind of ['real', 'mock']) {
        const f = path.join(ROOT, 'data', kind, id + '.json');
        if (fs.existsSync(f)) return serveFile(req, res, f);
      }
      return sendJson(res, { error: 'not found' }, 404);
    }
    if (p === '/api/vocab') {
      const f = path.join(ROOT, 'data', 'vocab.json');
      return fs.existsSync(f) ? serveFile(req, res, f) : sendJson(res, []);
    }
    if (p === '/api/account' && req.method === 'POST') {
      const body = await readBody(req);
      const nickname = normNick(body.nickname);
      if (!NICK_RE.test(nickname)) {
        return sendJson(res, { error: '昵称需 2-20 个字符，可用中英文、数字、下划线、短横线' }, 400);
      }
      const rec = readAccount(nickname);
      return sendJson(res, {
        nickname,
        exists: !!(rec && rec.save),
        updated_at: rec ? rec.updated_at || 0 : 0,
        save: rec ? rec.save || null : null,
      });
    }
    if (p === '/api/account/save' && req.method === 'PUT') {
      const body = await readBody(req);
      const nickname = normNick(body.nickname);
      if (!NICK_RE.test(nickname)) return sendJson(res, { error: '昵称不合法' }, 400);
      if (!body.save || typeof body.save !== 'object') return sendJson(res, { error: '存档内容缺失' }, 400);
      const prev = readAccount(nickname);
      const rec = {
        nickname,
        created_at: prev && prev.created_at ? prev.created_at : Date.now(),
        updated_at: Date.now(),
        save: body.save,
      };
      writeAccount(rec);
      return sendJson(res, { nickname, updated_at: rec.updated_at });
    }
    if (p === '/api/account/save' && req.method === 'DELETE') {
      const nickname = normNick(url.searchParams.get('nickname'));
      if (!NICK_RE.test(nickname)) return sendJson(res, { error: '昵称不合法' }, 400);
      const f = savePathOf(nickname);
      if (fs.existsSync(f)) fs.unlinkSync(f);
      return sendJson(res, { nickname, deleted: true });
    }
    if (p === '/api/dict') {
      const q = (url.searchParams.get('q') || '').trim();
      if (!q || q.length > 300) return sendJson(res, { error: 'bad query' }, 400);
      const r = isWord(q) ? await lookupWord(q) : await lookupPhrase(q);
      return sendJson(res, r);
    }
    if (p.startsWith('/audio/')) {
      const name = path.basename(p);
      for (const dir of [path.join(ROOT, 'audio'), AUDIO_DIR]) {
        const f = path.join(dir, name);
        if (fs.existsSync(f)) return serveFile(req, res, f);
      }
      return sendJson(res, { error: 'no audio' }, 404);
    }

    let rel = p === '/' ? '/index.html' : p;
    const file = path.normalize(path.join(ROOT, rel));
    if (!file.startsWith(ROOT)) return sendJson(res, { error: 'forbidden' }, 403);
    if (fs.existsSync(file) && fs.statSync(file).isFile()) return serveFile(req, res, file);
    res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
    res.end('404');
  } catch (e) {
    sendJson(res, { error: e.message }, 500);
  }
});

server.listen(PORT, () => {
  console.log('六级刷题站已启动： http://localhost:' + PORT);
});
