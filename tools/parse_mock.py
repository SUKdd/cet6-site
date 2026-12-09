# -*- coding: utf-8 -*-
"""
CET6 模拟卷 PDF -> 结构化题库 JSON

用法:
    python parse_mock.py                 # 重新生成全部 JSON
    python parse_mock.py --only mock-01  # 只生成某一份
    python parse_mock.py --dump mock-01  # 调试: 打印中间文本

输出目录: D:\\CET6\\site\\public\\data\\mock
"""
import os
import re
import sys
import json
import io
import unicodedata
from collections import Counter

import fitz

PDF_ROOT = r'D:\CET6\pdf'
XDF_DIR = os.path.join(PDF_ROOT, '01_新东方10套_完整卷含听力')
HQ_DIR = os.path.join(PDF_ROOT, '02_环球青藤_补充卷')
OUT_DIR = r'D:\CET6\site\public\data\mock'

# 新东方 06-10 试题 PDF 是扫描 OCR 文本层, 另有一层损坏的 DRM 字体, 必须按字体过滤
OCR_FONTS = {'SimSun', 'KaiTi'}

# ---------------------------------------------------------------- 水印/页眉页脚
NOISE_PATTERNS = [
    r'淘宝店铺', r'光速考研', r'学员专用请勿外泄',
    r'扫码关注', r'更多备考资源', r'环球青藤', r'侵权必究',
    r'刷题好帮手', r'免费约直播', r'备考干货', r'免费订阅考试提醒',
    r'咨询热线', r'微信扫码刷题', r'环球网校', r'移动课堂APP',
    r'懒笔记', r'lazynote', r'二维码', r'答题卡\s*[12]',
    r'^\s*第\s*\d+\s*页\s*$', r'^\s*六级\s*[\*\+]?\s*\d+\s*$',
    r'^\s*★[^★]*$',
    r'^\s*\d+\s*$',
    r'^\s*[-—–]?\s*\d+\s*[-—–]?\s*$',
    # OCR 噪声: 孤立水印字 / 符号
    r'^\s*六级\s*$', r'^\s*[oO]\s*$', r'^\s*译十\s*$', r'^\s*答案解析十\s*$',
    r'^\s*曝\s*$', r'^\s*[。，、；：]\s*$',
]
NOISE_RE = re.compile('|'.join(NOISE_PATTERNS), re.I)


def is_noise(text):
    t = text.strip()
    if not t:
        return True
    if NOISE_RE.search(t):
        return True
    return False


# ---------------------------------------------------------------- 文本清理
def norm_text(s):
    if not s:
        return ''
    s = s.replace('\u00a0', ' ').replace('\u3000', ' ')
    s = s.replace('\u2018', "'").replace('\u2019', "'")
    s = s.replace('\u201c', '"').replace('\u201d', '"')
    s = s.replace('\u2013', '-').replace('\u2014', '-').replace('\u2212', '-')
    # 全角字母/数字 -> 半角 (OCR 常把 D) 印成 Ｄ）); 只转字母数字, 不动全角标点
    s = ''.join(
        chr(ord(c) - 0xFEE0) if ('\uff10' <= c <= '\uff19' or
                                 '\uff21' <= c <= '\uff3a' or
                                 '\uff41' <= c <= '\uff5a') else c
        for c in s)
    s = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', s)
    return s


def join_en(lines):
    out = []
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if out and not out[-1].endswith('-') and not re.search(r'[\u4e00-\u9fff]$', out[-1]):
            out.append(' ' + ln)
        else:
            out.append(ln)
    s = ''.join(out)
    s = re.sub(r'\s+', ' ', s).strip()
    return s


def join_cn(lines):
    s = ''.join(x.strip() for x in lines if x.strip())
    s = re.sub(r'[ \t]+', ' ', s).strip()
    return s


def join_mixed(lines):
    parts = [x.strip() for x in lines if x.strip()]
    out = ''
    for p in parts:
        if not out:
            out = p
            continue
        if re.search(r'[\u4e00-\u9fff\uff0c\u3002\uff1b\uff1a]$', out):
            out += p
        elif re.search(r'[A-Za-z0-9,.;:)\]"\']$', out) and re.match(r'^[A-Za-z0-9(\["\']', p):
            out += ' ' + p
        elif re.search(r'[\u4e00-\u9fff]$', out):
            out += p
        else:
            out += ' ' + p
    return out.strip()


# 新东方 06-10 是扫描 OCR 卷, 只有它们才启用激进的 OCR 修复规则
OCR_MODE = False


def fix_ocr_en(s):
    """修复扫描 OCR 常见问题"""
    if not s:
        return s
    # 百分号丢失: 21? / 82of
    s = re.sub(r'(?<![\d.])(\d{1,3})\?(?![\d])', r'\1%', s)
    s = re.sub(r'(?<![\d.])(\d{1,3})of\b', r'\1% of', s)
    if OCR_MODE:
        # "40?ss" <- "40% less"
        s = re.sub(r'(?<![\d.])(\d{1,3})\?\s*ss\b', r'\1% less', s)
        # 百分号后面的单词被粘连: 37had / 25in / 8pay
        s = re.sub(r'(?<![\d.])(\d{1,3})(had|has|have|in|pay|but|than)\b',
                   r'\1% \2', s)
        # 10oost <- 10% boost
        s = re.sub(r'(?<![\d.])(\d{1,3})oost\b', r'\1% boost', s)
        # 句号/逗号后丢空格: "studies.It" / "Simonton,a"
        s = re.sub(r'(?<=[a-z]{2})\.(?=[A-Z][a-z])', '. ', s)
        s = re.sub(r'(?<=[a-z]),(?=[a-z])', ', ', s)
    # 全角标点误入英文
    s = re.sub(r'(?<=[A-Za-z0-9])\u3002(?=[A-Za-z0-9])', '. ', s)
    s = re.sub(r'(?<=[A-Za-z0-9])\uff1a(?=[A-Za-z0-9])', ': ', s)
    s = re.sub(r'\s+([,.;:?!])', r'\1', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s


# OCR 常见单词级错字 (只影响解析文本的可读性)
OCR_WORD_FIX = [
    (r'\bConversatiori\b', 'Conversation'),
    (r'\bcharisatic\b', 'charismatic'),
    (r'\bRoval\b', 'Royal'),
    (r'\bOuestions\b', 'Questions'),
    (r'\bPasSage\b', 'Passage'),
    (r'\bPasage\b', 'Passage'),
    (r'\bboundess\b', 'boundless'),
    (r'\bthv\b', 'the'),
    (r'\bth\u3002\b', 'the'),
    (r'\bfoi\b', 'for'),
    (r'\brequirid\b', 'required'),
    (r'\bneaily\b', 'nearly'),
    (r'\bvou\b', 'you'),
    (r'(?<![A-Za-z])IO(?=\s+positively)', 'IQ'),
    (r'\bomph\b', 'oomph'),
    (r'\bdecline d\b', 'declined'),
    (r'\bthe\s+the\b', 'the'),
]
OCR_WORD_RE = re.compile('|'.join('(%s)' % p for p, _ in OCR_WORD_FIX))


def fix_ocr_words(s):
    if not s:
        return s
    it = iter(OCR_WORD_FIX)
    def _rep(m):
        for i, g in enumerate(m.groups()):
            if g is not None:
                return OCR_WORD_FIX[i][1]
        return m.group(0)
    return OCR_WORD_RE.sub(_rep, s)


# ---------------------------------------------------------------- PDF 读取
class Line(object):
    __slots__ = ('x0', 'x1', 'y', 'y1', 'text', 'toks', 'page', 'seg')

    def __init__(self, x0, x1, y, y1, text, toks, page):
        self.x0 = x0
        self.x1 = x1
        self.y = y
        self.y1 = y1
        self.text = text
        self.toks = toks
        self.page = page
        self.seg = 0

    def __repr__(self):
        return '<L p%d y%.0f x%.0f-%.0f %r>' % (self.page, self.y, self.x0, self.x1, self.text[:40])


def _spans(page, font_keep):
    out = []
    d = page.get_text('dict')
    for b in d['blocks']:
        if b.get('type') != 0:
            continue
        for l in b['lines']:
            for s in l['spans']:
                if font_keep and s['font'] not in font_keep:
                    continue
                if not s['text']:
                    continue
                out.append(s)
    return out


def _tokens_from_spans(spans):
    toks = []
    for s in spans:
        txt = s['text']
        x0, y0, x1, y1 = s['bbox']
        total = max(len(txt), 1)
        cur = 0
        for m in re.finditer(r'\S+|\s+', txt):
            p = m.group(0)
            a = x0 + (x1 - x0) * cur / total
            cur += len(p)
            b = x0 + (x1 - x0) * cur / total
            toks.append({'x0': a, 'x1': b, 'y': y0, 'y1': y1, 't': p})
    return toks


def _group_bands(toks, ytol):
    toks.sort(key=lambda t: (round(t['y'], 1), t['x0']))
    groups = []
    cur = []
    cury = None
    for t in toks:
        if cury is None or abs(t['y'] - cury) <= ytol:
            cur.append(t)
            if cury is None:
                cury = t['y']
        else:
            groups.append(cur)
            cur = [t]
            cury = t['y']
    if cur:
        groups.append(cur)
    return groups


def _mk_line(grp, pno):
    grp = sorted(grp, key=lambda t: t['x0'])
    text = ''.join(t['t'] for t in grp)
    return Line(grp[0]['x0'], grp[-1]['x1'], grp[0]['y'], grp[-1]['y1'],
                norm_text(text), grp, pno)


def _band_is_fullwidth(grp, col_split, margin=25):
    """判断一个 y-band 是否横跨左右两栏 (全文翻译 / 页眉等)。

    两种判定:
      1) 有 token 直接横跨分栏线;
      2) 左右两侧都有 token 且中间几乎没有空隙 (真正的双栏中间会有 ~20pt 的沟)。
    """
    for t in grp:
        if t['x0'] < col_split - 5 and t['x1'] > col_split + margin:
            return True
    lt = [t for t in grp if t['x0'] < col_split]
    rt = [t for t in grp if t['x0'] >= col_split]
    if lt and rt:
        gap = min(t['x0'] for t in rt) - max(t['x1'] for t in lt)
        if gap < 10:
            return True
    return False


def load_col_region(path, prange, col_split=300, ytol=3.0, font_keep=None):
    """按"区域 -> 左栏 -> 右栏"顺序返回答案区行, 并跳过横跨两栏的整行。

    答案解析 PDF 的版式是: 一页里可能有好几段双栏文字, 中间被整行横跨的
    全文翻译隔开。所以必须先按"横跨行"把页面切成若干区域, 每个区域内先左栏
    后右栏, 才是真正的阅读顺序。
    返回的 Line 附带 seg 属性: 每个区域一个 seg, 供后续按段配对。
    """
    doc = fitz.open(path)
    out = []
    seg = 0
    p0, y0, p1, y1 = prange
    for pno in range(doc.page_count):
        if pno < p0 or pno > p1:
            continue
        page = doc[pno]
        spans = _spans(page, font_keep)
        toks = _tokens_from_spans(spans)
        groups = _group_bands(toks, ytol)
        regions = []
        cur_l, cur_r = [], []
        for grp in groups:
            if _band_is_fullwidth(grp, col_split):
                regions.append((cur_l, cur_r))
                cur_l, cur_r = [], []
                continue
            lt = [t for t in grp if t['x0'] < col_split]
            rt = [t for t in grp if t['x0'] >= col_split]
            if lt:
                l = _mk_line(lt, pno)
                if not is_noise(l.text):
                    cur_l.append(l)
            if rt:
                l = _mk_line(rt, pno)
                if not is_noise(l.text):
                    cur_r.append(l)
        regions.append((cur_l, cur_r))
        for lf, rt in regions:
            if not lf and not rt:
                continue
            seg += 1
            page_lines = sorted(lf, key=lambda l: l.y) + sorted(rt, key=lambda l: l.y)
            for l in page_lines:
                if pno == p0 and l.y < y0 - 1:
                    continue
                if pno == p1 and l.y > y1 + 1:
                    continue
                l.seg = seg
                out.append(l)
    doc.close()
    return out


def load_lines(path, font_keep=None, col_split=None, ytol=3.0, prange=None):
    """按阅读顺序返回 Line 列表。

    col_split: 若给出, 则每页按该 x 坐标切成左右两栏, 先左后右。
    prange: (p0, y0, p1, y1) 只保留该页/坐标范围内的行。
    """
    doc = fitz.open(path)
    out = []
    for pno in range(doc.page_count):
        page = doc[pno]
        spans = _spans(page, font_keep)
        toks = _tokens_from_spans(spans)
        groups = _group_bands(toks, ytol)
        if col_split is None:
            page_lines = []
            for grp in groups:
                l = _mk_line(grp, pno)
                if is_noise(l.text):
                    continue
                page_lines.append(l)
        else:
            left, right = [], []
            for grp in groups:
                lt = [t for t in grp if t['x0'] < col_split]
                rt = [t for t in grp if t['x0'] >= col_split]
                if lt:
                    l = _mk_line(lt, pno)
                    if not is_noise(l.text):
                        left.append(l)
                if rt:
                    l = _mk_line(rt, pno)
                    if not is_noise(l.text):
                        right.append(l)
            left.sort(key=lambda l: l.y)
            right.sort(key=lambda l: l.y)
            page_lines = left + right
        if prange:
            p0, y0, p1, y1 = prange
            keep = []
            for l in page_lines:
                if pno < p0 or pno > p1:
                    continue
                if pno == p0 and l.y < y0 - 1:
                    continue
                if pno == p1 and l.y > y1 + 1:
                    continue
                keep.append(l)
            page_lines = keep
        out.extend(page_lines)
    doc.close()
    return out


# ---------------------------------------------------------------- 段落构建
LABEL_RE = re.compile(r'^\s*(\[[A-Z]\]|[A-Z]\)|[A-Z]\u3001|[A-Z]\.\s|[A-Z]\s*\.\s)')


def build_paragraphs(lines, indent_tol=8.0, gap_factor=1.45):
    """缩进 + 行距双重判定段落起点"""
    if not lines:
        return []
    xs = Counter(round(l.x0) for l in lines)
    mode = xs.most_common(1)[0][0]
    gaps = []
    for a, b in zip(lines, lines[1:]):
        if a.page == b.page:
            g = b.y - a.y
            if 4 < g < 60:
                gaps.append(g)
    med = sorted(gaps)[len(gaps) // 2] if gaps else 0
    paras = []
    cur = []
    prev = None
    for l in lines:
        newp = False
        if prev is None:
            newp = True
        elif LABEL_RE.match(l.text.strip()):
            newp = True
        elif l.page != prev.page:
            same_indent = abs(l.x0 - mode) <= indent_tol and abs(prev.x0 - mode) <= indent_tol
            newp = not same_indent
        else:
            diff = l.x0 - mode
            if abs(diff) > indent_tol:
                newp = True
            elif med and (l.y - prev.y) > med * gap_factor:
                newp = True
        if newp and cur:
            paras.append(cur)
            cur = []
        cur.append(l)
        prev = l
    if cur:
        paras.append(cur)
    return paras


def para_text(p, lang='en'):
    if lang == 'cn':
        return join_cn([l.text for l in p])
    s = fix_ocr_en(join_en([l.text for l in p]))
    if OCR_MODE:
        s = fix_ocr_words(s)
    return s


# ---------------------------------------------------------------- 选项解析
OPT_RE = re.compile(r'(?<![A-Za-z])([ABCD])[\)\uff09]')
OPT_RE_DOT = re.compile(r'(?<![A-Za-z])([ABCD])\.')
# OCR 把选项标记和前一个单词粘在一起 ("RevolutionC)") 或丢了右括号 ("D Upright.")
OPT_RE_LOOSE = re.compile(r'([ABCD])[\)\uff09]')
OPT_RE_ANY = re.compile(r'(?<![A-Za-z])([ABCD])(?:[\)\uff09]|(?=\s|$))')
STOP_RE = re.compile(r'^\s*(Questions\s+\d+|Section\s+[A-C]\b|Part\s+[IVX\u2160-\u217f]|'
                     r'Directions\b|(?i:pa[a-z]{2,6}ge)\s+(?i:one|two|three|four)|根据下列短文)')


def find_question_starts(lines, qset, xmax=120, start=0, end=None):
    res = {}
    end = len(lines) if end is None else end
    for i in range(start, min(end, len(lines))):
        l = lines[i]
        t = l.text.strip()
        m = re.match(r'^(\d{1,2})\s*[\.、\uff0c]?\s*(.*)$', t)
        if not m:
            continue
        n = int(m.group(1))
        if n not in qset:
            continue
        if l.x0 > xmax:
            continue
        if n in res:
            continue
        res[n] = i
    return res


def _line_markers(l, opt_re):
    ms = []
    for t in _refine_tokens(l, opt_re):
        m = opt_re.match(t['t'])
        if m:
            ms.append({'letter': m.group(1), 'x': t['x0'], 'y': l.y, 't': t['t']})
    return ms


def _refine_tokens(l, opt_re):
    """把包含选项标记的 token 拆开, 保证标记独立成 token"""
    out = []
    for t in l.toks:
        txt = t['t']
        if len(txt) < 2:
            out.append(t)
            continue
        pos = 0
        cut = False
        for m in opt_re.finditer(txt):
            if m.start() == 0 and pos == 0 and m.end() == len(txt):
                continue
            cut = True
            if m.start() > pos:
                out.append(_sub_tok(t, pos, m.start()))
            out.append(_sub_tok(t, m.start(), m.end()))
            pos = m.end()
        if not cut:
            out.append(t)
        elif pos < len(txt):
            out.append(_sub_tok(t, pos, len(txt)))
    return out


def _sub_tok(t, a, b):
    n = max(len(t['t']), 1)
    x0 = t['x0'] + (t['x1'] - t['x0']) * a / n
    x1 = t['x0'] + (t['x1'] - t['x0']) * b / n
    return {'x0': x0, 'x1': x1, 'y': t['y'], 'y1': t['y1'], 't': t['t'][a:b]}


def _parse_mcq_once(block, want_stem, opt_re, need_order=False):
    rtoks = [_refine_tokens(l, opt_re) for l in block]
    per_line = []
    for toks in rtoks:
        ms = []
        for t in toks:
            m = opt_re.match(t['t'])
            if m:
                ms.append({'letter': m.group(1), 'x': t['x0'], 'y': t['y']})
        per_line.append(ms)
    seen = {}
    for li, ms in enumerate(per_line):
        for mk in ms:
            if mk['letter'] not in seen:
                seen[mk['letter']] = dict(mk, li=li)
    if len(seen) < 4:
        return None
    if need_order:
        for ms in per_line:
            letters = [m['letter'] for m in sorted(ms, key=lambda m: m['x'])]
            if letters != sorted(letters) or len(letters) != len(set(letters)):
                return None
    opts = {}
    for letter in 'ABCD':
        mk = seen[letter]
        li = mk['li']
        ms = per_line[li]
        nxt = None
        for m2 in ms:
            if m2['x'] > mk['x'] + 1 and (nxt is None or m2['x'] < nxt['x']):
                nxt = m2
        parts = []
        for t in rtoks[li]:
            if t['x0'] < mk['x'] - 1.5:
                continue
            if nxt is not None and t['x0'] >= nxt['x'] - 1.5:
                continue
            parts.append(t['t'])
        txt = ''.join(parts)
        for lj in range(li + 1, len(block)):
            L = block[lj]
            if per_line[lj]:
                break
            if STOP_RE.match(L.text):
                break
            if L.x0 < mk['x'] - 2.0:
                break
            if re.match(r'^\s*\d{1,2}\s*[\.、\uff0c]', L.text):
                break
            seg = [t['t'] for t in rtoks[lj] if t['x0'] >= mk['x'] - 2.0]
            if not seg:
                break
            txt += ' ' + ''.join(seg)
        txt = re.sub(r'^\s*[ABCD][\)\uff09\.]', '', txt)
        opts[letter] = re.sub(r'\s+', ' ', txt).strip()
    stem = ''
    if want_stem:
        first = min(seen.values(), key=lambda m: (m['li'], m['x']))
        parts = []
        for li in range(0, first['li'] + 1):
            for t in rtoks[li]:
                if re.match(r'^\d{1,2}[\.、\uff0c]?$', t['t'].strip()):
                    continue
                if li == first['li'] and t['x0'] >= first['x'] - 1.5:
                    continue
                parts.append(t['t'])
            parts.append(' ')
        stem = ''.join(parts)
        stem = re.sub(r'^\s*\d{1,2}\s*[\.、\uff0c]?\s*', '', stem)
        stem = re.sub(r'\s+', ' ', stem).strip()
    return {'stem': stem, 'options': opts}


def parse_mcq(lines, start_idx, end_idx, want_stem=True, opt_re=None):
    opt_re = opt_re or OPT_RE
    block = lines[start_idx:end_idx]
    r = _parse_mcq_once(block, want_stem, opt_re)
    if r:
        return r
    # OCR 兜底: 选项标记粘连在前一个单词后, 或右括号丢失
    if opt_re is OPT_RE or opt_re is OPT_RE_DOT:
        for alt in (OPT_RE_LOOSE, OPT_RE_ANY):
            r = _parse_mcq_once(block, want_stem, alt, need_order=True)
            if r:
                return r
    return None


# ---------------------------------------------------------------- 通用小工具
def put(d, k, v):
    if v is None:
        return
    if isinstance(v, str) and not v.strip():
        return
    if isinstance(v, (list, dict)) and not v:
        return
    d[k] = v


def nospace(s):
    return re.sub(r'\s+', '', s)


def find_idx(lines, pred, start=0, end=None):
    end = len(lines) if end is None else end
    for i in range(start, min(end, len(lines))):
        if pred(lines[i]):
            return i
    return -1


def find_text(lines, pat, start=0, end=None):
    rx = re.compile(pat)
    return find_idx(lines, lambda l: rx.search(l.text), start, end)


# ---------------------------------------------------------------- 选词填空空位
def mark_blanks(text, lo, hi, protect=(), offset=0, prefer_glued=False):
    """把短文中裸题号替换成 __NN__ 形式。

    protect: 含有真实数字、不能当成空位的子串
    offset: 题号平移量 (原题号 + offset = 新题号)
    prefer_glued: 同一题号出现多次时, 优先取与前后文字紧贴的那个 (OCR 卷常见)
    """
    prot = []
    for s in protect:
        i = text.find(s)
        while i >= 0:
            prot.append((i, i + len(s)))
            i = text.find(s, i + 1)
    # 已经是 __NN__ 形式的空位
    for m in re.finditer(r'__\s*(\d{1,2})\s*__', text):
        prot.append((m.start(), m.end()))

    def in_prot(a, b):
        return any(a >= p0 and b <= p1 for p0, p1 in prot)

    cands = []
    for m in re.finditer(r'(?<![\d.])(\d{1,2})(?![\d.%])', text):
        n = int(m.group(1))
        if n < lo or n > hi:
            continue
        if in_prot(m.start(), m.end()):
            continue
        a, b = m.start(), m.end()
        pre = text[a - 1] if a > 0 else ' '
        post = text[b] if b < len(text) else ' '
        glued = not (pre == ' ' and post == ' ')
        cands.append((a, b, n, glued))

    need = list(range(lo, hi + 1))
    chosen = []
    idx = 0
    for want in need:
        hits = [j for j in range(idx, len(cands)) if cands[j][2] == want]
        if not hits:
            continue
        found = hits[0]
        if prefer_glued:
            for j in hits:
                if cands[j][3]:
                    found = j
                    break
        chosen.append(cands[found])
        idx = found + 1

    out = []
    last = 0
    for a, b, n, _g in chosen:
        out.append(text[last:a])
        newn = n + offset
        pre = ' ' if a > 0 and re.match(r'[A-Za-z0-9]', text[a - 1]) else ''
        post = ' ' if b < len(text) and re.match(r'[A-Za-z0-9]', text[b]) else ''
        out.append(pre + '__%d__' % newn + post)
        last = b
    out.append(text[last:])
    s = ''.join(out)
    s = re.sub(r'__\s*(\d{1,2})\s*__', lambda m: '__%d__' % (int(m.group(1)) + offset), s)
    s = re.sub(r'(__\d+__)\s+([,.;:?!])', r'\1\2', s)
    s = re.sub(r'\s+', ' ', s).strip()
    got = [int(m.group(1)) for m in re.finditer(r'__(\d{1,2})__', s)]
    return s, got


BANK_SPLIT_RE = re.compile(r'([A-O])[\)\uff09]')


def _bank_clean(words):
    s = ' '.join(w for w in words if w.strip())
    s = re.sub(r'\s+', ' ', s).strip()
    s = s.strip(' ,;')
    s = re.sub(r'^[\)\uff09]\s*', '', s)
    return s.strip()


def parse_bank(lines):
    """从若干行里解析 A-O 词库 (兼容 OCR 丢失右括号 / 三栏排版)"""
    bank = {}
    for l in lines:
        toks = _refine_tokens(l, BANK_SPLIT_RE)
        seq = [t['t'] for t in toks if t['t'].strip()]
        cur = None
        words = []
        for t in seq:
            letter = None
            rest = t
            m = re.match(r'^([A-O])[\)\uff09]$', t)
            if m:
                letter, rest = m.group(1), ''
            else:
                m = re.match(r'^([A-O])([a-z][A-Za-z\'\-]*)$', t)
                if m:
                    letter, rest = m.group(1), m.group(2)
                else:
                    m = re.match(r'^([A-O])$', t)
                    if m:
                        letter, rest = m.group(1), ''
            if letter:
                if cur and words:
                    bank.setdefault(cur, _bank_clean(words))
                cur = letter
                words = [rest] if rest else []
            elif cur is not None:
                words.append(t)
        if cur and words:
            bank.setdefault(cur, _bank_clean(words))
    return bank


# ================================================================ 新东方 试题
def xdf_sections(lines):
    """返回各部分起始行号"""
    idx = {}
    idx['writing'] = find_text(lines, r'Part\s*I\s*Writing|^Part\s*I$')
    idx['listening'] = find_text(lines, r'Listening\s*Comprehension')
    idx['reading'] = find_text(lines, r'Reading\s*Comprehension')
    idx['translation'] = find_text(lines, r'Part\s*[\u2160-\u217fIVX]+\s*Translation|Translation\s*\(30')
    return idx


def xdf_parse_question(path, ocr=False):
    fk = OCR_FONTS if ocr else None
    lines = load_lines(path, font_keep=fk)
    sec = xdf_sections(lines)
    res = {}
    warn = []

    # ---- Writing
    w0 = sec['writing']
    l0 = sec['listening']
    if w0 >= 0 and l0 > w0:
        body = lines[w0 + 1:l0]
        d0 = find_text(body, r'Directions')
        if d0 >= 0:
            body = body[d0:]
        body = [l for l in body if not re.search(r'答题卡|minutes\s*\)', l.text)]
        prompt = fix_ocr_en(join_en([l.text for l in body]))
        put(res, 'writing', {'prompt': prompt})

    # ---- Listening
    r0 = sec['reading']
    if l0 >= 0 and r0 > l0:
        qs = find_question_starts(lines, set(range(1, 26)), start=l0, end=r0)
        order = sorted(qs.items())
        lst = []
        for i, (n, s) in enumerate(order):
            e = order[i + 1][1] if i + 1 < len(order) else r0
            mc = parse_mcq(lines, s, e, want_stem=False)
            if not mc:
                warn.append('listening %d 解析失败' % n)
                continue
            item = {'no': n}
            item.update(mc['options'])
            lst.append({'no': n, 'options': mc['options']})
        put(res, 'listening', lst)

    # ---- Reading Comprehension
    t0 = sec['translation']
    if r0 >= 0:
        sa = find_text(lines, r'^\s*Section\s*A\s*$', r0)
        sb = find_text(lines, r'^\s*Section\s*B\s*$', r0)
        sc = find_text(lines, r'^\s*Section\s*C\s*$', r0)
        end_all = t0 if t0 > r0 else len(lines)

        # 选词填空
        if sa >= 0 and sb > sa:
            cloze = xdf_parse_cloze(lines, sa, sb, warn)
            if cloze:
                res['cloze'] = cloze

        # 段落匹配
        if sb >= 0 and sc > sb:
            mt = xdf_parse_matching(lines, sb, sc, warn)
            if mt:
                res['matching'] = mt

        # 仔细阅读
        if sc >= 0:
            rd = xdf_parse_reading(lines, sc, end_all, warn)
            if rd:
                res['reading'] = rd

    # ---- Translation
    if t0 >= 0:
        body = lines[t0 + 1:]
        body = [l for l in body if re.search(r'[\u4e00-\u9fff]', l.text)]
        body = [l for l in body if not re.search(r'答题卡|Directions|Answer\s*Sheet', l.text)]
        if body:
            src = join_cn([l.text for l in body])
            put(res, 'translation', {'source': src})

    return res, warn


def _find_bank_start(lines, lo, hi):
    """词库起点: 第一个含多枚 X) 标记的短行 (兼容 OCR 把 "A)" 印成 "Aactivity")"""
    for i in range(lo, hi):
        t = lines[i].text
        if len(t) > 90:
            continue
        n = len(re.findall(r'[A-O][\)\uff09]', t))
        if n >= 2:
            return i
        if n >= 1 and re.match(r'^\s*A\s*[\)\uff09]', t):
            return i
        if n >= 1 and re.match(r'^\s*A[a-z]', t):
            return i
    return -1


def xdf_parse_cloze(lines, sa, sb, warn):
    q = find_text(lines, r'Questions\s*26\s*to\s*35', sa, sb)
    if q < 0:
        q = find_text(lines, r'Questions\s*\d+\s*to\s*\d+', sa, sb)
    if q < 0:
        # OCR 卷没有 "Questions 26 to 35" 标题行, 短文紧跟 Directions
        q = find_text(lines, r'more than once', sa, sb)
    if q < 0:
        return None
    # 词库起点
    bank_i = _find_bank_start(lines, q + 1, sb)
    if bank_i < 0:
        warn.append('cloze: 未找到词库')
        return None
    plines = lines[q + 1:bank_i]
    paras = build_paragraphs(plines)
    # 先在原始文本上标空位, 再做 OCR 清理 (否则 "more30to" 会被误修成 "more30% to")
    raw = '\n'.join(join_en([l.text for l in p]) for p in paras)
    passage, got = mark_blanks(raw, 26, 35, protect=[])
    if got != list(range(26, 36)):
        alt, got2 = mark_blanks(raw, 26, 35, protect=[], prefer_glued=True)
        if len(got2) > len(got):
            passage, got = alt, got2
    # OCR 把空格下划线印成 "__" 紧跟题号: "31__-up" -> "__31__-up"
    passage = re.sub(r'(__\d{1,2}__)_{1,}', r'\1', passage)
    passage = fix_ocr_en(passage)
    if OCR_MODE:
        passage = fix_ocr_words(passage)
    if len(got) != 10:
        warn.append('cloze: 仅识别到 %d 个空位 %s' % (len(got), got))
    bank = parse_bank(lines[bank_i:sb])
    if len(bank) != 15:
        warn.append('cloze: 词库仅 %d 项 %s' % (len(bank), sorted(bank)))
    return {'passage': passage, 'bank': bank}


def _labeled_paragraphs(lines, start, end, expect_from='A'):
    """按 A/B/C... 标签切分段落"""
    paras = []
    cur = None
    expect = ord(expect_from)
    lab = re.compile(r'^\s*(?:\[([A-Z])\]|([A-Z])[\)\uff09]|([A-Z])\s*[\.\u3001]\s*|([A-Z])\s*[\u3001])\s*(.*)$')
    if OCR_MODE:
        # OCR 卷的段落标签经常残缺: "I)" 被印成 "I ", 甚至字母被认错 ("I" -> "D")。
        # 但段落首行一律顶格, 续行一律缩进, 所以用缩进来判定段落起点, 再按顺序编号。
        seg = lines[start:end]
        base = min((l.x0 for l in seg), default=0.0)
        loose = re.compile(r'^\s*([A-Z])\s+(?=[A-Za-z"\u201c\u2018])')
        for l in seg:
            m = lab.match(l.text)
            letter = None
            if m:
                letter = m.group(1) or m.group(2) or m.group(3) or m.group(4)
            elif l.x0 <= base + 8:
                m2 = loose.match(l.text)
                if m2:
                    letter = m2.group(1)
            if letter and (m or l.x0 <= base + 8) and \
                    (cur is None or len(cur['lines']) >= 1):
                cur = {'label': chr(expect), 'lines': [l],
                       'rest': lab.sub('', l.text, count=1)}
                paras.append(cur)
                expect += 1
            elif cur is not None:
                cur['lines'].append(l)
        return paras
    for i in range(start, end):
        l = lines[i]
        m = lab.match(l.text)
        letter = None
        rest = None
        if m:
            letter = m.group(1) or m.group(2) or m.group(3) or m.group(4)
            rest = m.group(5)
        if letter and ord(letter) == expect:
            cur = {'label': letter, 'lines': [l], 'rest': rest}
            paras.append(cur)
            expect += 1
        elif cur is not None:
            cur['lines'].append(l)
    return paras


def xdf_parse_matching(lines, sb, sc, warn):
    # 标题: Directions 结束之后、第一个段落标签之前
    a_i = -1
    for i in range(sb + 1, sc):
        if re.match(r'^\s*(?:\[A\]|A[\)\uff09]|A\s*\.\s)', lines[i].text):
            a_i = i
            break
    if a_i < 0:
        warn.append('matching: 未找到段落 A')
        return None
    ds = find_text(lines, r'Answer\s*Sheet\s*2', sb, a_i)
    title_i = (ds + 1) if ds >= 0 else a_i - 1
    title = ''
    if title_i < a_i and title_i > sb:
        title = fix_ocr_en(join_en([lines[title_i].text]))
    # 陈述句起点
    st = find_question_starts(lines, set(range(36, 46)), start=a_i, end=sc)
    first_st = min(st.values()) if st else sc
    paras = _labeled_paragraphs(lines, a_i, first_st)
    plist = []
    for p in paras:
        txt = para_text(p['lines'])
        txt = _strip_label(txt)
        plist.append({'label': p['label'], 'text': txt})
    order = sorted(st.items())
    qs = []
    for i, (n, s) in enumerate(order):
        e = order[i + 1][1] if i + 1 < len(order) else sc
        txt = fix_ocr_en(join_en([l.text for l in lines[s:e]]))
        txt = re.sub(r'^\s*\d{1,2}\s*[\.、\uff0c]?\s*', '', txt)
        qs.append({'no': n, 'statement': txt})
    return {'title': title, 'paragraphs': plist, 'questions': qs}


PASSAGE_RE = re.compile(r'^.{0,6}?(?i:pa[a-z]{2,6}ge)\s+((?i:one|two|three|four))\s*$')


def xdf_parse_reading(lines, sc, end, warn):
    # 找 Passage One / Two (OCR 卷常把 Passage 印成 PasSage / 曝 Passage 等)
    marks = []
    for i in range(sc, end):
        t = lines[i].text.strip()
        if len(t) > 40:
            continue
        m = PASSAGE_RE.match(t)
        if m:
            marks.append((i, 'Passage ' + m.group(1).capitalize()))
    if not marks:
        warn.append('reading: 未找到 Passage 标记')
        return None
    out = []
    for k, (mi, name) in enumerate(marks):
        nxt = marks[k + 1][0] if k + 1 < len(marks) else end
        q = find_text(lines, r'Questions\s*\d+\s*to\s*\d+', mi, nxt)
        pstart = (q + 1) if q >= 0 else mi + 1
        qset = set(range(46, 56))
        st = find_question_starts(lines, qset, start=pstart, end=nxt)
        first_q = min(st.values()) if st else nxt
        plines = lines[pstart:first_q]
        paras = build_paragraphs(plines)
        passage = '\n'.join(para_text(p) for p in paras)
        order = sorted(st.items())
        qs = []
        for i, (n, s) in enumerate(order):
            e = order[i + 1][1] if i + 1 < len(order) else nxt
            mc = parse_mcq(lines, s, e, want_stem=True)
            if not mc:
                warn.append('reading %d 解析失败' % n)
                continue
            item = {'no': n}
            put(item, 'stem', mc['stem'])
            item['options'] = mc['options']
            qs.append(item)
        out.append({'title': name, 'passage': passage, 'questions': qs})
    return out


# ================================================================ 新东方 答案解析
def _find_column_gap(lines, lo, hi):
    """在 [lo,hi] 区间内找最宽的空白竖带, 返回其中心 x"""
    covered = set()
    for l in lines:
        for t in l.toks:
            a = int(t['x0'])
            b = int(t['x1'])
            if b < lo or a > hi:
                continue
            for x in range(max(a, lo), min(b, hi) + 1):
                covered.add(x)
    best = 0
    bestc = None
    run = 0
    start = None
    for x in range(lo, hi + 1):
        if x not in covered:
            if run == 0:
                start = x
            run += 1
        else:
            if run > best:
                best = run
                bestc = (start + x - 1) / 2.0
            run = 0
    if run > best:
        best = run
        bestc = (start + hi) / 2.0
    if bestc is None or best < 3:
        return None
    return bestc


LISTEN_ANS_RE = re.compile(r'^\s*(\d{1,2})\s*[\.、]?\s*(.+?)\s*([ABCD])\s*[\)\uff09]\s*$')


def xdf_parse_answer(path, ocr=False):
    flow = load_lines(path)
    res = {}
    warn = []

    w0 = find_text(flow, r'Part\s*I\s*Writing|^P\s*a\s*r\s*t.*Writing')
    l0 = find_text(flow, r'Listening\s*Comprehension')
    r0 = find_text(flow, r'Reading\s*Comprehension')
    t0 = find_text(flow, r'Part\s*[\u2160-\u217fIVX]*\s*Translation|Translation\s*$|^\s*\.\s*PartTranslation')

    # OCR 卷(06-10)的解析 PDF 没有 "Reading Comprehension" 标题,
    # 选词填空答案直接跟在听力答案之后.
    cz0 = find_text(flow, r'^\s*2[6-9]\s*[\.、]?\s*[A-O]\s*[\)\uff09]\s*【精析】')
    if cz0 < 0:
        cz0 = find_text(flow, r'^\s*2[6-9]\s*[\.、]?\s*答案')
    if r0 < 0 and cz0 >= 0:
        r0 = cz0

    # ---- Writing
    if w0 >= 0 and l0 > w0:
        body = flow[w0 + 1:l0]
        split = _find_column_gap(body, 260, 460)
        if split is None:
            split = 350
        left = []
        right = []
        for l in body:
            lt = [t['t'] for t in l.toks if t['x0'] < split]
            rt = [t['t'] for t in l.toks if t['x0'] >= split]
            if lt:
                left.append(Line(l.x0, l.x1, l.y, l.y1, norm_text(''.join(lt)), [], l.page))
            if rt:
                right.append(Line(l.x0, l.x1, l.y, l.y1, norm_text(''.join(rt)), [], l.page))
        left = [l for l in left if not re.search(r'高分范文|精彩点评', l.text)]
        right = [l for l in right if not re.search(r'高分范文|精彩点评', l.text)]
        model = ''
        if left:
            paras = build_paragraphs(left, indent_tol=6.0)
            txts = []
            for p in paras:
                s = join_en([x.text for x in p])
                s = re.sub(r'[\u2460-\u2473\u3251-\u325f]', '', s)
                s = re.sub(r'\s+', ' ', s).strip()
                if s:
                    txts.append(s)
            model = '\n'.join(txts)
        analysis = ''
        if right:
            paras = build_paragraphs(right, indent_tol=6.0)
            txts = []
            for p in paras:
                s = join_mixed([x.text for x in p])
                if s:
                    txts.append(s)
            analysis = '\n'.join(txts)
        d = {}
        put(d, 'model', model)
        put(d, 'analysis', analysis)
        if d:
            res['writing'] = d

    # ---- Listening
    if l0 >= 0 and r0 > l0:
        body = flow[l0 + 1:r0]
        ans = {}
        stems = {}
        trans_lines = []
        for l in body:
            m = LISTEN_ANS_RE.match(l.text)
            if m:
                n = int(m.group(1))
                if 1 <= n <= 25 and n not in ans:
                    ans[n] = m.group(3)
                    stems[n] = re.sub(r'\s+', ' ', m.group(2)).strip()
                    continue
            trans_lines.append(l)
        if ocr:
            # 听力原文是双栏, 需要按栏重排才能得到正确的句子顺序
            p, y = flow[l0].page, flow[l0].y
            p2, y2 = flow[r0].page, flow[r0].y
            cl = load_lines(path, col_split=305, prange=(p, y, p2, y2 - 2))
            cl = [x for x in cl if not LISTEN_ANS_RE.match(x.text)]
            if cl:
                trans_lines = cl
        transcript = fix_ocr_en(join_en([l.text for l in trans_lines]))
        transcript = re.sub(r'^\s*[MW]\s*[\uff1a:]\s*', '', transcript)
        lst = []
        for n in range(1, 26):
            item = {'no': n}
            put(item, 'answer', ans.get(n, ''))
            expl = _listen_expl(transcript, n, stems.get(n, ''))
            put(item, 'explanation', expl)
            lst.append(item)
        put(res, 'listening_answers', lst)
        put(res, 'listening_stems', stems)

    # ---- Reading Comprehension
    if r0 >= 0:
        end_all = t0 if t0 > r0 else len(flow)
        sa = find_text(flow, r'^\s*Section\s*A\s*$', r0)
        sb = find_text(flow, r'^\s*Section\s*B\s*$', r0)
        sc = find_text(flow, r'^\s*Section\s*C\s*$', r0)
        if sa < 0:
            sa = r0

        if ocr:
            # 06-10: 解析为双栏, 且被整行的全文翻译隔成若干区域,
            # 必须按"区域 -> 左栏 -> 右栏"重排才是真正的阅读顺序
            def colregion(p_start, y_start, p_end, y_end):
                return load_col_region(path, (p_start, y_start, p_end, y_end),
                                       col_split=300)

            def loc(i):
                return flow[i].page, flow[i].y

            cloze_ans, matching_ans, reading_ans = {}, {}, {}
            if sa >= 0 and sb > sa:
                p, y = loc(sa)
                p2, y2 = loc(sb)
                cl = colregion(p, y - 3, p2, y2 - 2)
                cloze_ans = _parse_col_cloze(cl)
            if sb >= 0 and sc > sb:
                p, y = loc(sb)
                p2, y2 = loc(sc)
                ml = colregion(p, y - 3, p2, y2 - 2)
                matching_ans = _parse_col_matching(ml)
            if sc >= 0:
                p, y = loc(sc)
                p2, y2 = loc(end_all - 1) if end_all - 1 < len(flow) else (flow[-1].page, flow[-1].y)
                rl = colregion(p, y - 3, p2, y2)
                reading_ans = _parse_col_reading(rl)
        else:
            cloze_ans = _parse_flow_cloze(flow, sa, sb)
            matching_ans = _parse_flow_matching(flow, sb, sc)
            reading_ans = _parse_flow_reading(flow, sc, end_all)

        res['cloze_answers'] = cloze_ans
        res['matching_answers'] = matching_ans
        res['reading_answers'] = reading_ans

    # ---- Translation
    if t0 >= 0:
        body = flow[t0:]
        ref_i = find_text(body, r'参考译文')
        note_i = find_text(body, r'难点注释|难点解析|翻译解析')
        if ref_i >= 0:
            e = note_i if note_i > ref_i else len(body)
            ref_lines = [l for l in body[ref_i + 1:e] if not re.search(r'^\s*参考译文', l.text)]
            ref = fix_ocr_en(join_en([l.text for l in ref_lines]))
            put(res, 'translation_reference', ref)
        elif ocr:
            # OCR 卷没有 "参考译文" 标题, 译文直接跟在 PartTranslation 之后
            ref_lines = [l for l in body[1:]
                         if not re.search(r'[\u4e00-\u9fff]', l.text)
                         and not re.search(r'Part\s*[\u2160-\u217fIVX]', l.text)
                         and re.search(r'[A-Za-z]', l.text)]
            ref = fix_ocr_en(join_en([l.text for l in ref_lines]))
            put(res, 'translation_reference', ref)
        if note_i >= 0:
            notes = body[note_i + 1:]
            notes = [l for l in notes if not re.search(r'Part\s*[\u2160-\u217fIVX]', l.text)]
            paras = build_paragraphs(notes)
            put(res, 'translation_analysis',
                '\n'.join(join_mixed([x.text for x in p]) for p in paras))

    return res, warn


def _listen_expl(transcript, n, stem):
    if not transcript:
        return ''
    sents = re.split(r'(?<=[.?!])\s+', transcript)
    idx = -1
    for i, s in enumerate(sents):
        if re.search(r'\(%d(?:-\d+)?\)' % n, s):
            idx = i
            break
    if idx < 0:
        return ''
    ex = ' '.join(sents[idx:idx + 2])
    ex = re.sub(r'\(\d+(?:-\d+)?\)', '', ex)
    ex = re.sub(r'\s+', ' ', ex).strip()
    parts = []
    if stem:
        parts.append('【题干】' + stem)
    parts.append('【原文定位】' + ex)
    return '\n'.join(parts)


def _blocks(lines, start_re, lo, hi):
    """返回 [(qno, start_idx, end_idx)]"""
    rx = re.compile(start_re)
    starts = []
    for i, l in enumerate(lines):
        m = rx.match(l.text)
        if m:
            n = int(m.group(1))
            if lo <= n <= hi:
                starts.append((n, i))
    out = []
    for k, (n, i) in enumerate(starts):
        e = starts[k + 1][1] if k + 1 < len(starts) else len(lines)
        out.append((n, i, e))
    return out


def _parse_flow_cloze(flow, sa, sb):
    if sa < 0 or sb <= sa:
        return {}
    body = flow[sa:sb]
    first = find_text(body, r'^\s*2[6-9]\s*[\.、]?\s*答案')
    if first < 0:
        first = 0
    body = body[first:]
    res = {}
    for n, s, e in _blocks(body, r'^\s*(\d{2})\s*[\.、]?\s*答案[:：]\s*([A-O])', 26, 35):
        m = re.match(r'^\s*\d{2}\s*[\.、]?\s*答案[:：]\s*([A-O])', body[s].text)
        ans = m.group(1) if m else ''
        expl = join_mixed([l.text for l in body[s + 1:e]])
        expl = re.sub(r'^详解[:：]\s*', '', expl)
        res[n] = {'answer': ans, 'explanation': expl}
    return res


def _parse_flow_matching(flow, sb, sc):
    if sb < 0 or sc <= sb:
        return {}
    body = flow[sb:sc]
    first = find_text(body, r'^\s*3[6-9]\s*[\.、]')
    if first < 0:
        first = 0
    body = body[first:]
    res = {}
    for n, s, e in _blocks(body, r'^\s*(\d{2})\s*[\.、]\s*\S', 36, 45):
        blk = body[s:e]
        di = find_text(blk, r'详解[:：]')
        expl = ''
        if di >= 0:
            expl = join_mixed([l.text for l in blk[di:e]])
            expl = re.sub(r'^详解[:：]\s*', '', expl)
        m = re.search(r'故选\s*([A-Z])', expl)
        ans = m.group(1) if m else ''
        if not ans:
            m = re.search(r'\[([A-Z])\]', blk[0].text)
            if m:
                ans = m.group(1)
        res[n] = {'answer': ans, 'explanation': expl}
    return res


def _strip_label(txt):
    if OCR_MODE:
        # OCR 卷里段落标签可能退化成 "I " (没有右括号), 字母也可能被认错
        return re.sub(r'^\s*(?:\[[A-Z]\]|[A-Z][\)\uff09]|[A-Z]\s*[\.\u3001]|[A-Z]\s+(?=[A-Za-z]))\s*', '', txt)
    return re.sub(r'^\s*(?:\[[A-Z]\]|[A-Z][\)\uff09]|[A-Z]\s*[\.\u3001])\s*', '', txt)


def _cut_block(blk, pats):
    rx = re.compile(pats)
    for i, l in enumerate(blk):
        if i == 0:
            continue
        if rx.search(l.text):
            return blk[:i]
    return blk


def _parse_flow_reading(flow, sc, end):
    if sc < 0:
        return {}
    body = flow[sc:end]
    first = find_text(body, r'^\s*4[6-9]\s*[\.、]?\s*答案')
    if first < 0:
        first = 0
    body = body[first:]
    res = {}
    for n, s, e in _blocks(body, r'^\s*(\d{2})\s*[\.、]?\s*答案[:：]\s*([ABCD])', 46, 55):
        m = re.match(r'^\s*\d{2}\s*[\.、]?\s*答案[:：]\s*([ABCD])', body[s].text)
        ans = m.group(1) if m else ''
        blk = _cut_block(body[s + 1:e], r'^\s*Passage\s+(One|Two|Three|Four)\s*$|全文翻译|详解详析')
        expl = join_mixed([l.text for l in blk])
        res[n] = {'answer': ans, 'explanation': expl}
    return res


# OCR 把 "C）" 认成 "©" / "O" / "0" 之类 (注意 O 在匹配/选词填空里是合法选项)
_OCR_LETTER = {'©': 'C', '0': 'C', '〇': 'C', 'Q': 'C', '○': 'C'}
# 【定位】句里 "X）段" 的 X 常被 OCR 成数字
_OCR_LOC_LETTER = {'1': 'I', '0': 'O', '©': 'C', '〇': 'C'}

_COL_MARK_RE = re.compile(r'([A-Za-z©0〇Q○])\s*[\)\uff09]?\s*【精析】')
_COL_LOC_RE = re.compile(r'([A-Za-z0-9©〇])\s*[\)\uff09]\s*段')
_COL_TAIL_RES = (
    re.compile(r'答案\s*为\s*([A-Za-z])(?![A-Za-z]{2})'),
    re.compile(r'故\s*选\s*([A-Za-z])(?![A-Za-z]{2})'),
    re.compile(r'故\s*([A-Za-z])\s*[\)\uff09]?\s*为答案'),
    re.compile(r'(?:应该|应|由此|因此)\s*为\s*([A-Za-z])(?![A-Za-z]{2})'),
)


def _col_answer(txt, valid='ABCD'):
    """从答案块文本里取答案字母 (三票投票)。

    OCR 的文本层经常把字母认错, 而且错的部位不固定:
      * 块首标记 "X）【精析】"  —— C 常被认成 ©/O;
      * 【定位】句 "定位到原文 X）段" —— I 常被认成 1;
      * 结尾结论句 "答案为X" —— I 常被认成 D。
    三处各投一票, 少数服从多数; 平票时依次信任 标记 > 结论 > 定位。
    """
    votes = {}

    def vote(c, w):
        if c and c in valid:
            votes[c] = votes.get(c, 0) + w

    i = txt.find('【精析】')
    loc_txt = txt[:i] if i >= 0 else txt
    ms = list(_COL_LOC_RE.finditer(loc_txt))
    if ms:
        c = ms[-1].group(1).upper()
        vote(_OCR_LOC_LETTER.get(c, c), 1)

    tail = ''
    tail_pos = -1
    for rx in _COL_TAIL_RES:
        for m in rx.finditer(txt):
            if m.end() > tail_pos:
                tail_pos = m.end()
                tail = m.group(1).upper()
    vote(_OCR_LETTER.get(tail, tail), 1)

    m = _COL_MARK_RE.search(txt)
    mark = ''
    if m:
        mark = m.group(1).upper()
        mark = _OCR_LETTER.get(mark, mark)
    vote(mark, 1)

    if not votes:
        return ''
    best = max(votes.values())
    for c in (mark, tail):
        if votes.get(c) == best:
            return c
    for c, v in votes.items():
        if v == best:
            return c
    return ''


def _seg_cuts(lines):
    """返回"断点"下标集合: 跨入一个完全不含 【定位】/【精析】 的区域时断开。

    全文翻译被 OCR 切成左右两半后, 常有一半漏过整行判定, 变成孤立的一行。
    这些行必须和答案块切断, 否则会污染解析文本。
    """
    has = {}
    for l in lines:
        if '【定位】' in l.text or '【精析】' in l.text or '【译文】' in l.text:
            has[l.seg] = True
    cuts = set()
    for i in range(1, len(lines)):
        if lines[i].seg != lines[i - 1].seg and not has.get(lines[i].seg):
            cuts.add(i)
    return cuts


def _col_blocks(lines, hdr_re):
    """按 header 切块, 返回 [(题号, 起始下标, 结束下标)]"""
    idx = [i for i, l in enumerate(lines) if hdr_re.match(l.text)]
    out = []
    for k, i in enumerate(idx):
        e = idx[k + 1] if k + 1 < len(idx) else len(lines)
        out.append((int(hdr_re.match(lines[i].text).group(1)), i, e))
    return out


def _col_expl(lines, s, e, cuts):
    """取 [s, e) 中从 【精析】 开始、且不跨断点的解析文本"""
    ji = -1
    for i in range(s, e):
        if '【精析】' in lines[i].text:
            ji = i
            break
    if ji < 0:
        return ''
    end = e
    for i in range(ji + 1, e):
        if i in cuts:
            end = i
            break
    expl = join_mixed([l.text for l in lines[ji:end]])
    expl = re.sub(r'^\s*[A-Za-z©O0〇Q]?\s*[\)\uff09]?\s*【精析】\s*', '', expl)
    return expl


def _parse_col_cloze(cl):
    res = {}
    cuts = _seg_cuts(cl)
    hdr = re.compile(r'^\s*(\d{2})\s*[\.、]?\s*(?:【译文】|[A-O]\s*[\)\uff09]?\s*【精析】)')
    for n, s, e in _col_blocks(cl, hdr):
        blk = cl[s:e]
        txt = join_mixed([l.text for l in blk])
        m = re.match(r'^\s*\d{2}\s*[\.、]?\s*([A-O])\s*[\)\uff09]', blk[0].text)
        ans = m.group(1) if m else ''
        if not ans:
            m = re.search(r'([A-O])\s*[\)\uff09]?\s*【精析】', txt)
            if m:
                ans = m.group(1)
        res[n] = {'answer': ans, 'explanation': _col_expl(cl, s, e, cuts)}
    return res


def _parse_col_matching(ml):
    res = {}
    cuts = _seg_cuts(ml)
    for n, s, e in _col_blocks(ml, re.compile(r'^\s*(\d{2})\s*[\.、]?\s*【译文】')):
        txt = join_mixed([l.text for l in ml[s:e]])
        res[n] = {'answer': _col_answer(txt, valid='ABCDEFGHIJKLMNO'),
                  'explanation': _col_expl(ml, s, e, cuts)}
    return res


def _parse_col_reading(rl):
    res = {}
    cuts = _seg_cuts(rl)
    blocks = _col_blocks(rl, re.compile(r'^\s*(\d{2})\s*[\.、]?\s*【定位】'))
    parsed = [b[0] for b in blocks]
    if len(blocks) == 10:
        # OCR 常把题号认错 (如 51 -> 53), 只要块数对就按位置重新编号
        if set(parsed) != set(range(46, 56)):
            parsed = list(range(46, 56))
    for (n, s, e), num in zip(blocks, parsed):
        txt = join_mixed([l.text for l in rl[s:e]])
        res[num] = {'answer': _col_answer(txt),
                    'explanation': _col_expl(rl, s, e, cuts)}
    return res


# ================================================================ 组装
def build_xdf(no):
    global OCR_MODE
    qpath = os.path.join(XDF_DIR, 'CET6_模拟卷%02d_试题.pdf' % no)
    apath = os.path.join(XDF_DIR, 'CET6_模拟卷%02d_答案解析.pdf' % no)
    ocr = no >= 6
    OCR_MODE = ocr
    try:
        q, w1 = xdf_parse_question(qpath, ocr=ocr)
        a, w2 = xdf_parse_answer(apath, ocr=ocr)
    finally:
        OCR_MODE = False
    warn = w1 + w2

    out = {
        'id': 'mock-%02d' % no,
        'kind': 'mock',
        'title': '新东方模拟卷%02d' % no,
        'audio': 'audio/CET6_模拟卷%02d_听力.mp3' % no,
    }

    # writing
    w = q.get('writing', {})
    aw = a.get('writing', {})
    wd = {}
    put(wd, 'prompt', w.get('prompt'))
    put(wd, 'model', aw.get('model'))
    put(wd, 'analysis', aw.get('analysis'))
    if wd:
        out['writing'] = wd

    # listening
    la = {x['no']: x for x in a.get('listening_answers', [])}
    lst = []
    for item in q.get('listening', []):
        n = item['no']
        d = {'no': n, 'options': item['options']}
        put(d, 'answer', la.get(n, {}).get('answer', ''))
        put(d, 'explanation', la.get(n, {}).get('explanation', ''))
        lst.append(d)
    if lst:
        out['listening'] = lst

    # cloze
    cl = q.get('cloze')
    if cl:
        ca = a.get('cloze_answers', {})
        qs = []
        for n in range(26, 36):
            d = {'no': n}
            put(d, 'answer', ca.get(n, {}).get('answer', ''))
            put(d, 'explanation', ca.get(n, {}).get('explanation', ''))
            qs.append(d)
        cl['questions'] = qs
        out['cloze'] = cl

    # matching
    mt = q.get('matching')
    if mt:
        ma = a.get('matching_answers', {})
        for d in mt['questions']:
            n = d['no']
            put(d, 'answer', ma.get(n, {}).get('answer', ''))
            put(d, 'explanation', ma.get(n, {}).get('explanation', ''))
        out['matching'] = mt

    # reading
    rd = q.get('reading')
    if rd:
        ra = a.get('reading_answers', {})
        for p in rd:
            for d in p['questions']:
                n = d['no']
                put(d, 'answer', ra.get(n, {}).get('answer', ''))
                put(d, 'explanation', ra.get(n, {}).get('explanation', ''))
        out['reading'] = rd

    # translation
    tr = q.get('translation', {})
    td = {}
    put(td, 'source', tr.get('source'))
    put(td, 'reference', a.get('translation_reference'))
    put(td, 'analysis', a.get('translation_analysis'))
    if td:
        out['translation'] = td

    return out, warn


# ================================================================ 环球青藤
def _hq_key(path):
    """从答案区解析题号->字母"""
    lines = load_lines(path)
    i = find_text(lines, r'参考答案与评分参考|^答案')
    keys = {}
    if i < 0:
        return keys, lines, i
    body = lines[i:]
    for l in body:
        for m in re.finditer(r'(?<![\d])(\d{1,2})\s*[\.、]?\s*([A-Z])(?![A-Za-z])', l.text):
            n = int(m.group(1))
            keys.setdefault(n, m.group(2))
    return keys, lines, i


def build_hq710():
    path = os.path.join(HQ_DIR, 'CET6_模拟卷_710分完整题型_含答案.pdf')
    lines = load_lines(path)
    keys, _, _ = _hq_key(path)
    warn = []
    out = {
        'id': 'huanqiu-710',
        'kind': 'mock',
        'title': '环球青藤710分模拟卷',
        'audio': '',
    }

    p1 = find_text(lines, r'Part\s*I\s*Writing')
    p2 = find_text(lines, r'Part\s*II\s*Listening')
    p3 = find_text(lines, r'Part\s*III\s*Reading')
    p4 = find_text(lines, r'Part\s*IV\s*Translation')
    ans_i = find_text(lines, r'参考答案与评分参考')

    # writing
    if p1 >= 0 and p2 > p1:
        body = lines[p1 + 1:p2]
        d0 = find_text(body, r'Directions')
        if d0 >= 0:
            body = body[d0:]
        prompt = fix_ocr_en(join_en([l.text for l in body]))
        wd = {'prompt': prompt}
        if ans_i >= 0:
            m0 = find_text(lines, r'写作参考范文', ans_i)
            m1 = find_text(lines, r'听力理解', ans_i)
            if m0 >= 0:
                e = m1 if m1 > m0 else len(lines)
                model = fix_ocr_en(join_en([l.text for l in lines[m0 + 1:e]]))
                put(wd, 'model', model)
        out['writing'] = wd

    # listening
    if p2 >= 0 and p3 > p2:
        qs = find_question_starts(lines, set(range(1, 26)), start=p2, end=p3)
        order = sorted(qs.items())
        lst = []
        for i, (n, s) in enumerate(order):
            e = order[i + 1][1] if i + 1 < len(order) else p3
            mc = parse_mcq(lines, s, e, want_stem=False)
            if not mc:
                warn.append('listening %d 解析失败' % n)
                continue
            d = {'no': n, 'options': mc['options']}
            put(d, 'answer', keys.get(n, ''))
            lst.append(d)
        if lst:
            out['listening'] = lst

    if p3 >= 0:
        sa = find_text(lines, r'Section\s*A', p3)
        sb = find_text(lines, r'Section\s*B', p3)
        sc = find_text(lines, r'Section\s*C', p3)
        end_all = p4 if p4 > p3 else len(lines)

        if sa >= 0 and sb > sa:
            q = find_text(lines, r'Questions\s*26\s*to\s*35', sa, sb)
            if q < 0:
                q = find_text(lines, r'Questions\s*\d+\s*to\s*\d+', sa, sb)
            if q < 0:
                q = find_text(lines, r'more than once', sa, sb)
            bank_i = -1
            for i in range(q + 1, sb):
                if re.match(r'^\s*A[\)\uff09]', lines[i].text):
                    bank_i = i
                    break
            if q >= 0 and bank_i > 0:
                plines = lines[q + 1:bank_i]
                paras = build_paragraphs(plines)
                passage = '\n'.join(para_text(p) for p in paras)
                passage, got = mark_blanks(passage, 26, 35,
                                           protect=['analysis of 30 studies'])
                if len(got) != 10:
                    warn.append('cloze: 仅识别到 %d 个空位 %s' % (len(got), got))
                bank = parse_bank(lines[bank_i:sb])
                if len(bank) != 15:
                    warn.append('cloze: 词库仅 %d 项' % len(bank))
                qs2 = []
                for n in range(26, 36):
                    d = {'no': n}
                    put(d, 'answer', keys.get(n, ''))
                    qs2.append(d)
                out['cloze'] = {'passage': passage, 'bank': bank, 'questions': qs2}

        if sb >= 0 and sc > sb:
            a_i = -1
            for i in range(sb + 1, sc):
                if re.match(r'^\s*A[\)\uff09]', lines[i].text):
                    a_i = i
                    break
            if a_i > 0:
                ds = find_text(lines, r'Answer\s*Sheet\s*2', sb, a_i)
                title_i = (ds + 1) if ds >= 0 else a_i - 1
                title = ''
                if sb < title_i < a_i:
                    title = fix_ocr_en(join_en([lines[title_i].text]))
                st = find_question_starts(lines, set(range(36, 46)), start=a_i, end=sc)
                first_st = min(st.values()) if st else sc
                paras = _labeled_paragraphs(lines, a_i, first_st)
                plist = [{'label': p['label'], 'text': _strip_label(para_text(p['lines']))}
                         for p in paras]
                order = sorted(st.items())
                qs3 = []
                for i, (n, s) in enumerate(order):
                    e = order[i + 1][1] if i + 1 < len(order) else sc
                    txt = fix_ocr_en(join_en([l.text for l in lines[s:e]]))
                    txt = re.sub(r'^\s*\d{1,2}\s*[\.、\uff0c]?\s*', '', txt)
                    d = {'no': n, 'statement': txt}
                    put(d, 'answer', keys.get(n, ''))
                    qs3.append(d)
                out['matching'] = {'title': title, 'paragraphs': plist, 'questions': qs3}

        if sc >= 0:
            marks = []
            for i in range(sc, end_all):
                t = lines[i].text.strip()
                if re.match(r'^Passage\s+(One|Two)$', t):
                    marks.append((i, t))
            rd = []
            for k, (mi, name) in enumerate(marks):
                nxt = marks[k + 1][0] if k + 1 < len(marks) else end_all
                q = find_text(lines, r'Questions\s*\d+\s*to\s*\d+', mi, nxt)
                pstart = (q + 1) if q >= 0 else mi + 1
                st = find_question_starts(lines, set(range(46, 56)), start=pstart, end=nxt)
                first_q = min(st.values()) if st else nxt
                paras = build_paragraphs(lines[pstart:first_q])
                passage = '\n'.join(para_text(p) for p in paras)
                order = sorted(st.items())
                qs4 = []
                for i, (n, s) in enumerate(order):
                    e = order[i + 1][1] if i + 1 < len(order) else nxt
                    mc = parse_mcq(lines, s, e, want_stem=True)
                    if not mc:
                        warn.append('reading %d 解析失败' % n)
                        continue
                    d = {'no': n}
                    put(d, 'stem', mc['stem'])
                    d['options'] = mc['options']
                    put(d, 'answer', keys.get(n, ''))
                    qs4.append(d)
                rd.append({'title': name, 'passage': passage, 'questions': qs4})
            if rd:
                out['reading'] = rd

    if p4 >= 0:
        body = lines[p4 + 1:ans_i if ans_i > p4 else len(lines)]
        body = [l for l in body if re.search(r'[\u4e00-\u9fff]', l.text)]
        body = [l for l in body if not re.search(r'答题卡|Directions|Answer\s*Sheet', l.text)]
        td = {}
        if body:
            put(td, 'source', join_cn([l.text for l in body]))
        if ans_i >= 0:
            r0 = find_text(lines, r'翻译参考译文', ans_i)
            if r0 >= 0:
                ref = fix_ocr_en(join_en([l.text for l in lines[r0 + 1:]]))
                put(td, 'reference', ref)
        if td:
            out['translation'] = td

    return out, warn


def build_cc01():
    path = os.path.join(HQ_DIR, 'CET6_冲刺卷01_现行题型_无听力.pdf')
    lines = load_lines(path)
    warn = []
    out = {
        'id': 'huanqiu-chongci-01',
        'kind': 'mock',
        'title': '环球青藤冲刺卷01',
        'audio': '',
    }

    # 答案
    keys = {}
    ai = find_text(lines, r'参考答案')
    if ai >= 0:
        for l in lines[ai:]:
            txt = l.text.strip()
            ms = list(re.finditer(r'(\d{2})\s*-\s*(\d{2})', txt))
            for k, m in enumerate(ms):
                lo, hi = int(m.group(1)), int(m.group(2))
                if not (lo == 36 or lo == 46 or lo == 56):
                    continue
                e = ms[k + 1].start() if k + 1 < len(ms) else len(txt)
                letters = re.findall(r'[A-Z]', txt[m.end():e])
                for j, ch in enumerate(letters):
                    if lo + j <= hi:
                        keys[lo + j] = ch

    p1 = find_text(lines, r'Part\s*I\s*Writing')
    cloze_i = find_text(lines, r'^\s*36[\u3001,]')
    sb = find_text(lines, r'^\s*Section\s*B\s*$')
    sc = find_text(lines, r'^\s*Section\s*C\s*$')
    p6 = find_text(lines, r'Part\s*VI\s*Translation')

    # writing
    if p1 >= 0 and cloze_i > p1:
        body = lines[p1 + 1:cloze_i]
        d0 = find_text(body, r'Directions')
        if d0 >= 0:
            body = body[d0:]
        prompt = fix_ocr_en(join_en([l.text for l in body]))
        put(out, 'writing', {'prompt': prompt})

    # cloze 36-45 -> 26-35
    if cloze_i >= 0 and sb > cloze_i:
        bank_i = -1
        for i in range(cloze_i + 1, sb):
            if re.match(r'^\s*A\s*[\.、]', lines[i].text):
                bank_i = i
                break
        plines = lines[cloze_i + 1:bank_i if bank_i > 0 else sb]
        paras = build_paragraphs(plines)
        passage = '\n'.join(para_text(p) for p in paras)
        passage, got = mark_blanks(passage, 36, 45, offset=-10)
        if len(got) != 10:
            warn.append('cloze: 仅识别到 %d 个空位 %s' % (len(got), got))
        bank = {}
        for l in (lines[bank_i:sb] if bank_i > 0 else []):
            m = re.match(r'^\s*([A-O])\s*[\.、]\s*(\S+)\s*$', l.text.strip())
            if m:
                bank[m.group(1)] = m.group(2)
        if len(bank) != 15:
            warn.append('cloze: 词库仅 %d 项' % len(bank))
        qs = []
        for k in range(10):
            d = {'no': 26 + k}
            put(d, 'answer', keys.get(36 + k, ''))
            qs.append(d)
        out['cloze'] = {'passage': passage, 'bank': bank, 'questions': qs}

    # matching 46-55 -> 36-45
    if sb >= 0 and sc > sb:
        a_i = -1
        for i in range(sb + 1, sc):
            if re.match(r'^\s*A\s*[\.、]', lines[i].text):
                a_i = i
                break
        # 标题: 短文说明之后的独立短行
        hdr_i = find_text(lines, r'根据下列短文', sb, a_i if a_i > 0 else sc)
        title = ''
        if hdr_i >= 0 and a_i > hdr_i + 1:
            title = fix_ocr_en(join_en([lines[hdr_i + 1].text]))
        st = find_question_starts(lines, set(range(46, 56)),
                                  start=a_i if a_i > 0 else sb, end=sc)
        order = sorted(st.items())
        first_st = order[0][1] if order else sc
        paras = _labeled_paragraphs(lines, a_i, first_st)
        # 首个陈述句没有题号, 混在最后一个段落之后 —— 用行距把它从末段剥离
        extra = []
        if paras:
            sub = build_paragraphs(paras[-1]['lines'])
            if len(sub) > 1:
                cut = paras[-1]['lines'].index(sub[-1][0])
                extra = paras[-1]['lines'][cut:]
                paras[-1]['lines'] = paras[-1]['lines'][:cut]
        plist = [{'label': p['label'], 'text': _strip_label(para_text(p['lines']))}
                 for p in paras]
        qs = []
        if extra:
            d = {'no': 36,
                 'statement': fix_ocr_en(join_en([l.text for l in extra]))}
            put(d, 'answer', keys.get(46, ''))
            qs.append(d)
        for i, (n, s) in enumerate(order):
            e = order[i + 1][1] if i + 1 < len(order) else sc
            txt = fix_ocr_en(join_en([l.text for l in lines[s:e]]))
            txt = re.sub(r'^\s*\d{1,2}\s*[\.、\uff0c]?\s*', '', txt)
            d = {'no': 36 + len(qs), 'statement': txt}
            put(d, 'answer', keys.get(n, ''))
            qs.append(d)
        out['matching'] = {'title': title, 'paragraphs': plist, 'questions': qs}

    # reading 56-65 -> 46-55
    if sc >= 0:
        end_all = p6 if p6 > sc else len(lines)
        starts = []
        for i in range(sc, end_all):
            if re.search(r'根据下列短文', lines[i].text):
                starts.append(i)
        rd = []
        for k, mi in enumerate(starts):
            nxt = starts[k + 1] if k + 1 < len(starts) else end_all
            pstart = mi + 1
            st = {}
            for i in range(pstart, nxt):
                t = lines[i].text.strip()
                m = re.match(r'^(\d{2})[\u3001,\.]\s*(.*)$', t)
                if m and 56 <= int(m.group(1)) <= 65:
                    st[int(m.group(1))] = i
            order = sorted(st.items())
            if not order:
                continue
            s0 = order[0][1]
            # 每篇第一题没有题号: 从第一题选项往上找题干起点
            qstart = _unnumbered_q_start(lines, pstart, s0)
            if qstart is None:
                qstart = s0
            paras = build_paragraphs(lines[pstart:qstart])
            passage = '\n'.join(para_text(p) for p in paras)
            qs = []
            if qstart < s0:
                mc = parse_mcq(lines, qstart, s0, want_stem=True, opt_re=OPT_RE_DOT)
                if mc:
                    d = {'no': 0}
                    put(d, 'stem', mc['stem'])
                    d['options'] = mc['options']
                    put(d, 'answer', keys.get(order[0][0] - 1, ''))
                    qs.append(d)
                else:
                    warn.append('reading 首题解析失败')
            for i, (n, s) in enumerate(order):
                e = order[i + 1][1] if i + 1 < len(order) else nxt
                mc = parse_mcq(lines, s, e, want_stem=True, opt_re=OPT_RE_DOT)
                if not mc:
                    warn.append('reading %d 解析失败' % n)
                    continue
                d = {'no': 0}
                put(d, 'stem', mc['stem'])
                d['options'] = mc['options']
                put(d, 'answer', keys.get(n, ''))
                qs.append(d)
            for kk, dd in enumerate(qs):
                dd['no'] = 46 + (5 if k > 0 else 0) + kk
            if qs:
                rd.append({'title': 'Passage One' if k == 0 else 'Passage Two',
                           'passage': passage, 'questions': qs})
        if rd:
            out['reading'] = rd

    return out, warn


def _unnumbered_q_start(lines, pstart, s0):
    """找无题号首题的题干起始行: 从第一个选项行往上, 直到题干以 ? 或 ___ 结尾"""
    fo = -1
    for j in range(s0 - 1, pstart - 1, -1):
        if re.match(r'^\s*[ABCD]\s*[\.\u3001\)\uff09]', lines[j].text.strip()):
            fo = j
        else:
            break
    if fo < 0:
        return None
    st = fo - 1
    if st < pstart:
        return None
    while st > pstart and not re.search(r'[?？]\s*$|[_]{2,}\s*[.。]?\s*$',
                                        lines[st].text.strip()):
        st -= 1
        if fo - st > 4:
            return None
    return st


def build_cc02():
    path = os.path.join(HQ_DIR, 'CET6_冲刺卷02_现行题型_无听力.pdf')
    lines = load_lines(path)
    warn = []
    out = {
        'id': 'huanqiu-chongci-02',
        'kind': 'mock',
        'title': '环球青藤冲刺卷02',
        'audio': '',
    }

    # 答案 + 解析
    ai = find_text(lines, r'^\s*答案\s*$')
    ans = {}
    expl = {}
    if ai >= 0:
        body = lines[ai:]
        for n, s, e in _blocks(body, r'^\s*(\d{2})\s*[\.、]?\s*答案\s*([A-Z])\s*[\u3002\.]', 21, 75):
            m = re.match(r'^\s*\d{2}\s*[\.、]?\s*答案\s*([A-Z])', body[s].text)
            ans[n] = m.group(1) if m else ''
            txt = join_mixed([l.text for l in body[s:e]])
            txt = re.sub(r'^\s*\d{2}\s*[\.、]?\s*答案\s*[A-Z]\s*[\u3002\.]\s*', '', txt)
            expl[n] = txt

    p2 = find_text(lines, r'Part\s*[\u2161\u2162II]+\s*Reading')
    p3 = find_text(lines, r'Part\s*[\u2162\u2163III]+\s*Vocabulary')
    p5 = find_text(lines, r'Part\s*[\u2164V]+\s*Writing')

    # reading: 4 篇, 21-40 -> 46-65
    starts = []
    if p2 >= 0:
        for i in range(p2, p3 if p3 > p2 else len(lines)):
            if re.match(r'^\s*Questions\s+\d+\s+to\s+\d+\s+are\s+based', lines[i].text.strip()):
                starts.append(i)
    names = ['Passage One', 'Passage Two', 'Passage Three', 'Passage Four']
    rd = []
    for k, mi in enumerate(starts):
        nxt = starts[k + 1] if k + 1 < len(starts) else (p3 if p3 > 0 else len(lines))
        pstart = mi + 1
        st = find_question_starts(lines, set(range(21, 41)), start=pstart, end=nxt, xmax=80)
        first_q = min(st.values()) if st else nxt
        paras = build_paragraphs(lines[pstart:first_q])
        passage = '\n'.join(para_text(p) for p in paras)
        order = sorted(st.items())
        qs = []
        for i, (n, s) in enumerate(order):
            e = order[i + 1][1] if i + 1 < len(order) else nxt
            mc = parse_mcq(lines, s, e, want_stem=True)
            if not mc:
                warn.append('reading %d 解析失败' % n)
                continue
            d = {'no': n + 25}
            put(d, 'stem', mc['stem'])
            d['options'] = mc['options']
            put(d, 'answer', ans.get(n, ''))
            put(d, 'explanation', expl.get(n, ''))
            qs.append(d)
        rd.append({'title': names[k] if k < len(names) else 'Passage %d' % (k + 1),
                   'passage': passage, 'questions': qs})
    if rd:
        out['reading'] = rd

    # writing
    if p5 >= 0:
        e = ai if ai > p5 else len(lines)
        body = lines[p5 + 1:e]
        d0 = find_text(body, r'Directions')
        if d0 >= 0:
            body = body[d0:]
        prompt = fix_ocr_en(join_en([l.text for l in body]))
        wd = {'prompt': prompt}
        # 写作指导 + Sample Writing 在答案区
        if ai >= 0:
            g0 = find_text(lines, r'写作指导', ai)
            if g0 >= 0:
                s0 = find_text(lines, r'Sample\s*Writing', g0)
                if s0 >= 0:
                    guide = join_mixed([l.text for l in lines[g0 + 1:s0]])
                    put(wd, 'analysis', guide)
                    model = fix_ocr_en(join_en([l.text for l in lines[s0 + 1:]]))
                    put(wd, 'model', model)
        put(out, 'writing', wd)

    return out, warn


# ================================================================ 主流程
BUILDERS = {}
for _i in range(1, 11):
    BUILDERS['mock-%02d' % _i] = (lambda n=_i: build_xdf(n))
BUILDERS['huanqiu-710'] = build_hq710
BUILDERS['huanqiu-chongci-01'] = build_cc01
BUILDERS['huanqiu-chongci-02'] = build_cc02


def main(argv):
    only = None
    dump = None
    i = 1
    while i < len(argv):
        if argv[i] == '--only' and i + 1 < len(argv):
            only = argv[i + 1]
            i += 2
        elif argv[i] == '--dump' and i + 1 < len(argv):
            dump = argv[i + 1]
            i += 2
        else:
            i += 1

    if not os.path.isdir(OUT_DIR):
        os.makedirs(OUT_DIR)

    ids = [only] if only else list(BUILDERS.keys())
    allwarn = {}
    for pid in ids:
        if pid not in BUILDERS:
            print('unknown id: %s' % pid)
            continue
        try:
            data, warn = BUILDERS[pid]()
        except Exception as ex:
            import traceback
            traceback.print_exc()
            print('[FAIL] %s: %s' % (pid, ex))
            continue
        allwarn[pid] = warn
        p = os.path.join(OUT_DIR, pid + '.json')
        with io.open(p, 'w', encoding='utf-8') as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2))
        print('[OK] %s -> %s' % (pid, p))
        for w in warn:
            print('     ! %s' % w)
        if dump == pid:
            with io.open(os.path.join(OUT_DIR, pid + '.debug.txt'), 'w', encoding='utf-8') as f:
                f.write(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
