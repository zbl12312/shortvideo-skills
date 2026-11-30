"""混音：人声 + 任意数量的音乐/音效轨，可让某些轨在人声出现时自动压低（ducking），最后软限幅。
用法：
  python3 mixdown.py out.wav --vo vo.wav:0.72 [--bed music.wav:0.30:duck] [--bed sfx.wav:0.45] [--duck 0.6] [--tail 0]
  每条轨写成 路径:增益[:duck]，带 duck 的轨会随人声包络压低，--duck 为最大压低比例（0.6 = 压到 40%）。
  --tail 秒：成片比人声长时（片尾），在人声结束后补的时长；默认取所有轨中最长者。
输出 48k 立体声 float wav。响度归一交给 mux.py。
会打印每条背景轨在"有人说话时"比人声低多少 dB（中位数），不用每次靠耳朵试：
  实测参考（这个口径）：整片铺底乐 5 dB 用户嫌吵，13 dB 用户认可，所以整片铺底至少 12 dB；
  只在开头、人声断续的卡点配乐 ~10 dB 用户认可。商用成品曲比自写的配乐密，增益大约要减半。
"""
import os, subprocess, sys, tempfile
import compat  # noqa: F401  跨平台：Windows 上输出用 UTF-8
import numpy as np

SR = 48000


def load(path, ch=2):
    tmp = tempfile.mktemp(suffix='.f32')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', path, '-ac', str(ch), '-ar', str(SR), '-f', 'f32le', tmp],
                   check=True)
    x = np.fromfile(tmp, np.float32).reshape(-1, ch)
    os.remove(tmp)
    return x


def envelope(x, attack=0.03, release=0.35):
    """人声包络（0..1），快起慢落。"""
    m = np.abs(x).max(1)
    hop = SR // 100
    n = len(m) // hop + 1
    e = np.array([m[i * hop:(i + 1) * hop].max(initial=0) for i in range(n)])
    e = np.clip(e / (np.percentile(e[e > 0], 90) if (e > 0).any() else 1), 0, 1)
    ga, gr = np.exp(-1 / (attack * 100)), np.exp(-1 / (release * 100))
    y, v = np.zeros_like(e), 0.0
    for i, s in enumerate(e):
        v = ga * v + (1 - ga) * s if s > v else gr * v + (1 - gr) * s
        y[i] = v
    return np.interp(np.arange(len(m)) / hop, np.arange(n), y)


def main():
    args = sys.argv[1:]
    out = args.pop(0)
    vo, beds, duck, tail = None, [], 0.6, None
    while args:
        k = args.pop(0)
        if k == '--vo':
            p, g = args.pop(0).rsplit(':', 1); vo = (p, float(g))
        elif k == '--bed':
            parts = args.pop(0).split(':')
            if parts[-1] == 'duck':
                beds.append((':'.join(parts[:-2]), float(parts[-2]), True))
            else:
                beds.append((':'.join(parts[:-1]), float(parts[-1]), False))
        elif k == '--duck':
            duck = float(args.pop(0))
        elif k == '--tail':
            tail = float(args.pop(0))
    tracks = []
    v = load(vo[0]) * vo[1] if vo else None
    n = max([len(v)] if v is not None else [0])
    loaded = [(load(p) * g, d) for p, g, d in beds]
    n = max([n] + [len(x) for x, _ in loaded])
    if tail is not None and v is not None:
        n = len(v) + int(tail * SR)
    mix = np.zeros((n, 2), np.float32)
    env = None
    if v is not None:
        mix[:min(n, len(v))] += v[:n]
        env = envelope(v)
    hop = SR // 100
    rms = lambda x: 20 * np.log10(np.sqrt((x[:len(x) // hop * hop].reshape(-1, hop * 2) ** 2).mean(1)) + 1e-9)
    for (p, _, _), (x, d) in zip(beds, loaded):
        x = x[:n]
        if d and env is not None:
            g = np.ones(len(x), np.float32)
            m = min(len(x), len(env))
            g[:m] = 1 - duck * env[:m]
            x = x * g[:, None]
        mix[:len(x)] += x
        if v is not None:
            m = min(len(x), len(v))
            rv, rb = rms(v[:m]), rms(x[:m])
            sel = (rv > rv.max() - 20) & (rb > -70)              # 有人说话、且这条轨有声音的 10ms 片段
            if sel.sum() > 50:
                print(f'   {os.path.basename(p)}：说话时比人声低 {np.median(rv[sel] - rb[sel]):.1f} dB（{sel.sum() / 100:.1f}s 重叠）')
    pk = np.abs(mix).max()
    mix = np.tanh(mix * 1.0) if pk > 0.95 else mix   # 只在接近削波时软限幅
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'f32le', '-ar', str(SR), '-ac', '2', '-i', '-',
                    '-c:a', 'pcm_f32le', out], input=mix.astype(np.float32).tobytes(), check=True)
    print(f'-> {out}  {n / SR:.3f}s  峰值(限幅前) {20 * np.log10(max(pk, 1e-9)):.1f} dBFS')


if __name__ == '__main__':
    main()
