"""音画合成 + 两遍 loudnorm 响度归一（默认 -14 LUFS / 真峰值 -1.5 dBTP，抖音/视频号通用）。
用法：python3 mux.py <无声视频.mp4> <混音.wav> <输出.mp4> [--lufs -14] [--tp -1.5]
视频流直接拷贝不重编码；音频 AAC 320k 48k。结束后用 ebur128 复测并打印。
峰值余量不够时（人声动态大、峰值比响度高很多），loudnorm 的 linear 模式会悄悄退回 dynamic 模式，
结果响度/真峰值不达标。所以这里先算好：需要的话先补增益，再用 192k 过采样限幅，然后才做 loudnorm，一次到位。
打印里会写明实际用的是哪种模式。
复测没达标（响度偏离目标超过 1 LU，或真峰值高于 --tp 超过 0.5 dB）时，输出文件保留，但以退出码 2 结束并写明差多少，
不要拿去交付；先查混音（峰值因数、某条轨过响）再重跑。
"""
import json, re, subprocess, sys
import compat  # noqa: F401  跨平台：Windows 上输出用 UTF-8


def measure(path):
    r = subprocess.run(['ffmpeg', '-hide_banner', '-i', path, '-map', '0:a', '-af', 'ebur128=peak=true', '-f', 'null',
                        '-'], capture_output=True, text=True, encoding='utf-8', errors='replace').stderr
    i = re.findall(r'I:\s+(-?[\d.]+) LUFS', r)
    p = re.findall(r'Peak:\s+(-?[\d.]+)', r)
    return (float(i[-1]) if i else None), (float(p[-1]) if p else None)


def loudness(wav, pre, I, TP):
    r = subprocess.run(['ffmpeg', '-hide_banner', '-i', wav, '-af', f'{pre}loudnorm=I={I}:TP={TP}:LRA=11:print_format=json',
                        '-f', 'null', '-'], capture_output=True, text=True, encoding='utf-8', errors='replace').stderr
    return json.loads(r[r.rindex('{'):r.rindex('}') + 1])


def main():
    args = sys.argv[1:]
    opt = {'--lufs': '-14', '--tp': '-1.5'}
    for k in list(opt):
        if k in args:
            j = args.index(k); opt[k] = args[j + 1]; del args[j:j + 2]
    video, wav, out = args
    I, TP = opt['--lufs'], opt['--tp']
    d = loudness(wav, '', I, TP)
    gain = float(I) - float(d['input_i'])
    pre = ''
    tp0 = float(d['input_tp'])
    if tp0 + gain > float(TP) - 0.3:      # 直接线性提升会超真峰值 -> 先补增益再限幅
        lim = 10 ** ((float(TP) - 1.5) / 20)
        pre = (f'volume={gain:.2f}dB,aresample=192000,alimiter=limit={lim:.4f}:attack=3:release=100:level=disabled,'
               f'aresample=48000,')
        d = loudness(wav, pre, I, TP)
        print(f'峰值余量不够（原响度 {float(I) - gain:.1f} LUFS、真峰值 {tp0:.1f} dBTP，要补 {gain:+.1f} dB），已自动预限幅')
    af = (f"{pre}loudnorm=I={I}:TP={TP}:LRA=11:measured_I={d['input_i']}:measured_TP={d['input_tp']}:"
          f"measured_LRA={d['input_lra']}:measured_thresh={d['input_thresh']}:offset={d['target_offset']}:linear=true:"
          f"print_format=json,aresample=48000")
    r = subprocess.run(['ffmpeg', '-hide_banner', '-y', '-i', video, '-i', wav, '-map', '0:v', '-map', '1:a', '-c:v', 'copy',
                        '-af', af, '-c:a', 'aac', '-b:a', '320k', '-shortest', '-movflags', '+faststart', out],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode:
        sys.exit(r.stderr[-2000:])
    mode = re.findall(r'"normalization_type"\s*:\s*"(\w+)"', r.stderr)
    li, pk = measure(out)
    print(f'-> {out}  响度 {li} LUFS  真峰值 {pk} dBTP（目标 {I} / ≤{TP}）  loudnorm 模式 {mode[-1] if mode else "?"}')
    bad = []
    if li is None or abs(li - float(I)) > 1.0:
        bad.append(f'响度 {li} LUFS，目标 {I}')
    if pk is None or pk > float(TP) + 0.5:
        bad.append(f'真峰值 {pk} dBTP，目标 ≤{TP}')
    if bad:
        print('未达标：' + '；'.join(bad) + '。这个文件不要交付，先查混音再重跑。', file=sys.stderr)
        sys.exit(2)


if __name__ == '__main__':
    main()
