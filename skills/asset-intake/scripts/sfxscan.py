"""音效库建索引：原地扫描（不复制、不改动音效文件），为每个音效写客观特征，生成 sfx.json、波形图和 README。

用法：python3 intake.py sfx-scan [--force] [--workers 8]      （或直接 python3 sfxscan.py ...）
配置：../config.json 的 "sfx"：
  {"root": 音效库根目录, "index": 索引文件夹,
   "sources": [{"dir": "相对 root 的子文件夹", "prefix": "id 前缀", "source": "来源说明", "license": "授权说明"}]}
增量：路径、大小、修改时间都没变的文件直接沿用上次的结果；--force 全部重算。

只写事实，不写推荐：
  - 分类、文件名、时长、开头静音、最响点、起音、有效长度、频谱重心（明暗）、平坦度（噪声感/音调感）、包络起伏。
  - 一个文件里有几段独立的声音（中间有停顿）时，逐段记 hits，取用时可以只取其中一段。
  - 质量标记只有负面的（无法解码、静音、削波），没有"精选""推荐用于"。
同名 mp3/wav 成对时只登记一条：优先 wav，wav 损坏/是空文件/明显比另一份短时用另一份；另一份写进 alt。
内容完全相同的文件只登记第一个。
"""
import datetime, hashlib, json, os, re, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compat
from multiprocessing import Pool

import numpy as np

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
    FULLCFG = json.load(open(os.path.join(SKILL, 'config.json'), encoding='utf-8'))
except FileNotFoundError:
    FULLCFG = {}
CFG = FULLCFG.get('sfx') or {}
_x = lambda p: os.path.abspath(os.path.expanduser(p)) if p else ''
ROOT = _x(os.environ.get('ASSET_INTAKE_SFX_ROOT') or CFG.get('root', ''))
IDXDIR = _x(os.environ.get('ASSET_INTAKE_SFX_INDEX') or CFG.get('index', ''))
INDEX = os.path.join(IDXDIR, 'sfx.json')
WAVE = os.path.join(IDXDIR, 'wave')
AUDIO_EXT = {'.wav', '.mp3', '.m4a', '.aac', '.aif', '.aiff', '.flac', '.ogg', '.wma'}
PREF = ['.wav', '.aif', '.aiff', '.flac', '.m4a', '.aac', '.mp3', '.ogg', '.wma']
MUSIC_WORDS = ('BGM', 'bgm', '音乐', '配乐', '旋律')
SR = 48000
HOP = int(0.005 * SR)
WIN = int(0.01 * SR)


def probe(p):
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries',
                        'stream=codec_name,sample_rate,channels', '-of', 'json', p], capture_output=True, text=True, encoding='utf-8', errors='replace')
    try:
        s = json.loads(r.stdout)['streams'][0]
        return s.get('codec_name'), int(s.get('sample_rate', 0)), int(s.get('channels', 0))
    except Exception:
        return None, 0, 0


def decode(p):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', p, '-ac', '1', '-ar', str(SR), '-f', 'f32le', '-'],
                       capture_output=True)
    return np.frombuffer(r.stdout, np.float32) if r.returncode == 0 else None


def db(x):
    return float(20 * np.log10(max(float(x), 1e-9)))


def envelope_db(x):
    if len(x) < WIN:
        x = np.pad(x, (0, WIN - len(x)))
    fr = np.lib.stride_tricks.sliding_window_view(x, WIN)[::HOP]
    return 20 * np.log10(np.sqrt(np.mean(fr ** 2, axis=1) + 1e-12))


def find_hits(edb, thr, min_gap=0.12, min_len=0.03):
    """包络高于 thr 的区段；间隔短于 min_gap 的合并。返回 [(起帧, 止帧)]。"""
    on = edb > thr
    segs, i, n = [], 0, len(on)
    while i < n:
        if on[i]:
            j = i
            while j < n and on[j]:
                j += 1
            segs.append([i, j - 1]); i = j
        else:
            i += 1
    g = int(min_gap * SR / HOP)
    merged = []
    for s in segs:
        if merged and s[0] - merged[-1][1] <= g:
            merged[-1][1] = s[1]
        else:
            merged.append(s)
    m = int(min_len * SR / HOP)
    return [tuple(s) for s in merged if s[1] - s[0] >= m]


def spectral(seg):
    s = seg[:SR * 10]
    nf = 2048
    if len(s) < nf:
        s = np.pad(s, (0, nf - len(s)))
    fr = np.lib.stride_tricks.sliding_window_view(s, nf)[::1024] * np.hanning(nf)
    mag = np.abs(np.fft.rfft(fr, axis=1)) + 1e-9
    f = np.fft.rfftfreq(nf, 1 / SR)
    e = (mag ** 2).sum(1)
    w = e / e.sum()
    centroid = float(((mag * f).sum(1) / mag.sum(1) * w).sum())          # 幅度谱重心，按帧能量加权
    band = (f > 60) & (f < 16000)
    flat = np.exp(np.mean(np.log(mag[:, band]), 1)) / np.mean(mag[:, band], 1)
    return int(centroid), round(float((flat * w).sum()), 3)


def features(x):
    """单声道 48k 浮点 -> 客观特征（时间都相对文件开头）。"""
    edb = envelope_db(x)
    top = edb.max()
    thr = max(top - 40, -60)
    hits = find_hits(edb, thr) or [(int(np.argmax(edb)), int(np.argmax(edb)))]
    a0, a1 = hits[0][0], hits[-1][1]
    T = lambda k: round(k * HOP / SR, 3)
    hl = []
    for h0, h1 in hits:
        loc = edb[h0:h1 + 1]
        ip = h0 + int(np.argmax(loc))
        reach = np.where(edb[h0:ip + 1] >= loc.max() - 3)[0]
        hl.append({'t0': T(h0), 't1': T(h1 + WIN / HOP), 'peak_t': T(ip + WIN / 2 / HOP),
                   'attack': T(reach[0] if len(reach) else ip - h0), 'peak_db': round(float(loc.max()), 1)})
    ipk = int(np.argmax(edb))
    seg = x[a0 * HOP:a1 * HOP + WIN]
    centroid, flatness = spectral(seg)
    act = edb[a0:a1 + 1]
    return {
        'duration': round(len(x) / SR, 3),
        'peak_db': round(db(np.abs(x).max()), 1),
        'rms_db': round(db(np.sqrt(np.mean(seg ** 2))), 1),
        'lead': T(a0),
        'peak_t': T(ipk + WIN / 2 / HOP),
        'attack': hl[0]['attack'],
        'active': round(T(a1 - a0) + WIN / SR, 3),
        'centroid': centroid,
        'flatness': flatness,
        'env_std': round(float(np.std(act)), 1) if len(act) > 1 else 0.0,
        'clipped': int(np.sum(np.abs(x) >= 0.999)),
        'hits': hl[:40],
        'n_hits': len(hl),
    }, edb


def labels(ft, category, title):
    first = ft['hits'][0]
    d = ft['active'] if ft['n_hits'] == 1 else float(np.median([h['t1'] - h['t0'] for h in ft['hits']]))
    c = ft['centroid']
    L = {'长度': '极短' if d < 0.3 else '短' if d < 1 else '中' if d < 3 else '长' if d < 10 else '很长',
         '明暗': '闷' if c < 1500 else '中' if c < 4000 else '亮',
         '起音': '瞬间' if first['attack'] < 0.02 else '快' if first['attack'] < 0.1 else '渐入',
         '质地': '噪声感' if ft['flatness'] > 0.3 else '音调感' if ft['flatness'] < 0.08 else '混合'}
    if category == 'BGM' or any(w in title for w in MUSIC_WORDS):
        L['类型'] = '音乐'
    elif ft['n_hits'] >= 2:
        L['类型'] = '多段'
    elif ft['active'] > 3 and ft['env_std'] < 8:
        L['类型'] = '持续'
    else:
        L['类型'] = '单次'
    return L


def wave_png(x, ft, dst):
    import cv2
    compat.cv2_unicode_paths()
    Wd, Ht = 320, 100
    img = np.full((Ht, Wd, 3), 24, np.uint8)
    n = len(x)
    cols = np.array_split(np.abs(x), Wd)
    amp = np.array([c.max() if len(c) else 0 for c in cols])
    for i, a in enumerate(amp):
        h = int(min(a, 1) * 19)
        cv2.line(img, (i, 20 - h), (i, 20 + h), (200, 200, 200), 1)
    nf = 1024
    if n > nf:
        hop = max(1, (n - nf) // Wd)
        fr = np.lib.stride_tricks.sliding_window_view(x, nf)[::hop][:Wd] * np.hanning(nf)
        mag = 20 * np.log10(np.abs(np.fft.rfft(fr, axis=1)) + 1e-6)
        f = np.fft.rfftfreq(nf, 1 / SR)
        idx = np.clip(np.searchsorted(f, np.geomspace(60, 16000, 58)), 0, len(f) - 1)
        sp = mag[:, idx].T[::-1]
        sp = np.clip((sp - sp.max() + 70) / 70, 0, 1)
        sp = cv2.resize((sp * 255).astype(np.uint8), (Wd, 58), interpolation=cv2.INTER_NEAREST)
        img[42:100] = cv2.applyColorMap(sp, cv2.COLORMAP_MAGMA)
    sx = lambda t: int(t / max(ft['duration'], 1e-6) * (Wd - 1))
    for h in ft['hits']:
        cv2.line(img, (sx(h['t0']), 0), (sx(h['t0']), 41), (90, 160, 90), 1)
    cv2.line(img, (sx(ft['peak_t']), 0), (sx(ft['peak_t']), 41), (60, 60, 255), 1)
    cv2.imwrite(dst, img)


def sha1(p):
    h = hashlib.sha1()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def work(job):
    """job = (候选文件列表(按偏好排序), id, 分类, 来源信息)。挑一个能用的候选做分析。"""
    cands, cid, category, src_meta = job
    tried, best = [], None
    for rel in cands:
        p = os.path.join(ROOT, rel)
        codec, sr, ch = probe(p)
        x = decode(p) if codec else None
        if x is None or len(x) == 0:
            tried.append((rel, '无法解码')); continue
        if np.abs(x).max() < 1e-4:
            tried.append((rel, '纯静音或空文件')); continue
        tried.append((rel, None))
        if best is None:
            best = (rel, codec, sr, ch, x)
        elif len(x) > len(best[4]) * 1.1:          # 首选那份明显被截短：换成更完整的
            best = (rel, codec, sr, ch, x)
    if best is None:
        return {'cands': cands, 'error': '；'.join(f'{os.path.basename(r)} {e}' for r, e in tried)}
    rel, codec, sr, ch, x = best
    ft, _ = features(x)
    issues = []
    ext = os.path.splitext(rel)[1].lower()
    if ext == '.mp3' and codec != 'mp3':
        issues.append(f'后缀是 mp3，实际编码 {codec}（不影响使用）')
    for r, e in tried:
        if e:
            issues.append(f'同名的 {os.path.basename(r)} {e}，已改用 {os.path.basename(rel)}')
    if ft['clipped'] > max(50, ft['duration'] * SR * 0.0005):
        issues.append(f"削波 {ft['clipped']} 个采样点")
    if ft['lead'] > 0.3:
        issues.append(f"开头静音 {ft['lead']}s（取用时会自动切掉）")
    wave_png(x, ft, os.path.join(WAVE, cid + '.png'))
    st = os.stat(os.path.join(ROOT, rel))
    title = os.path.splitext(os.path.basename(rel))[0]
    e = {'id': cid, 'kind': 'audio', 'path': rel, 'title': title, 'category': category,
         'source': src_meta['source'], 'license': src_meta['license'], 'codec': codec, 'sr': sr, 'channels': ch}
    e.update(ft)
    e['labels'] = labels(ft, category, title)
    e['keywords'] = sorted({category, title} | set(t for t in re.split(r'[\s_\-—()（）.,，、]+', title) if t))
    e['issues'] = issues
    e['alt'] = [c for c in cands if c != rel]
    e['wave'] = f'wave/{cid}.png'
    e['size'], e['mtime'], e['sha1'] = st.st_size, int(st.st_mtime), sha1(os.path.join(ROOT, rel))
    return e


def collect():
    """返回 (待登记 [(候选列表, id, 分类, 来源)], 跳过 [(rel, 原因)])。"""
    items, skipped, used_ids = [], [], set()
    for src in CFG.get('sources', []):
        base = os.path.join(ROOT, src['dir'])
        if not os.path.isdir(base):
            print(f"[跳过来源] 找不到 {base}", file=sys.stderr)
            continue
        for dp, dns, fns in os.walk(base):
            dns[:] = sorted(d for d in dns if not d.startswith('.'))
            groups = {}
            for fn in sorted(fns):
                rel = compat.posix(os.path.relpath(os.path.join(dp, fn), ROOT))
                ext = os.path.splitext(fn)[1].lower()
                if fn.startswith('.'):
                    continue
                if ext not in AUDIO_EXT:
                    skipped.append((rel, f'不是音频（{ext or "无后缀"}）'))
                    continue
                groups.setdefault(os.path.splitext(fn)[0], []).append(fn)
            sub = os.path.relpath(dp, base)
            m = re.match(r'^(\d+)\s*(.*)$', os.path.basename(dp)) if sub != '.' else None
            num, category = (int(m.group(1)), m.group(2).strip()) if m else (0, os.path.basename(dp) if sub != '.' else '')
            for stem, fs in sorted(groups.items()):
                fs.sort(key=lambda f: PREF.index(os.path.splitext(f)[1].lower()))
                cid = f"{src['prefix']}{num:02d}_{re.sub(r'[^0-9A-Za-z一-鿿]+', '', stem)[:24] or 'x'}"
                k, base_id = 2, cid
                while cid in used_ids:
                    cid = f'{base_id}_{k}'; k += 1
                used_ids.add(cid)
                items.append(([compat.posix(os.path.relpath(os.path.join(dp, f), ROOT)) for f in fs], cid, category, src))
    return items, skipped


def write_readme(idx):
    by = {}
    for c in idx['clips']:
        by.setdefault(c['category'], []).append(c)
    lines = ['# 音效索引', '',
             f"由 `asset-intake/scripts/sfxscan.py` 自动生成（{idx['updated']}），**不要手改**；重新扫描：`python3 intake.py sfx-scan`。", '',
             f"- 音效根目录（只读，原地登记，不复制）：`{ROOT}`",
             f"- 共 {idx['count']} 条（同名 mp3/wav 只算一条，另一份在 `alt`）；跳过 {len(idx['skipped'])} 个文件（原因见 sfx.json 的 skipped）",
             '- 来源与授权：']
    for s in CFG.get('sources', []):
        lines.append(f"  - `{s['dir']}`：{s['source']}；{s['license']}")
    lines += ['', '## 字段', '',
              '只记客观事实，不做推荐、不分精选：',
              '- `lead` 开头静音秒数，`peak_t` 最响点（距文件开头），`attack` 第一段的起音时长，`active` 从第一段开头到最后一段结尾',
              '- `hits`：文件里中间有停顿（≥0.12s）的独立声音段，各自的起止、最响点、起音；`n_hits` 段数（波形图上绿线是每段开头）',
              '- `centroid` 幅度谱重心 Hz（越高越亮），`flatness` 频谱平坦度（越高越像噪声），`env_std` 包络起伏 dB（越小越平稳）',
              '- `labels`：长度（极短/短/中/长/很长，多段时按单段中位数）、明暗（闷/中/亮）、起音（瞬间/快/渐入）、质地（噪声感/混合/音调感）、类型（单次/多段/持续/音乐），由上面数值按固定阈值换算',
              '- `issues`：已知问题（削波、开头静音长、同名另一份损坏、后缀与编码不符）',
              '- `wave`：波形（上，红线最响点、绿线各段开头）+ 对数频谱（下）', '',
              '## 分类', '', '| 分类 | 条数 |', '|---|---|']
    for k in sorted(by, key=lambda k: -len(by[k])):
        lines.append(f'| {k} | {len(by[k])} |')
    open(os.path.join(IDXDIR, 'README.md'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')


def update_registry(idx):
    """更新 shortvideo-toolkit 登记表里的音效数量；音效库还没登记时新加一条（kind=audio）。"""
    reg = os.path.expanduser(os.environ.get('ASSET_INTAKE_REGISTRY') or FULLCFG.get('registry') or
                             os.path.join(os.path.dirname(SKILL), 'shortvideo-toolkit', 'library', 'libraries.json'))
    if not reg:
        return
    d = json.load(open(reg, encoding='utf-8')) if os.path.isfile(reg) else \
        {'_说明': '公共素材库登记表，格式见同目录 README.md。', 'libraries': []}
    hit = False
    for lb in d.setdefault('libraries', []):
        if os.path.realpath(lb.get('index', '')) == os.path.realpath(INDEX):
            lb['note'] = re.sub(r'音效 \d+ 条', f"音效 {idx['count']} 条", lb.get('note', ''))
            hit = True
    if not hit:
        d['libraries'].append({'name': CFG.get('name') or '音效库', 'kind': 'audio', 'root': ROOT, 'index': INDEX,
                               'notes': os.path.join(IDXDIR, 'README.md'),
                               'note': f"音效 {idx['count']} 条（原地登记、只读）；只有客观特征，没有推荐/精选。检索用 lib.py sfx，取用用 sfxbank.py"})
    os.makedirs(os.path.dirname(reg), exist_ok=True)
    json.dump(d, open(reg, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print(f"  已{'更新' if hit else '登记到'}登记表：{reg}")


def main(args=None):
    args = sys.argv[1:] if args is None else args
    force = '--force' in args
    workers = int(args[args.index('--workers') + 1]) if '--workers' in args else 8
    if not CFG or not os.path.isdir(ROOT):
        print(f'音效库不可用：{ROOT or "config.json 里没有 sfx 配置"}（外置盘没插？）', file=sys.stderr)
        sys.exit(1)
    os.makedirs(WAVE, exist_ok=True)
    old = {}
    if os.path.exists(INDEX) and not force:
        old = {c['id']: c for c in json.load(open(INDEX, encoding='utf-8')).get('clips', [])}
    items, skipped = collect()
    jobs, keep = [], []
    for cands, cid, cat, src in items:
        o = old.get(cid)
        if o and o.get('path') in cands and sorted([o['path']] + o.get('alt', [])) == sorted(cands) \
                and os.path.exists(os.path.join(IDXDIR, o.get('wave', ''))):
            st = os.stat(os.path.join(ROOT, o['path']))
            if o.get('size') == st.st_size and o.get('mtime') == int(st.st_mtime) and 'hits' in o:
                keep.append(o); continue
        jobs.append((cands, cid, cat, {'source': src['source'], 'license': src['license']}))
    print(f'共 {len(items)} 组：沿用 {len(keep)}，需分析 {len(jobs)}；非音频文件 {len(skipped)}')
    out = []
    with Pool(workers) as pool:
        for k, r in enumerate(pool.imap_unordered(work, jobs, chunksize=4), 1):
            if 'error' in r:
                skipped += [(c, r['error']) for c in r['cands']]
            else:
                out.append(r)
            if k % 200 == 0:
                print(f'  {k}/{len(jobs)}', flush=True)
    clips, seen = [], {}
    for c in sorted(keep + out, key=lambda c: c['id']):
        if c['sha1'] in seen:
            skipped.append((c['path'], f"与 {seen[c['sha1']]} 内容完全相同"))
            continue
        seen[c['sha1']] = c['path']
        clips.append(c)
    valid = {c['id'] for c in clips}
    for f in os.listdir(WAVE):
        if f.endswith('.png') and not f.startswith('.') and f[:-4] not in valid:
            os.remove(os.path.join(WAVE, f))
    idx = {'_说明': '音效索引（原地登记）。字段说明见同目录 README.md。path 相对音效根目录。',
           'root': ROOT, 'updated': datetime.datetime.now().strftime('%Y-%m-%d %H:%M'),
           'sources': CFG.get('sources', []), 'count': len(clips), 'clips': clips,
           'skipped': [{'path': p, 'reason': r} for p, r in sorted(skipped)]}
    tmp = INDEX + '.tmp'
    json.dump(idx, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, INDEX)
    write_readme(idx)
    lab = {}
    for c in clips:
        for k, v in c['labels'].items():
            lab.setdefault(k, {}).setdefault(v, 0)
            lab[k][v] += 1
    print(f"-> {INDEX}  {len(clips)} 条")
    for k, v in lab.items():
        print(f"  {k}：" + '  '.join(f'{a}{b}' for a, b in sorted(v.items(), key=lambda x: -x[1])))
    reasons = {}
    for p, r in skipped:
        key = '内容重复' if r.startswith('与 ') else r
        reasons[key] = reasons.get(key, 0) + 1
    print('  跳过：' + '  '.join(f'{k} {v}' for k, v in reasons.items()))
    iss = {}
    for c in clips:
        for i in c['issues']:
            k = i.split(' ')[0] if not i.startswith('同名') else '同名另一份不可用'
            iss[k] = iss.get(k, 0) + 1
    print('  issues：' + '  '.join(f'{k} {v}' for k, v in iss.items()))
    update_registry(idx)


if __name__ == '__main__':
    main()
