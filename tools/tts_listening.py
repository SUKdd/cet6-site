# -*- coding: utf-8 -*-
"""用 edge-tts 为真题合成听力音频（分角色 + 题目朗读 + 答题停顿）。

输出：D:\\CET6\\site\\public\\audio\\<pid>.mp3
缓存：tools\\_tts_cache\\  （按 音色+语速+文本 哈希，可断点续跑）
"""
import asyncio, hashlib, json, os, subprocess, sys, glob
import edge_tts
import imageio_ffmpeg

ROOT = r'D:\CET6\site'
DATA = os.path.join(ROOT, 'public', 'data', 'real')
AUDIO_OUT = os.path.join(ROOT, 'public', 'audio')
CACHE = os.path.join(ROOT, 'tools', '_tts_cache')
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

NARR = 'en-US-JennyNeural'
VOICE_W = 'en-US-AriaNeural'
VOICE_M = 'en-US-GuyNeural'
VOICE_B = 'en-US-ChristopherNeural'
VOICE_C = ['en-US-AndrewNeural', 'en-US-AvaNeural', 'en-US-BrianNeural']
RATE = '+0%'

DIRS = {
    'A': ("In this section, you will hear two long conversations. At the end of each conversation, "
          "you will hear four questions. Both the conversation and the questions will be spoken only once. "
          "After you hear a question, you must choose the best answer from the four choices marked A, B, C and D. "
          "Then mark the corresponding letter on Answer Sheet 1 with a single line through the centre."),
    'B': ("In this section, you will hear two passages. At the end of each passage, you will hear three or four "
          "questions. Both the passage and the questions will be spoken only once. After you hear a question, "
          "you must choose the best answer from the four choices marked A, B, C and D. Then mark the corresponding "
          "letter on Answer Sheet 1 with a single line through the centre."),
    'C': ("In this section, you will hear three recordings. At the beginning of each recording, you will hear some "
          "questions. After you hear a question, you must choose the best answer from the four choices marked A, B, C "
          "and D. Then mark the corresponding letter on Answer Sheet 1 with a single line through the centre."),
}
BASED = {'A': 'the conversation you have just heard.',
         'B': 'the passage you have just heard.',
         'C': 'the recording you have just heard.'}

SILENCES = {}


def silence(sec):
    key = '%.2f' % sec
    if key in SILENCES:
        return SILENCES[key]
    path = os.path.join(CACHE, 'silence_%s.mp3' % key)
    if not os.path.exists(path):
        subprocess.run([FFMPEG, '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
                        '-t', str(sec), '-c:a', 'libmp3lame', '-b:a', '48k', '-ar', '24000',
                        '-ac', '1', path], check=True, capture_output=True)
    SILENCES[key] = path
    return path


def seg_path(text, voice):
    h = hashlib.sha1(('%s|%s|%s' % (voice, RATE, text)).encode('utf-8')).hexdigest()[:20]
    return os.path.join(CACHE, h + '.mp3')


async def synth(text, voice, sem):
    path = seg_path(text, voice)
    if os.path.exists(path) and os.path.getsize(path) > 500:
        return path
    async with sem:
        for attempt in range(4):
            try:
                await edge_tts.Communicate(text, voice, rate=RATE).save(path)
                if os.path.getsize(path) > 500:
                    return path
            except Exception as e:
                if attempt == 3:
                    raise
                await asyncio.sleep(1.5 * (attempt + 1))
    return path


def build_plan(d):
    """返回 [(path_or_None, pause_seconds)]，None 表示静音占位"""
    plan = []
    stems = {int(k): v for k, v in (d.get('listeningStems') or {}).items()}
    runs = d.get('listeningScript') or []
    by_sec = {}
    for r in runs:
        by_sec.setdefault(r['section'], []).append(r)

    for sec in ('A', 'B', 'C'):
        if sec not in by_sec:
            continue
        plan.append((DIRS[sec], NARR, 1.5))
        for i, r in enumerate(by_sec[sec]):
            qs = list(range(r['from'], r['to'] + 1))
            line = 'Questions %d to %d are based on %s' % (r['from'], r['to'], BASED[sec])
            if sec == 'C':
                for n in qs:
                    st = stems.get(n)
                    if st:
                        plan.append(('Question %d. %s' % (n, st), NARR, 3.0))
                plan.append((None, 1.0))
                voice = VOICE_C[i % len(VOICE_C)]
                for l in r['lines']:
                    plan.append((l['text'], voice, 0.4))
                plan.append((None, 1.5))
            else:
                plan.append((line, NARR, 1.0))
                for l in r['lines']:
                    v = VOICE_W if l['speaker'] == 'W' else VOICE_M if l['speaker'] == 'M' else (
                        VOICE_B if sec == 'B' else NARR)
                    plan.append((l['text'], v, 0.4))
                plan.append((None, 1.0))
                for n in qs:
                    st = stems.get(n)
                    if st:
                        plan.append(('Question %d. %s' % (n, st), NARR, 7.0))
                plan.append((None, 1.0))
    return plan


async def build_paper(pid, d, sem):
    plan = build_plan(d)
    jobs = [(item[0], item[1]) for item in plan if item[0] is not None]
    paths = await asyncio.gather(*[synth(t, v, sem) for t, v in jobs])
    it = iter(paths)
    files = []
    for item in plan:
        if item[0] is None:
            files.append(silence(item[1]))
            continue
        files.append(next(it))
        if item[2]:
            files.append(silence(item[2]))
    lst = os.path.join(CACHE, pid + '.txt')
    with open(lst, 'w', encoding='utf-8') as w:
        for f in files:
            w.write("file '%s'\n" % f.replace('\\', '/'))
    out = os.path.join(AUDIO_OUT, pid + '.mp3')
    subprocess.run([FFMPEG, '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', out],
                   check=True, capture_output=True)
    return out, len(files)


async def main():
    sys.stdout.reconfigure(encoding='utf-8')
    os.makedirs(AUDIO_OUT, exist_ok=True)
    os.makedirs(CACHE, exist_ok=True)
    sem = asyncio.Semaphore(12)
    papers = {}
    for f in sorted(glob.glob(os.path.join(DATA, '*.json'))):
        pid = os.path.basename(f)[:-5]
        d = json.load(open(f, encoding='utf-8'))
        if d.get('listeningScript') and not d.get('sharedFrom'):
            papers[pid] = d

    only = sys.argv[1:] or None
    for pid, d in papers.items():
        if only and pid not in only:
            continue
        out = os.path.join(AUDIO_OUT, pid + '.mp3')
        if os.path.exists(out) and os.path.getsize(out) > 100000 and not only:
            print(pid, 'skip (exists)')
            continue
        try:
            path, n = await build_paper(pid, d, sem)
            print('%s ok  segments=%d  size=%.1fMB' % (pid, n, os.path.getsize(path) / 1e6), flush=True)
        except Exception as e:
            print(pid, 'FAILED', e, flush=True)

    # 共用卷指向同一音频
    for f in sorted(glob.glob(os.path.join(DATA, '*.json'))):
        pid = os.path.basename(f)[:-5]
        d = json.load(open(f, encoding='utf-8'))
        changed = False
        src = d.get('sharedFrom')
        if src:
            audio = 'audio/%s.mp3' % src
            if d.get('audio') != audio:
                d['audio'] = audio
                changed = True
        elif d.get('listeningScript'):
            audio = 'audio/%s.mp3' % pid
            if d.get('audio') != audio:
                d['audio'] = audio
                changed = True
        if changed:
            with open(f, 'w', encoding='utf-8') as w:
                json.dump(d, w, ensure_ascii=False, indent=1)
    print('done')


if __name__ == '__main__':
    asyncio.run(main())
