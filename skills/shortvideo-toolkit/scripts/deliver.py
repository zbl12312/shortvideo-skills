"""成片交付：平台规格编码 + 可选封面帧前置 + 自检。
用法：python3 deliver.py <成片.mp4> <交付.mp4> [--cover 封面.jpg] [--cover-dur 0.2] [--fps 30]
  --cover      把封面图作为视频开头 cover-dur 秒（默认 0.2s，抖音等平台可直接取首帧做封面），音频整体后移同样时长
规格：H.264 High@4.2、crf 18、峰值 16Mbps、yuv420p、bt709 标记、AAC 320k 48k、faststart。
自检：时长/帧数、分辨率、色彩标记、响度/真峰值、（有封面时）音频起点。
  并对照交付规格（H.264 High、帧率、bt709、-14±1 LUFS、真峰值 ≤ -1.5 dBTP）判定；不达标时逐项写明并以退出码 2 结束。
  python3 deliver.py --check <成片.mp4> [封面秒数]
"""
import json, os, re, subprocess, sys
import compat  # noqa: F401  跨平台：Windows 上输出用 UTF-8

TAG = 'setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv'   # 新版 ffmpeg 以帧属性为准，只加编码参数不够
VENC = ['-c:v', 'libx264', '-preset', 'slow', '-crf', '18', '-maxrate', '16M', '-bufsize', '32M',
        '-profile:v', 'high', '-level', '4.2', '-pix_fmt', 'yuv420p',
        '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-color_range', 'tv']
AENC = ['-c:a', 'aac', '-b:a', '320k', '-ar', '48000']


def probe(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-count_packets', '-show_entries',
                        'stream=codec_type,width,height,r_frame_rate,nb_read_packets,profile,color_primaries,'
                        'color_transfer,color_space:format=duration', '-of', 'json', path],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    return json.loads(r.stdout)


SPEC = {'profile': 'High', 'fps': '30/1', 'color': 'bt709', 'lufs': -14.0, 'lufs_tol': 1.0, 'tp': -1.5}


def check(path, cover_dur=0.0, fps=None):
    d = probe(path)
    v = next(s for s in d['streams'] if s['codec_type'] == 'video')
    has_a = any(s['codec_type'] == 'audio' for s in d['streams'])
    bad = []
    want_fps = f'{fps}/1' if fps else SPEC['fps']
    if v.get('profile') != SPEC['profile']:
        bad.append(f"编码档次 {v.get('profile')}，应为 {SPEC['profile']}")
    if v.get('r_frame_rate') != want_fps:
        bad.append(f"帧率 {v.get('r_frame_rate')}，应为 {want_fps}")
    if any(v.get(k) != SPEC['color'] for k in ('color_primaries', 'color_transfer', 'color_space')):
        bad.append('色彩标记不是 bt709')
    print(f"时长 {float(d['format']['duration']):.3f}s  帧数 {v['nb_read_packets']}  {v['width']}x{v['height']}  "
          f"{v['r_frame_rate']}  {v.get('profile')}  色彩 {v.get('color_primaries')}/{v.get('color_transfer')}/"
          f"{v.get('color_space')}")
    if not has_a:
        print('无音轨')
        _verdict(bad)
        return
    r = subprocess.run(['ffmpeg', '-hide_banner', '-i', path, '-map', '0:a', '-af', 'ebur128=peak=true', '-f', 'null',
                        '-'], capture_output=True, text=True, encoding='utf-8', errors='replace').stderr
    li = re.findall(r'I:\s+(-?[\d.]+) LUFS', r)[-1]
    pk = re.findall(r'Peak:\s+(-?[\d.]+)', r)[-1]
    print(f'响度 {li} LUFS  真峰值 {pk} dBTP')
    if abs(float(li) - SPEC['lufs']) > SPEC['lufs_tol']:
        bad.append(f"响度 {li} LUFS，应为 {SPEC['lufs']:g}±{SPEC['lufs_tol']:g}")
    if float(pk) > SPEC['tp']:
        bad.append(f"真峰值 {pk} dBTP，应 ≤ {SPEC['tp']}")
    if cover_dur:
        r = subprocess.run(['ffmpeg', '-hide_banner', '-t', str(cover_dur + 1), '-i', path, '-map', '0:a',
                            '-af', 'silencedetect=n=-60dB:d=0.05', '-f', 'null', '-'], capture_output=True, text=True, encoding='utf-8', errors='replace').stderr
        ends = re.findall(r'silence_end: ([\d.]+)', r)
        print(f'封面 {cover_dur}s；音频开头静音结束于 {ends[0] if ends else "（开头无静音）"}s')
    _verdict(bad)


def _verdict(bad):
    if bad:
        print('规格不达标：' + '；'.join(bad), file=sys.stderr)
        sys.exit(2)
    print('规格：达标')


def main():
    args = sys.argv[1:]
    opt = {'--cover': None, '--cover-dur': '0.2', '--fps': '30'}
    for k in list(opt):
        if k in args:
            j = args.index(k); opt[k] = args[j + 1]; del args[j:j + 2]
    src, out = args
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    d = probe(src)
    v = next(s for s in d['streams'] if s['codec_type'] == 'video')
    has_a = any(s['codec_type'] == 'audio' for s in d['streams'])
    W, H, fps = v['width'], v['height'], opt['--fps']
    if opt['--cover']:
        cd = float(opt['--cover-dur'])
        fc = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase:out_color_matrix=bt709:out_range=tv,"
              f"crop={W}:{H},format=yuv420p,setsar=1,fps={fps}[c];[1:v]setsar=1,fps={fps}[v];"
              f"[c][v]concat=n=2:v=1:a=0,{TAG}[vo]")
        cmd = ['ffmpeg', '-v', 'error', '-y', '-loop', '1', '-framerate', fps, '-t', str(cd), '-i', opt['--cover'],
               '-i', src]
        maps = ['-map', '[vo]']
        if has_a:
            fc += f";[1:a]adelay={int(cd * 1000)}:all=1[ao]"
            maps += ['-map', '[ao]']
        cmd += ['-filter_complex', fc] + maps + VENC + (AENC if has_a else []) + ['-movflags', '+faststart', out]
    else:
        cd = 0.0
        cmd = ['ffmpeg', '-v', 'error', '-y', '-i', src, '-map', '0:v', '-map', '0:a?', '-vf', f'fps={fps},{TAG}'] + VENC + \
              (AENC if has_a else []) + ['-movflags', '+faststart', out]
    subprocess.run(cmd, check=True)
    print('->', out)
    check(out, cd, fps)


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == '--check':
        check(sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 0.0)
    else:
        main()
