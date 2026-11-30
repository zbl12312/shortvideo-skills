"""配乐拍点分析 + 成片卡点核对（只用 numpy + ffmpeg，不依赖 librosa）。
用法：
  分析：python3 beats.py <音乐> [--from 0.10] [--at 0] [--fps 30] [--n 32]
        打印 BPM、音乐里第 1 拍的位置、每小节能量（标出 drop 候选），以及帧对齐的成片拍点表。
        --from = 从音乐的第几秒开始放；--at = 音乐在成片的第几秒进。
        拍点表第 k 拍 = round((at + 第1拍 - from + k·拍长)·fps)/fps，可直接抄进 scene / 剪辑脚本。
  核对：python3 beats.py --check <成片.mp4> --bpm 128 --b0 0.08 [--fps 30] [--until 12.3] [--thr 40]
        逐帧差分找硬切点，列出每个切点离最近拍点差几帧。b0 = 第 0 拍在这个文件里的时间
        （核对 deliver 之后带封面的文件时，记得把封面时长加进 b0；封面→正片那一切不在拍上是正常的）。
  拍点定位精度约 ±1 帧（20ms 级），够卡点用；要更准就对着波形手调 b0。
"""
import subprocess, sys
import compat  # noqa: F401  跨平台：Windows 上输出用 UTF-8
import numpy as np

SR, HOP, NFFT = 22050, 128, 1024


def load(path):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-ac', '1', '-ar', str(SR), '-f', 'f32le', '-'],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)


def onset(x):
    x = np.pad(x, NFFT // 2)                                # 帧居中：第 i 帧的时间就是 i·HOP/SR
    n = 1 + (len(x) - NFFT) // HOP
    idx = np.arange(NFFT)[None] + HOP * np.arange(n)[:, None]
    S = np.log1p(100 * np.abs(np.fft.rfft(x[idx] * np.hanning(NFFT), axis=1)))
    o = np.maximum(0, np.diff(S, axis=0)).sum(1)
    o = np.concatenate([[0], o])
    return o / (o.max() or 1)


def tempo(o):
    dt = HOP / SR
    o0 = o - o.mean()
    ac = np.correlate(o0, o0, 'full')[len(o0) - 1:]
    lags = np.arange(len(ac)) * dt
    ok = (lags > 60 / 170) & (lags < 60 / 80)
    period = lags[ok][np.argmax(ac[ok])]
    # 细化：在 ±2 BPM 里逐 0.01 BPM 搜，用梳状打分同时求相位
    t = np.arange(len(o)) * dt
    best = (-1, period, 0)
    cands = np.arange(60 / period - 2, 60 / period + 2, 0.01)
    for bpm in cands:
        p = 60 / bpm
        for ph in np.arange(0, p, dt / 2):
            k = np.arange(ph, t[-1], p)
            s = np.interp(k, t, o).mean()
            if s > best[0]:
                best = (s, p, ph)
    bpm = 60 / best[1]
    if abs(bpm - round(bpm)) < 0.15:                        # 制作人基本用整数 BPM，吸附后重求相位，长段落不漂
        p = 60 / round(bpm)
        best = max((np.interp(np.arange(ph, t[-1], p), t, o).mean(), p, ph) for ph in np.arange(0, p, dt / 2))
    return best[1], best[2]


def analyze(path, frm, at, fps, n):
    x = load(path)
    o = onset(x)
    p, ph = tempo(o)
    dt = HOP / SR
    start = np.argmax(o > 0.1) * dt                         # 音乐真正开始发声
    first = ph + np.ceil((start - ph - p / 4) / p) * p        # 发声后的第一个拍点
    print(f'BPM {60 / p:.2f}（一拍 {p:.5f}s）  第 1 拍在音乐的 {first:.3f}s')
    # 每小节能量
    rms = lambda a, b: 20 * np.log10(np.sqrt(np.mean(x[int(a * SR):int(b * SR)] ** 2)) + 1e-9)
    bars, t = [], first
    while t + 4 * p <= len(x) / SR:
        bars.append((t, rms(t, t + 4 * p))); t += 4 * p
    jumps = [bars[i][1] - bars[i - 1][1] for i in range(1, len(bars))]
    drop = 1 + int(np.argmax(jumps)) if jumps else None
    print('小节能量（dB）：')
    for i, (t, e) in enumerate(bars[:24]):
        mark = '  <- drop 候选（比上一小节 +%.1f dB）' % jumps[i - 1] if i == drop else ''
        print(f'  第 {i + 1:2d} 小节  {t:7.3f}s  {e:6.1f}{mark}')
    b0 = at + first - frm
    while b0 - p >= at - 1e-9:                               # 音乐进来时已经过了的拍不算
        b0 -= p
    print(f'\n成片拍点（音乐从其 {frm}s 开始放，成片 {at}s 进；b0 = {b0:.4f}）：')
    for k in range(n):
        tv = round((b0 + k * p) * fps) / fps
        print(f'  第 {k:2d} 拍  音乐 {frm + tv - at:7.3f}s  成片 {tv:7.4f}s  第 {round(tv * fps)} 帧')


def check(video, bpm, b0, fps, until, thr):
    w, h = 270, 480
    cmd = ['ffmpeg', '-v', 'error', '-i', video]
    if until:
        cmd += ['-t', str(until)]
    raw = subprocess.run(cmd + ['-vf', f'scale={w}:{h},format=gray', '-f', 'rawvideo', '-'],
                         capture_output=True, check=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.int16)
    d = np.abs(np.diff(f, axis=0)).mean((1, 2))
    p = 60 / bpm
    print(f'{len(f)} 帧，切点阈值 {thr}（帧差均值）')
    bad = 0
    cut = d > thr
    for i in np.where(cut & ~np.concatenate([[False], cut[:-1]]))[0] + 1:   # 连续多帧大变化（闪白、动画）只算第一帧
        t = i / fps
        k = round((t - b0) / p)
        off = i - round((b0 + k * p) * fps)
        bad += abs(off) > 1
        print(f'  第 {i:4d} 帧 {t:7.3f}s  帧差 {d[i - 1]:5.1f}  最近第 {k} 拍  偏 {off:+d} 帧{"  <- 不在拍上" if abs(off) > 1 else ""}')
    print('全部在拍上（±1 帧）' if not bad else f'{bad} 个切点不在拍上')


def main():
    a = sys.argv[1:]
    opt = {'--from': '0', '--at': '0', '--fps': '30', '--n': '32', '--bpm': None, '--b0': None, '--until': None,
           '--thr': '40', '--check': None}
    for k in list(opt):
        if k in a:
            i = a.index(k); opt[k] = a[i + 1]; del a[i:i + 2]
    if opt['--check']:
        check(opt['--check'], float(opt['--bpm']), float(opt['--b0']), float(opt['--fps']),
              opt['--until'] and float(opt['--until']), float(opt['--thr']))
    else:
        analyze(a[0], float(opt['--from']), float(opt['--at']), float(opt['--fps']), int(opt['--n']))


if __name__ == '__main__':
    main()
