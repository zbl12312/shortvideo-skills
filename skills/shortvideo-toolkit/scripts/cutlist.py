"""口播精剪：按"保留段"表剪出无缝的口播音频与（可选）帧精确的口播画面，并给出源时间 -> 成片时间映射。

用法：python3 cutlist.py <cuts.json> <输出目录> [--video 口播视频(建议先转成恒定帧率)]
cuts.json 格式：
{
  "source": "口播.mp4",                 # 取音频的源（视频或音频均可）
  "fps": 30, "gap_frames": 3, "fade_ms": 12,   # 可省略，默认值如左
  "segments": [
    {"src": [0.00, 3.10], "cues": [[0.00, "第一句字幕"], [1.05, "第二句"]]},
    {"src": [3.20, 6.96], "gap_after": 1.5}     # gap_after 可选：这段之后的停顿（秒），覆盖 gap_frames
  ]
}
处理：每个切点在附近找 10ms 能量最低处（避免切在字中间）-> 对齐到帧 -> 两端 12ms 淡入淡出 -> 段间留 gap_frames 帧静音。
画面：每段取 [入点, 出点 + gap) 的源帧，音画天然同步。
输出：vo_edit.wav（48k 单声道）、edit.json（segs 映射 + subs 字幕时间 + duration）、aroll.mp4（给了 --video 时）。

作为模块使用：
  from cutlist import TimeMap
  tm = TimeMap('out/edit.json'); tm.src2out(12.3)  # 源时间 -> 成片时间（被剪掉返回 None）
"""
import json, os, subprocess, sys, tempfile
import compat  # noqa: F401  跨平台：Windows 上输出用 UTF-8
import numpy as np

SR = 48000


def load_audio(path):
    tmp = tempfile.mktemp(suffix='.f32')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', path, '-vn', '-ac', '1', '-ar', str(SR), '-f', 'f32le', tmp],
                   check=True)
    x = np.fromfile(tmp, np.float32)
    os.remove(tmp)
    return x


def write_wav(path, x):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'f32le', '-ar', str(SR), '-ac', '1', '-i', '-',
                    '-c:a', 'pcm_f32le', path], input=x.astype(np.float32).tobytes(), check=True)


def refine(x, t, lo, hi):
    """在 [t+lo, t+hi] 内找 10ms 窗口能量最低点。"""
    w = int(0.01 * SR)
    a, b = max(0, int((t + lo) * SR)), min(len(x) - w, int((t + hi) * SR))
    if b <= a:
        return t
    best, bt = 1e18, t
    for i in range(a, b, w // 2):
        e = float(np.mean(x[i:i + w] ** 2))
        if e < best:
            best, bt = e, (i + w / 2) / SR
    return bt


class TimeMap:
    def __init__(self, edit):
        self.d = json.load(open(edit, encoding='utf-8')) if isinstance(edit, str) else edit
        self.segs = self.d['segs']

    def src2out(self, t):
        for s in self.segs:
            (a, b), (o, _) = s['src'], s['out']
            if a - 1e-6 <= t <= b + 1e-6:
                return o + (t - a)
        return None

    def out2src(self, t):
        for s in self.segs:
            (a, b), (o, oe) = s['src'], s['out']
            if o - 1e-6 <= t <= oe + 1e-6:
                return a + (t - o)
        return None


def main():
    args = sys.argv[1:]
    video = None
    if '--video' in args:
        i = args.index('--video'); video = args[i + 1]; del args[i:i + 2]
    spec_path, out = args[0], args[1]
    os.makedirs(out, exist_ok=True)
    spec = json.load(open(spec_path, encoding='utf-8'))
    base = os.path.dirname(os.path.abspath(spec_path))
    src = spec['source'] if os.path.isabs(spec['source']) else os.path.join(base, spec['source'])
    fps = spec.get('fps', 30)
    gap = spec.get('gap_frames', 3) / fps
    fade = int(spec.get('fade_ms', 12) / 1000 * SR)
    x = load_audio(src)
    chunks, segs, t = [], [], 0.0
    n = len(spec['segments'])
    for k, sg in enumerate(spec['segments']):
        s, e = sg['src']
        rs = refine(x, s, -0.10, 0.04) if s > 0 else 0.0
        re = refine(x, e, -0.04, 0.12)
        rs, re = round(rs * fps) / fps, round(re * fps) / fps
        c = x[round(rs * SR):round(re * SR)].copy()
        r = np.linspace(0, 1, min(fade, len(c) // 2), dtype=np.float32)
        if len(r):
            c[:len(r)] *= r
            c[-len(r):] *= r[::-1]
        g = sg.get('gap_after', gap) if k < n - 1 else 0.0   # 单段可用 gap_after（秒）覆盖段后停顿
        segs.append({'src': [rs, re], 'out': [round(t, 4), round(t + len(c) / SR, 4)], 'gap': g,
                     'cues': sg.get('cues', [])})
        chunks += [c, np.zeros(round(g * SR), np.float32)]
        t += len(c) / SR + g
    y = np.concatenate(chunks)
    write_wav(os.path.join(out, 'vo_edit.wav'), y)
    # 字幕时间：cue 映射到成片，结束于同段下一条 cue 或段尾
    subs = []
    for sg in segs:
        cues = sorted(sg['cues'])
        for j, (c, txt) in enumerate(cues):
            st = sg['out'][0] + max(0.0, c - sg['src'][0])
            en = sg['out'][0] + (cues[j + 1][0] - sg['src'][0]) if j + 1 < len(cues) else sg['out'][1]
            subs.append({'t0': round(st, 3), 't1': round(en, 3), 'text': txt})
    json.dump({'fps': fps, 'segs': segs, 'subs': subs, 'duration': round(t, 4)},
              open(os.path.join(out, 'edit.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'成片口播时长 {t:.3f}s（{round(t * fps)} 帧），源 {len(x) / SR:.2f}s，{n} 段')
    if video:
        parts, lab = [], []
        for k, sg in enumerate(segs):
            a = round(sg['src'][0] * fps)
            b = round((sg['src'][1] + sg['gap']) * fps)
            parts.append(f'[0:v]trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS[v{k}]')
            lab.append(f'[v{k}]')
        fc = ';'.join(parts) + ';' + ''.join(lab) + f'concat=n={len(lab)}:v=1:a=0[v]'
        fcf = os.path.join(out, 'aroll_filter.txt')
        open(fcf, 'w', encoding='utf-8').write(fc)
        dst = os.path.join(out, 'aroll.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', video, '-/filter_complex', fcf, '-map', '[v]',
                        '-r', str(fps), '-c:v', 'libx264', '-crf', '12', '-preset', 'fast', '-g', '10',
                        '-pix_fmt', 'yuv420p', dst], check=True)
        nf = subprocess.run(['ffprobe', '-v', 'error', '-count_packets', '-select_streams', 'v:0', '-show_entries',
                             'stream=nb_read_packets', '-of', 'csv=p=0', dst], capture_output=True, text=True, encoding='utf-8', errors='replace').stdout
        print(f'-> {dst}  帧数 {nf.strip()}（应为 {round(t * fps)}）')


if __name__ == '__main__':
    main()
