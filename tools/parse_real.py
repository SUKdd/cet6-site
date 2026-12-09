# -*- coding: utf-8 -*-
"""把懒笔记版六级真题 PDF 解析成题库 JSON + 高频词表。"""
import fitz, re, json, os, glob, sys

SRC = r'D:\CET6\pdf'
OUT = r'D:\CET6\site\public\data\real'
VOCAB_OUT = r'D:\CET6\site\public\data\vocab.json'

DROP = re.compile(r'(懒笔记|lazynote|english-exam|录音原声不在纸面|真题卷第\d+套)')
CJK = re.compile(r'[\u4e00-\u9fff]')

SEC_KEYS = [
    ('writing', '写作题和范文'),
    ('listening', '听力题和解析'),
    ('cloze', '选词填空题和解析'),
    ('matching', '信息匹配题和解析'),
    ('reading', '阅读理解题和解析'),
    ('translation', '汉译英'),
    ('sentences', '句子精讲'),
    ('vocab', '真题高频词'),
]

ANCHOR = {
    'listening': r'(?m)^\s*(\d{1,2})\.\s*A\)',
    'reading': r'(?m)^\s*(\d{1,2})\.\s+[A-Z]',
    'matching': r'(?m)^\s*(\d{1,2})\.\s+[A-Z]',
    'cloze': r'(?m)^\s*(\d{2})\.\s+\S',
}


def clean_lines(t):
    return '\n'.join(l for l in t.split('\n') if not DROP.search(l))


def tidy(t):
    t = re.sub(r'[ \t\u2002\u2003]+', ' ', t)
    t = re.sub(r'\n\s*\n+', '\n', t)
    return t.strip()


def para_join(t):
    """把 PDF 折行合并成段落。"""
    lines = [re.sub(r'[ \t\u2002\u2003]{2,}', ' ', l).strip() for l in t.split('\n')]
    out, buf = [], ''
    for l in lines:
        if not l:
            if buf:
                out.append(buf); buf = ''
            continue
        if buf:
            if buf.endswith('-') and l[:1].islower():
                buf = buf[:-1] + l
            else:
                buf += ' ' + l
        else:
            buf = l
    if buf:
        out.append(buf)
    return '\n'.join(out)


def parse_mcq(text, lo, hi):
    """解析选择题。带 A) 的是无题干题（听力），否则首行是题干。"""
    qs, cur, curkey = [], None, None
    for raw in text.split('\n'):
        s = raw.strip()
        if not s:
            continue
        m = re.match(r'^(\d{1,2})[\.．]\s*(.*)$', s)
        if m and lo <= int(m.group(1)) <= hi:
            no, rest = int(m.group(1)), m.group(2).strip()
            if re.match(r'^A\)', rest):
                cur = {'no': no, 'options': {'A': rest[2:].strip()}}
                curkey = 'A'
            else:
                cur = {'no': no, 'stem': rest, 'options': {}}
                curkey = 'stem'
            qs.append(cur)
            continue
        m2 = re.match(r'^([A-D])\)\s*(.*)$', s)
        if m2 and cur is not None:
            cur['options'][m2.group(1)] = m2.group(2).strip()
            curkey = m2.group(1)
            continue
        if cur is not None and curkey:
            if re.match(r'^(Questions|Section|Part|Directions|Passage)', s):
                cur = None
                continue
            cur[curkey] = (cur.get(curkey, '') + ' ' + s).strip()
    return qs


def extract_answers(text, anchor):
    ms = list(re.finditer(r'【答案】\s*([A-Z])\s*\)?', text))
    res = []
    prev_no = 0
    for i, m in enumerate(ms):
        prev = ms[i - 1].end() if i else 0
        nxt = ms[i + 1].start() if i + 1 < len(ms) else len(text)
        head = text[prev:m.start()]
        no = None
        for a in re.finditer(anchor, head):
            if int(a.group(1)) > prev_no:
                no = int(a.group(1))
                break
        if no is None:
            for a in re.finditer(anchor, head):
                no = int(a.group(1))
        body = text[m.end():nxt]
        cut = None
        for a in re.finditer(anchor, body):
            if no is None or int(a.group(1)) > no:
                cut = a
                break
        if cut:
            body = body[:cut.start()]
        res.append({'no': no, 'answer': m.group(1), 'explanation': tidy(body)})
        if no:
            prev_no = no
    return res


def parse_paper(paper):
    out = {}
    def idx(pat):
        m = re.search(pat, paper)
        return m.start() if m else -1

    i1 = idx(r'Part\s+I\b[\s\S]{0,60}?Writing')
    i2 = idx(r'Part\s+II\b[\s\S]{0,60}?Listening')
    i3 = idx(r'Part\s+III\b[\s\S]{0,60}?Reading')
    i4 = idx(r'Part\s+IV\b[\s\S]{0,60}?Translation')

    if i1 >= 0:
        seg = paper[i1:i2 if i2 > 0 else len(paper)]
        m = re.search(r'Directions:', seg)
        out['writing'] = {'prompt': para_join(seg[m.start():]) if m else ''}

    if i2 >= 0:
        seg = paper[i2:i3 if i3 > 0 else len(paper)]
        out['listening'] = parse_mcq(seg, 1, 25)

    if i3 >= 0:
        seg = paper[i3:i4 if i4 > 0 else len(paper)]
        sa = re.search(r'Section\s+A', seg)
        sb = re.search(r'Section\s+B', seg)
        sc = re.search(r'Section\s+C', seg)
        if sa and sb:
            c = seg[sa.start():sb.start()]
            found = [(m.start(), m.group(1), m.group(2))
                     for m in re.finditer(r'(?:^|\s)([A-O])\)?\s+([a-z][A-Za-z\-]*)\b', c)]
            bank, body = {}, c
            want = sorted('ABCDEFGHIJKLMNO')
            for i in range(len(found) - 15, -1, -1):
                if sorted(x[1] for x in found[i:i + 15]) == want:
                    bank = {l: w for _, l, w in found[i:i + 15]}
                    body = c[:found[i][0]]
                    break
            m = re.search(r'more than once\.?', body)
            if m:
                body = body[m.end():]
            body = re.sub(r'[\u2003][\s\u2002]*(\d{2})[\u2003][\s\u2002]*', r' __\1__ ', body)
            body = re.sub(r'^[\s\.。]+', '', body)
            out['cloze'] = {'passage': para_join(body), 'bank': bank, 'questions': []}
        if sb and sc:
            c = seg[sb.start():sc.start()]
            m = re.search(r'Answer Sheet 2\.', c)
            if m:
                c = c[m.end():]
            paras = []
            expect = 'A'
            for pm in re.finditer(r'(?m)^([A-Z])\)\s*(.*)$', c):
                if pm.group(1) != expect:
                    continue
                paras.append({'label': pm.group(1), 'pos': pm.start(), 'end': pm.end(), 'head': pm.group(2)})
                expect = chr(ord(expect) + 1)
            stmts = []
            for sm in re.finditer(r'(?m)^(\d{2})\.\s+(.*)$', c):
                stmts.append({'no': int(sm.group(1)), 'pos': sm.start(), 'end': sm.end(), 'head': sm.group(2)})
            plist = []
            for i, p in enumerate(paras):
                end = paras[i + 1]['pos'] if i + 1 < len(paras) else (stmts[0]['pos'] if stmts else len(c))
                plist.append({'label': p['label'], 'text': para_join(p['head'] + '\n' + c[p['end']:end])})
            slist = []
            for i, s in enumerate(stmts):
                end = stmts[i + 1]['pos'] if i + 1 < len(stmts) else len(c)
                slist.append({'no': s['no'], 'statement': para_join(s['head'] + '\n' + c[s['end']:end])})
            title = ''
            if plist:
                first = c[:paras[0]['pos']].strip().split('\n')
                title = first[-1].strip() if first else ''
            out['matching'] = {'title': title, 'paragraphs': plist, 'questions': slist}
        if sc:
            c = seg[sc.start():]
            parts = []
            marks = [(m.group(1), m.start()) for m in re.finditer(r'Passage\s+(One|Two)', c)]
            for i, (name, pos) in enumerate(marks):
                end = marks[i + 1][1] if i + 1 < len(marks) else len(c)
                blk = c[pos:end]
                qm = re.search(r'(?m)^\s*(\d{2})\.\s+[A-Z]', blk)
                if qm:
                    passage, qtext = blk[:qm.start()], blk[qm.start():]
                else:
                    passage, qtext = blk, ''
                pm = re.search(r'following passage\.', passage)
                if pm:
                    passage = passage[pm.end():]
                lo = 46 if name == 'One' else 51
                parts.append({'title': 'Passage ' + name, 'passage': para_join(passage),
                              'questions': parse_mcq(qtext, lo, lo + 4)})
            if parts:
                out['reading'] = parts

    if i4 >= 0:
        seg = paper[i4:]
        m = re.search(r'Answer Sheet 2\.', seg)
        out['translation'] = {'source': para_join(seg[m.end():]) if m else para_join(seg)}
    return out


def parse_analysis(sec):
    """sec: {name: text}"""
    out = {}
    w = sec.get('writing', '')
    if w:
        mm = re.search(r'【参考范文[^\n]*】', w)
        mt = re.search(r'【参考译文】', w)
        model, ana = '', ''
        if mm and mt:
            model = para_join(w[mm.end():mt.start()])
            ana = tidy(w[mt.start():])
        elif mm:
            model = para_join(w[mm.end():])
        model = re.sub(r'^写作无唯一标准答案[^\n]*\n?', '', model).strip()
        out['writing'] = {'model': model, 'analysis': ana}
    l = sec.get('listening', '')
    if l:
        first = re.search(ANCHOR['listening'], l)
        tr = l[:first.start()] if first else l
        m = re.search(r'Part\s+II\b', tr)
        if m:
            tr = tr[m.start():]
        out['transcript'] = tidy(tr)
    for key in ('listening', 'cloze', 'matching', 'reading'):
        if sec.get(key):
            out[key] = extract_answers(sec[key], ANCHOR[key])
    t = sec.get('translation', '')
    if t:
        m = None
        for m in re.finditer(r'参考译文', t):
            pass
        ref, ana = '', t
        if m:
            tail = t[m.end():]
            e = re.search(r'(?m)^1\.\s', tail)
            body = tail[:e.start()] if e else tail
            keep = [ln for ln in body.split('\n')
                    if ln.strip()
                    and len(CJK.findall(ln)) < len(ln) * 0.3
                    and not re.search(r'Directions|Answer Sheet|P\s*A\s*S\s*S|整篇参考英译|参考译文', ln)]
            ref = para_join('\n'.join(keep))
            ana = tail[e.start():] if e else ''
        out['translation'] = {'reference': ref, 'analysis': tidy(ana)}
    return out


def parse_vocab(doc, pages):
    words = []
    for p in pages:
        page = doc[p]
        w = page.rect.width
        for clip in (fitz.Rect(0, 0, w / 2, page.rect.height),
                     fitz.Rect(w / 2, 0, w, page.rect.height)):
            txt = page.get_text(sort=True, clip=clip)
            lines = [l.strip() for l in txt.split('\n') if l.strip()]
            i = 0
            while i < len(lines):
                m = re.match(r'^([A-Za-z][A-Za-z\-]{1,20})\s+([ABC]\d)$', lines[i])
                if m and i + 1 < len(lines):
                    definition = lines[i + 1]
                    freq = ''
                    if i + 2 < len(lines) and '本卷' in lines[i + 2]:
                        freq = lines[i + 2]
                    words.append({'w': m.group(1), 'lv': m.group(2), 'd': definition, 'f': freq})
                    i += 3
                else:
                    i += 1
    return words


def main():
    os.makedirs(OUT, exist_ok=True)
    vocab = {}
    index = []
    for f in sorted(glob.glob(os.path.join(SRC, 'CET6_*_真题及解析.pdf'))):
        base = os.path.basename(f)[:-4]
        m = re.match(r'CET6_(\d{4}-\d{2})_第(\d)套', base)
        pid = '%s-%s' % (m.group(1), m.group(2))
        doc = fitz.open(f)
        pages = []
        for p in range(doc.page_count):
            t = clean_lines(doc[p].get_text(sort=True))
            pages.append(t)

        paper_pages, sec_pages = [], {}
        cur = None
        started = False
        for p, t in enumerate(pages):
            if '全卷构成' in t[:600]:
                cur = None
                continue
            hit = None
            for name, key in SEC_KEYS:
                if key in t[:600]:
                    hit = name
                    break
            if hit:
                cur = hit
                started = True
                sec_pages.setdefault(hit, []).append(p)
                continue
            if not started:
                paper_pages.append(p)
            elif cur:
                sec_pages.setdefault(cur, []).append(p)

        paper = '\n'.join(pages[p] for p in paper_pages)
        sec = {k: '\n'.join(pages[p] for p in v) for k, v in sec_pages.items()}

        data = parse_paper(paper)
        ana = parse_analysis(sec)

        if 'writing' in data:
            data['writing'].update(ana.get('writing', {}))
        if 'listening' in data:
            ans = {a['no']: a for a in ana.get('listening', []) if a['no']}
            for q in data['listening']:
                a = ans.get(q['no'])
                if a:
                    q['answer'] = a['answer']
                    q['explanation'] = a['explanation']
            data['listeningTranscript'] = ana.get('transcript', '')
        if 'cloze' in data:
            ans = {a['no']: a for a in ana.get('cloze', []) if a['no']}
            data['cloze']['questions'] = [
                {'no': n, 'answer': ans[n]['answer'], 'explanation': ans[n]['explanation']}
                for n in sorted(ans)]
        if 'matching' in data:
            ans = {a['no']: a for a in ana.get('matching', []) if a['no']}
            for q in data['matching']['questions']:
                a = ans.get(q['no'])
                if a:
                    q['answer'] = a['answer']
                    q['explanation'] = a['explanation']
        if 'reading' in data:
            ans = {a['no']: a for a in ana.get('reading', []) if a['no']}
            for part in data['reading']:
                for q in part['questions']:
                    a = ans.get(q['no'])
                    if a:
                        q['answer'] = a['answer']
                        q['explanation'] = a['explanation']
        if 'translation' in data:
            data['translation'].update(ana.get('translation', {}))

        if 'vocab' in sec_pages:
            for w in parse_vocab(doc, sec_pages['vocab']):
                k = w['w'].lower()
                if k not in vocab:
                    vocab[k] = {'w': w['w'], 'lv': w['lv'], 'd': w['d'], 'n': 1}
                else:
                    vocab[k]['n'] += 1

        title = '%s年%s月 第%s套' % (m.group(1)[:4], str(int(m.group(1)[5:])), m.group(2))
        final = {'id': pid, 'kind': 'real', 'title': title, 'audio': ''}
        for k in ('writing', 'listening', 'listeningTranscript', 'cloze', 'matching', 'reading', 'translation'):
            if k in data:
                final[k] = data[k]
        with open(os.path.join(OUT, pid + '.json'), 'w', encoding='utf-8') as w:
            json.dump(final, w, ensure_ascii=False, indent=1)
        index.append(pid)

        def cnt(x):
            return len(x) if isinstance(x, list) else 0
        rep = {'listening': cnt(final.get('listening')),
               'cloze': len(final.get('cloze', {}).get('questions', [])),
               'bank': len(final.get('cloze', {}).get('bank', {})),
               'matching': cnt(final.get('matching', {}).get('questions')),
               'paras': cnt(final.get('matching', {}).get('paragraphs')),
               'reading': sum(cnt(p['questions']) for p in final.get('reading', [])),
               'vocab': len(sec_pages.get('vocab', []))}
        miss = []
        for k in ('listening',):
            miss += [q['no'] for q in final.get(k, []) if not q.get('answer')]
        for q in final.get('cloze', {}).get('questions', []):
            if not q.get('answer'):
                miss.append(q['no'])
        for q in final.get('matching', {}).get('questions', []):
            if not q.get('answer'):
                miss.append(q['no'])
        for p in final.get('reading', []):
            miss += [q['no'] for q in p['questions'] if not q.get('answer')]
        print(pid, rep, 'missing:', miss)

    with open(VOCAB_OUT, 'w', encoding='utf-8') as w:
        json.dump(sorted(vocab.values(), key=lambda x: -x['n']), w, ensure_ascii=False, indent=0)
    print('vocab words:', len(vocab))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
