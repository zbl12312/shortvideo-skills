"""音效取用：从音效库（或任意音频文件）取声音 -> 加工 -> 按时间点放进音效轨，并记下用了什么。

库里的音效只是原料：取出来是 48k 立体声 numpy 数组，可以变调、变速、倒放、滤波、叠层，也可以和自己合成的声音混用。
所有中间文件都在项目里：<项目>/工作/sfx/src/（解码缓存）、used.json（使用记录）、试听.html。源文件只读。

作为模块（scene/music 脚本里）：
    sys.path.insert(0, r'<shortvideo-toolkit 目录>/scripts')     # 换成本技能的实际位置
    from sfxbank import Bank, track, place, save
    b = Bank(项目目录)
    s = b.get('jy06_嗖Swish', use='片尾海报切换')       # 用途写清楚，会进 used.json 和发前确认
    s = b.get('jy03_机械键盘打字', hit=2, use='...')     # 多段文件只取第 3 段（hits 下标）
    s = b.get('/某处/自备音效.wav', use='...')           # 不在库里的文件也行（只读，按路径记录）
    s2 = s.pitch(-3).lowpass(5000).gain(-4)             # 每步返回新对象；还有 speed reverse highpass fade trim norm layer
    buf = track(总时长)
    place(buf, s2, 12.40, align='peak', pan=-0.2)       # align='peak'：最响点落在 12.40s；'start'：开头落在 12.40s
    place(buf, 自己合成的数组, 15.0)                     # 也能放 numpy 数组（单声道或立体声，48k）
    save(buf, '工作/audio/sfx.wav')
Sound 属性：x (n,2) float32、sr=48000、peak（最响点距开头秒数）、dur、meta（索引条目）。

命令行：
    python3 sfxbank.py track <cues.json> <输出.wav> --project <项目目录> [--dur 秒]
        cues.json：{"duration": 秒, "cues": [{"t": 秒, "sfx": "id 或文件路径", "use": "用途", "hit": 段号,
                    "align": "peak|start", "gain_db": 0, "pitch": 半音, "speed": 1.0, "reverse": false,
                    "lowpass": Hz, "highpass": Hz, "pan": -1..1}]}
    python3 sfxbank.py used <项目目录>            列出本项目用过的音效（来源、授权、用途），给发前确认用
    python3 sfxbank.py audition <项目目录>        生成 工作/sfx/试听.html（逐条可点播放，给用户听）
"""
import datetime, json, os, subprocess, sys
import compat  # noqa: F401  跨平台：Windows 上输出用 UTF-8

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
SR = 48000


def _decode(path):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-ac', '2', '-ar', str(SR), '-f', 'f32le', '-'],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def _write(path, x):
    x = np.asarray(x, np.float32)
    ch = 1 if x.ndim == 1 else x.shape[1]
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'f32le', '-ar', str(SR), '-ac', str(ch), '-i', '-',
                    '-c:a', 'pcm_s24le', path], input=x.tobytes(), check=True)


class Sound:
    def __init__(self, x, peak=0.0, meta=None):
        x = np.asarray(x, np.float32)
        self.x = np.repeat(x[:, None], 2, 1) if x.ndim == 1 else x
        self.sr = SR
        self.peak = float(peak)
        self.meta = meta or {}

    @property
    def dur(self):
        return len(self.x) / SR

    def _new(self, x, peak=None):
        return Sound(x, self.peak if peak is None else peak, self.meta)

    def gain(self, db):
        return self._new(self.x * 10 ** (db / 20))

    def norm(self, peak_db=-1.0):
        m = np.abs(self.x).max()
        return self._new(self.x / m * 10 ** (peak_db / 20) if m > 1e-9 else self.x)

    def speed(self, r):
        """变速且变调（磁带式）：r>1 更快更高。"""
        n = max(1, int(len(self.x) / r))
        src = np.arange(n) * r
        x = np.stack([np.interp(src, np.arange(len(self.x)), self.x[:, c]) for c in range(2)], 1)
        return self._new(x, self.peak / r)

    def pitch(self, semis):
        """变调（同时变长度，磁带式）。要保持长度可以接 .stretch()。"""
        return self.speed(2 ** (semis / 12))

    def stretch(self, r):
        """只变长度不变调（ffmpeg atempo，经管道处理，不落临时文件），r>1 变长。"""
        tempo, chain = 1 / r, []
        while tempo > 2.0:
            chain.append('atempo=2.0'); tempo /= 2.0
        while tempo < 0.5:
            chain.append('atempo=0.5'); tempo /= 0.5
        chain.append(f'atempo={tempo:.5f}')
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-f', 'f32le', '-ar', str(SR), '-ac', '2', '-i', '-',
                              '-af', ','.join(chain), '-f', 'f32le', '-'],
                             input=self.x.astype(np.float32).tobytes(), capture_output=True, check=True).stdout
        return self._new(np.frombuffer(raw, np.float32).reshape(-1, 2).copy(), self.peak * r)

    def reverse(self):
        return self._new(self.x[::-1].copy(), self.dur - self.peak)

    def _filt(self, kind, f, order):
        from scipy.signal import butter, sosfilt
        f = np.atleast_1d(f) / (SR / 2)
        sos = butter(order, f if len(f) > 1 else f[0], kind, output='sos')
        return self._new(sosfilt(sos, self.x, axis=0).astype(np.float32))

    def lowpass(self, hz, order=2):
        return self._filt('lowpass', hz, order)

    def highpass(self, hz, order=2):
        return self._filt('highpass', hz, order)

    def bandpass(self, lo, hi, order=2):
        return self._filt('bandpass', (lo, hi), order)

    def fade(self, fin=0.0, fout=0.0):
        x = self.x.copy()
        a, b = int(fin * SR), int(fout * SR)
        if a:
            x[:a] *= np.linspace(0, 1, a)[:, None]
        if b:
            x[-b:] *= np.linspace(1, 0, b)[:, None]
        return self._new(x)

    def trim(self, t0=0.0, t1=None):
        i0 = int(t0 * SR)
        i1 = len(self.x) if t1 is None else int(t1 * SR)
        return self._new(self.x[i0:i1].copy(), self.peak - t0).fade(0.003, min(0.02, (i1 - i0) / SR / 4))

    def layer(self, other, at=0.0, gain=1.0):
        """把另一层（Sound 或数组）叠进来，at 为相对本声开头的秒数（可为负，会自动往前补）。"""
        o = other if isinstance(other, Sound) else Sound(other)
        i = int(round(at * SR))
        pre = max(0, -i)
        n = max(pre + len(self.x), pre + i + len(o.x))
        x = np.zeros((n, 2), np.float32)
        x[pre:pre + len(self.x)] += self.x
        x[pre + i:pre + i + len(o.x)] += o.x * gain
        return self._new(x, self.peak + pre / SR)


def _libs():
    import lib
    out = {}
    for lb in lib.libraries():
        if lb.get('kind') != 'audio':
            continue
        ok, clips = lib.load(lb)
        for c in clips:
            out[c['id']] = c
    return out


class Bank:
    def __init__(self, project):
        self.project = os.path.abspath(project)
        self.dir = os.path.join(self.project, '工作', 'sfx')
        self.src = os.path.join(self.dir, 'src')
        os.makedirs(self.src, exist_ok=True)
        self.used_path = os.path.join(self.dir, 'used.json')
        self._idx = None

    @property
    def idx(self):
        if self._idx is None:
            self._idx = _libs()
        return self._idx

    def _record(self, entry):
        d = json.load(open(self.used_path, encoding='utf-8')) if os.path.exists(self.used_path) else {'used': []}
        key = (entry['id'], entry.get('hit'), entry['use'])
        if not any((u['id'], u.get('hit'), u['use']) == key for u in d['used']):
            d['used'].append(entry)
            json.dump(d, open(self.used_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    def get(self, ref, use, hit=None, pre=0.004, tail=0.15):
        """ref 是库里的 id 或文件路径。返回切掉开头静音（或只取第 hit 段）的 Sound。"""
        if ref in self.idx:
            c = self.idx[ref]
            path, cid, meta = c['abs'], ref, c
        elif os.path.isfile(ref):
            path, cid, meta = os.path.abspath(ref), 'file:' + os.path.basename(ref), {}
        else:
            raise KeyError(f'找不到音效 {ref}（库没挂载？id 拼错？用 lib.py sfx 查）')
        cache = os.path.join(self.src, cid.replace('file:', 'file_') + '.wav')
        if not os.path.exists(cache) or os.path.getmtime(cache) < os.path.getmtime(path):
            _write(cache, _decode(path))
        x = _decode(cache)
        if meta and meta.get('hits'):
            hs = meta['hits']
            if hit is not None:
                h = hs[hit]
                t0, t1, pk = h['t0'], h['t1'], h['peak_t']
            else:
                t0, t1, pk = hs[0]['t0'], hs[-1]['t1'], meta['peak_t']
        else:
            e = np.abs(x).max(1)
            nz = np.where(e > e.max() * 0.01)[0]
            t0, t1 = (nz[0] / SR, nz[-1] / SR) if len(nz) else (0, len(x) / SR)
            pk = int(np.argmax(e)) / SR
        a = max(0.0, t0 - pre)
        b = min(len(x) / SR, t1 + tail)
        s = Sound(x, pk, meta).trim(a, b)
        self._record({'id': cid, 'hit': hit, 'use': use, 'path': path, 'title': meta.get('title', os.path.basename(path)),
                      'category': meta.get('category', ''), 'source': meta.get('source', '项目自备文件'),
                      'license': meta.get('license', '按文件提供方的授权'),
                      'time': datetime.datetime.now().strftime('%Y-%m-%d %H:%M')})
        return s


def track(dur):
    return np.zeros((int(np.ceil(dur * SR)), 2), np.float32)


def place(buf, s, t, align='peak', gain=1.0, gain_db=0.0, pan=0.0):
    """把 Sound（或 48k 数组）放进 buf：align='peak' 时最响点落在 t 秒，'start' 时开头落在 t 秒。pan -1..1。"""
    if not isinstance(s, Sound):
        s = Sound(s)
    t0 = t - (s.peak if align == 'peak' else 0.0)
    g = gain * 10 ** (gain_db / 20)
    l, r = (1.0, 1.0) if pan == 0 else (min(1.0, 1 - pan), min(1.0, 1 + pan))
    i = int(round(t0 * SR))
    x = s.x
    if i < 0:
        x, i = x[-i:], 0
    n = min(len(x), len(buf) - i)
    if n <= 0:
        return buf
    buf[i:i + n, 0] += x[:n, 0] * g * l
    buf[i:i + n, 1] += x[:n, 1] * g * r
    return buf


def save(buf, path, peak_db=None):
    x = buf
    if peak_db is not None:
        m = np.abs(x).max()
        if m > 1e-9:
            x = x / m * 10 ** (peak_db / 20)
    _write(path, np.clip(x, -1, 1))
    print('->', path, f'{len(x) / SR:.2f}s')


def apply_ops(s, c):
    if c.get('pitch'):
        s = s.pitch(c['pitch'])
    if c.get('speed') and c['speed'] != 1:
        s = s.speed(c['speed'])
    if c.get('stretch'):
        s = s.stretch(c['stretch'])
    if c.get('reverse'):
        s = s.reverse()
    if c.get('highpass'):
        s = s.highpass(c['highpass'])
    if c.get('lowpass'):
        s = s.lowpass(c['lowpass'])
    return s


def cmd_track(args):
    proj = args[args.index('--project') + 1] if '--project' in args else '.'
    spec = json.load(open(args[0], encoding='utf-8'))
    dur = float(args[args.index('--dur') + 1]) if '--dur' in args else spec['duration']
    b = Bank(proj)
    buf = track(dur)
    for c in spec['cues']:
        s = apply_ops(b.get(c['sfx'], use=c.get('use', ''), hit=c.get('hit')), c)
        place(buf, s, c['t'], align=c.get('align', 'peak'), gain_db=c.get('gain_db', 0.0), pan=c.get('pan', 0.0))
    save(buf, args[1])


def cmd_used(args):
    p = os.path.join(os.path.abspath(args[0] if args else '.'), '工作', 'sfx', 'used.json')
    if not os.path.exists(p):
        print('本项目没有用过音效库/外部音效文件'); return
    us = json.load(open(p, encoding='utf-8'))['used']
    by = {}
    for u in us:
        by.setdefault((u['source'], u['license']), []).append(u)
    for (src, lic), items in by.items():
        print(f'【{src}】{lic}')
        for u in items:
            h = f" 第{u['hit'] + 1}段" if u.get('hit') is not None else ''
            print(f"  - {u['title']}{h}（{u['id']}）：{u['use']}")


def cmd_audition(args):
    proj = os.path.abspath(args[0] if args else '.')
    d = os.path.join(proj, '工作', 'sfx')
    p = os.path.join(d, 'used.json')
    if not os.path.exists(p):
        print('没有 used.json'); return
    rows = []
    for u in json.load(open(p, encoding='utf-8'))['used']:
        f = 'src/' + u['id'].replace('file:', 'file_') + '.wav'
        h = f" 第{u['hit'] + 1}段" if u.get('hit') is not None else ''
        rows.append(f"<tr><td>{u['use']}</td><td>{u['title']}{h}<br><small>{u['id']} · {u['source']}</small></td>"
                    f"<td><audio controls preload='none' src='{f}'></audio></td></tr>")
    html = ("<meta charset='utf-8'><title>音效试听</title><style>body{font-family:-apple-system;padding:20px}"
            "td{padding:6px 12px;border-bottom:1px solid #ddd}</style><h3>本片用到的音效（整段原声，片中可能只取一段并加工过）</h3>"
            "<table>" + ''.join(rows) + '</table>')
    out = os.path.join(d, '试听.html')
    open(out, 'w', encoding='utf-8').write(html)
    print('->', out)


if __name__ == '__main__':
    a = sys.argv[1:]
    if not a:
        print(__doc__)
    else:
        {'track': cmd_track, 'used': cmd_used, 'audition': cmd_audition}.get(a[0], lambda x: print(__doc__))(a[1:])
