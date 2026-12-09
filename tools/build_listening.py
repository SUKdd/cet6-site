# -*- coding: utf-8 -*-
"""给真题 JSON 补上完整听力原文（分角色 + 中译）、每题题干，并按「本部分与第X套共用」补齐缺的部分。"""
import os, re, glob, json, sys
import listen_extract as L

SRC = r'D:\CET6\pdf'
OUT = r'D:\CET6\site\public\data\real'

PART_NAMES = {
    'A': {1: 'Conversation One', 2: 'Conversation Two'},
    'B': {1: 'Passage One', 2: 'Passage Two'},
    'C': {1: 'Recording One', 2: 'Recording Two', 3: 'Recording Three'},
}


def transcript_text(runs):
    out = []
    seen = {}
    for r in runs:
        seen.setdefault(r['section'], 0)
        seen[r['section']] += 1
        name = PART_NAMES.get(r['section'], {}).get(seen[r['section']], '')
        out.append('Section %s · %s（Questions %d-%d）' % (r['section'], name, r['from'], r['to']))
        for l in r['lines']:
            spk = (l['speaker'] + ': ') if l['speaker'] else ''
            out.append(spk + l['text'])
            if l.get('cn'):
                out.append(l['cn'])
        out.append('')
    return '\n'.join(out).strip()


def has(d, key):
    v = d.get(key)
    if not v:
        return False
    if key in ('listening', 'reading', 'listeningScript'):
        return len(v) > 0
    if key == 'cloze':
        return bool(v.get('questions')) and bool(v.get('bank')) and bool(v.get('passage'))
    if key == 'matching':
        return bool(v.get('questions')) and bool(v.get('paragraphs'))
    if key == 'listeningStems':
        return len(v) > 0
    return bool(v)


def shared_partner(doc):
    head = doc[0].get_text(sort=True) + doc[1].get_text(sort=True)
    m = re.search(r'本部分与\s*(\d{4})年(\d{1,2})月第(\d)套\s*共用', head)
    if not m:
        return None, 0
    return '%s-%02d-%s' % (m.group(1), int(m.group(2)), m.group(3)), len(re.findall(r'本部分与', head))


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    data = {}
    for f in sorted(glob.glob(os.path.join(OUT, '*.json'))):
        pid = os.path.basename(f)[:-5]
        data[pid] = json.load(open(f, encoding='utf-8'))

    # 1) 提取原文与题干
    for f in sorted(glob.glob(os.path.join(SRC, 'CET6_*_真题及解析.pdf'))):
        base = os.path.basename(f)[:-4]
        m = re.match(r'CET6_(\d{4}-\d{2})_第(\d)套', base)
        pid = '%s-%s' % (m.group(1), m.group(2))
        runs, stems = L.build(f)
        if not runs:
            continue
        d = data[pid]
        d['listeningScript'] = runs
        d['listeningStems'] = {str(k): v for k, v in sorted(stems.items())}
        d['listeningTranscript'] = transcript_text(runs)
        for q in d.get('listening', []):
            st = stems.get(q['no'])
            if st:
                q['stem'] = st

    # 2) 共用卷补齐
    for f in sorted(glob.glob(os.path.join(SRC, 'CET6_*_真题及解析.pdf'))):
        base = os.path.basename(f)[:-4]
        m = re.match(r'CET6_(\d{4}-\d{2})_第(\d)套', base)
        pid = '%s-%s' % (m.group(1), m.group(2))
        doc = L.fitz.open(f)
        partner, n = shared_partner(doc)
        if not partner or partner not in data:
            continue
        d, p = data[pid], data[partner]
        filled = []
        for key in ('listening', 'listeningScript', 'listeningStems', 'listeningTranscript',
                    'cloze', 'matching', 'reading'):
            if not has(d, key) and has(p, key):
                d[key] = json.loads(json.dumps(p[key]))
                filled.append(key)
        if filled:
            d['sharedFrom'] = partner
            d['sharedSections'] = filled
            if d.get('audio') == '' and p.get('audio'):
                d['audio'] = p['audio']

    # 3) 写回
    for pid, d in data.items():
        with open(os.path.join(OUT, pid + '.json'), 'w', encoding='utf-8') as w:
            json.dump(d, w, ensure_ascii=False, indent=1)

    # 4) 报告
    for pid in sorted(data):
        d = data[pid]
        L_ = len(d.get('listening') or [])
        C = len((d.get('cloze') or {}).get('questions') or [])
        M = len((d.get('matching') or {}).get('questions') or [])
        R = sum(len(p['questions']) for p in (d.get('reading') or []))
        runs = len(d.get('listeningScript') or [])
        stems = len(d.get('listeningStems') or {})
        print('%-12s L%-3d C%-3d M%-3d R%-3d script=%d stems=%d %s' % (
            pid, L_, C, M, R, runs, stems,
            ('shared<-' + d['sharedFrom']) if d.get('sharedFrom') else ''))


if __name__ == '__main__':
    main()
