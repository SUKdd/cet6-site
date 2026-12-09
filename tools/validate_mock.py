# -*- coding: utf-8 -*-
"""
校验 D:\\CET6\\site\\public\\data\\mock\\*.json

用法:
    python validate_mock.py            # 全部
    python validate_mock.py mock-01    # 指定
"""
import io
import json
import os
import sys

OUT_DIR = r'D:\CET6\site\public\data\mock'

EXPECT = {
    'mock': {'listening': 25, 'cloze': 10, 'matching': 10,
             'reading_passages': 2, 'reading_questions': 10},
}


def check(path):
    name = os.path.basename(path)
    with io.open(path, encoding='utf-8') as f:
        d = json.load(f)
    rows = []
    missing = []

    lst = d.get('listening')
    if lst is not None:
        rows.append(('listening 题数', len(lst), 25))
        for q in lst:
            if not q.get('answer'):
                missing.append('listening %d' % q.get('no'))
            for k in 'ABCD':
                if not q.get('options', {}).get(k):
                    missing.append('listening %d 选项%s为空' % (q.get('no'), k))
    else:
        rows.append(('listening 题数', 0, None))

    cl = d.get('cloze')
    if cl is not None:
        qs = cl.get('questions', [])
        rows.append(('cloze 题数', len(qs), 10))
        rows.append(('cloze 词库数', len(cl.get('bank', {})), 15))
        blanks = cl.get('passage', '').count('__')
        rows.append(('cloze 空位标记数', blanks // 2, 10))
        for q in qs:
            if not q.get('answer'):
                missing.append('cloze %d' % q.get('no'))
    else:
        rows.append(('cloze 题数', 0, None))

    mt = d.get('matching')
    if mt is not None:
        qs = mt.get('questions', [])
        rows.append(('matching 题数', len(qs), 10))
        rows.append(('matching 段落数', len(mt.get('paragraphs', [])), None))
        for q in qs:
            if not q.get('answer'):
                missing.append('matching %d' % q.get('no'))
            if not q.get('statement'):
                missing.append('matching %d 陈述为空' % q.get('no'))
    else:
        rows.append(('matching 题数', 0, None))

    rd = d.get('reading')
    if rd is not None:
        rows.append(('reading 篇章数', len(rd), 2))
        tot = 0
        per = []
        for p in rd:
            n = len(p.get('questions', []))
            tot += n
            per.append('%s:%d' % (p.get('title', '?'), n))
            for q in p.get('questions', []):
                if not q.get('answer'):
                    missing.append('reading %d' % q.get('no'))
                for k in 'ABCD':
                    if not q.get('options', {}).get(k):
                        missing.append('reading %d 选项%s为空' % (q.get('no'), k))
            if not p.get('passage'):
                missing.append('reading %s 正文为空' % p.get('title'))
        rows.append(('reading 题数合计', tot, 10))
        rows.append(('reading 各篇题数', ' '.join(per), None))
    else:
        rows.append(('reading 篇章数', 0, None))

    w = d.get('writing')
    rows.append(('writing 有内容', 'Y' if (w and (w.get('prompt') or w.get('model'))) else 'N', None))
    if w:
        rows.append(('  writing.prompt', 'Y' if w.get('prompt') else 'N', None))
        rows.append(('  writing.model', 'Y' if w.get('model') else 'N', None))
        rows.append(('  writing.analysis', 'Y' if w.get('analysis') else 'N', None))
    t = d.get('translation')
    rows.append(('translation 有内容', 'Y' if (t and (t.get('source') or t.get('reference'))) else 'N', None))
    if t:
        rows.append(('  translation.source', 'Y' if t.get('source') else 'N', None))
        rows.append(('  translation.reference', 'Y' if t.get('reference') else 'N', None))
        rows.append(('  translation.analysis', 'Y' if t.get('analysis') else 'N', None))

    return name, rows, missing


def main(argv):
    ids = argv[1:] or sorted(f[:-5] for f in os.listdir(OUT_DIR) if f.endswith('.json'))
    allmissing = {}
    for pid in ids:
        p = os.path.join(OUT_DIR, pid + '.json')
        if not os.path.exists(p):
            print('!! 缺少文件 %s' % p)
            continue
        name, rows, missing = check(p)
        print('=' * 70)
        print(name)
        for k, v, exp in rows:
            flag = ''
            if exp is not None and v != exp:
                flag = '   <== 期望 %s' % exp
            print('  %-22s %-28s%s' % (k, v, flag))
        print('  缺答案题号: %s' % (', '.join(missing) if missing else '无'))
        if missing:
            allmissing[pid] = missing
    print('=' * 70)
    if allmissing:
        print('汇总 - 存在缺答案/缺内容的文件:')
        for k, v in allmissing.items():
            print('  %s: %s' % (k, ', '.join(v)))
    else:
        print('汇总 - 全部题目均有答案')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
