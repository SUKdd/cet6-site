# -*- coding: utf-8 -*-
"""从懒笔记真题 PDF 的「听力题和解析」页里提取完整听力原文（分角色）与每题英文题干。

原文在解析页里与题目解析交错排布：先是剧本段落（带序号，可选 W:/M: 说话人），
随后是 `Questions X to Y ...` 标记，再是若干题解析块（【题目】题干 / 【答案】/ 英文选项块）。
"""
import fitz, re, os, glob, json, sys

SRC = r'D:\CET6\pdf'
DROP = re.compile(r'(懒笔记|lazynote|english-exam|录音原声不在纸面|真题卷第\d+套|===PAGE)')
CJK = re.compile(r'[\u4e00-\u9fff]')

SCRIPT_START = re.compile(r'^\s*(\d{1,3})\s+(?:([WM])\s*[:：]\s*)?([A-Z"“‘(].*)$')
OPT_ANCHOR = re.compile(r'^\s*(\d{1,2})[\.．]\s*A\)')
QS_MARK = re.compile(r'^\s*Questions\s+(\d{1,2})\s+to\s+(\d{1,2})\s+are\s+based', re.I)
STEM = re.compile(r'^\s*【题目】\s*(.+?)\s*$')
SECTION = re.compile(r'^\s*Section\s+([ABC])\s*$')


def listening_pages(doc):
    pages, cur, started = [], None, False
    for p in range(doc.page_count):
        t = doc[p].get_text(sort=True)
        if '全卷构成' in t[:600]:
            cur = None
            continue
        head = t[:600]
        if '听力题和解析' in head:
            cur = 'listening'
            started = True
        elif any(k in head for k in ('写作题和范文', '选词填空题和解析', '信息匹配题和解析',
                                     '阅读理解题和解析', '汉译英', '句子精讲', '真题高频词')):
            cur = 'other'
        if started and cur == 'listening':
            pages.append(p)
    return pages


def extract(text):
    """返回 (script_runs, stems)
    script_runs: [{'from': n, 'to': n, 'section': 'A', 'lines': [{'speaker': 'W', 'text': ...}]}]
    stems: {no: stem}
    """
    lines = [l for l in text.split('\n') if not DROP.search(l)]
    runs, stems = [], {}
    cur_run = None
    pending = None          # 最近一次 Questions X to Y 标记
    section = 'A'
    stem_list, anchor_nos = [], []

    def flush():
        nonlocal cur_run
        if cur_run and cur_run['lines']:
            if pending:
                cur_run['from'], cur_run['to'] = pending
            runs.append(cur_run)
        cur_run = None

    for raw in lines:
        s = raw.strip()
        if not s:
            continue
        m = SECTION.match(s)
        if m:
            flush()
            section = m.group(1)
            continue
        m = QS_MARK.match(s)
        if m:
            flush()
            pending = (int(m.group(1)), int(m.group(2)))
            continue
        m = STEM.match(s)
        if m:
            flush()
            stem_list.append(m.group(1))
            continue
        m = OPT_ANCHOR.match(s)
        if m:
            flush()
            anchor_nos.append(int(m.group(1)))
            continue
        m = SCRIPT_START.match(s)
        if m and not CJK.search(s):
            spk = m.group(2) or ''
            if cur_run is None:
                cur_run = {'from': 0, 'to': 0, 'section': section, 'lines': []}
            cur_run['lines'].append({'speaker': spk, 'text': m.group(3).strip()})
            continue
        if cur_run is not None and not CJK.search(s) and not re.match(r'^【', s):
            cur_run['lines'][-1]['text'] += ' ' + s
            continue
        if cur_run is not None and CJK.search(s):
            last = cur_run['lines'][-1]
            last['cn'] = (last.get('cn', '') + ' ' + s).strip()
    flush()

    if len(stem_list) == len(anchor_nos) and anchor_nos == sorted(set(anchor_nos)):
        for st, no in zip(stem_list, anchor_nos):
            stems[no] = st
    else:
        for i, st in enumerate(stem_list, start=1):
            stems[i] = st
    return runs, stems


def fix(t):
    t = re.sub(r'\s+', ' ', t).strip()
    t = re.sub(r'\s+([,.;:?!])', r'\1', t)
    return t


def build(path):
    doc = fitz.open(path)
    pages = listening_pages(doc)
    text = '\n'.join(doc[p].get_text(sort=True) for p in pages)
    runs, stems = extract(text)
    for r in runs:
        for l in r['lines']:
            l['text'] = fix(l['text'])
    return runs, stems


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    f = os.path.join(SRC, 'CET6_2022-06_第1套_真题及解析.pdf')
    runs, stems = build(f)
    for r in runs:
        print('--- Section %s  Q%s-%s  turns=%d' % (r['section'], r['from'], r['to'], len(r['lines'])))
        for l in r['lines'][:3]:
            print('   ', l['speaker'] or '-', l['text'][:110])
        print('    ... last:', (r['lines'][-1]['speaker'] or '-'), r['lines'][-1]['text'][:110])
    print('stems:', len(stems))
    for k in sorted(stems)[:6]:
        print('  ', k, stems[k])
