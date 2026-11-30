"""素材清点：列出文件夹里所有视频/音频/图片的关键参数，并标出需要注意的问题（HDR、旋转、可变帧率等）。
用法：python3 probe.py <文件夹或文件...> [--json out.json]
"""
import json, os, subprocess, sys
import compat  # noqa: F401  跨平台：Windows 上输出用 UTF-8

VID = ('.mp4', '.mov', '.m4v', '.mkv', '.avi', '.mts', '.webm')
AUD = ('.wav', '.mp3', '.m4a', '.aac', '.flac')
IMG = ('.jpg', '.jpeg', '.png', '.heic', '.webp', '.tif', '.tiff')


def ffprobe(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-print_format', 'json', '-show_format', '-show_streams', path],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    return json.loads(r.stdout or '{}')


def rate(s):
    try:
        a, b = s.split('/')
        return round(float(a) / float(b), 3) if float(b) else 0
    except Exception:
        return 0


def describe(path):
    d = ffprobe(path)
    fmt = d.get('format', {})
    v = next((s for s in d.get('streams', []) if s.get('codec_type') == 'video'), None)
    a = next((s for s in d.get('streams', []) if s.get('codec_type') == 'audio'), None)
    info = {'file': path, 'size_mb': round(int(fmt.get('size', 0)) / 1e6, 1),
            'duration': round(float(fmt.get('duration', 0) or 0), 3), 'notes': []}
    if v:
        rot = 0
        for sd in v.get('side_data_list', []) or []:
            if 'rotation' in sd:
                rot = int(sd['rotation'])
        rot = rot or int((v.get('tags') or {}).get('rotate', 0))
        w, h = v.get('width'), v.get('height')
        if rot in (90, -90, 270, -270):
            w, h = h, w
        info.update({'codec': v.get('codec_name'), 'w': w, 'h': h, 'rotation': rot,
                     'fps': rate(v.get('avg_frame_rate', '0/1')), 'r_fps': rate(v.get('r_frame_rate', '0/1')),
                     'pix_fmt': v.get('pix_fmt'), 'transfer': v.get('color_transfer'),
                     'primaries': v.get('color_primaries'), 'matrix': v.get('color_space'),
                     'range': v.get('color_range'), 'frames': v.get('nb_frames')})
        if info['transfer'] == 'arib-std-b67':
            info['notes'].append('HDR-HLG：需转 SDR（hdr2sdr.py），否则发灰')
        elif info['transfer'] == 'smpte2084':
            info['notes'].append('HDR-PQ：需色调映射（hdr2sdr.py 仅验证过 HLG，PQ 需另行处理并目检）')
        if info['fps'] and info['r_fps'] and abs(info['fps'] - info['r_fps']) > 0.05:
            info['notes'].append('可变帧率：先统一 fps 再剪')
        if rot:
            info['notes'].append(f'带旋转元数据 {rot}°（ffmpeg 默认自动旋转）')
        if v.get('codec_name') in ('mjpeg', 'png') and info['duration'] < 0.1:
            info['kind'] = 'image'
        else:
            info['kind'] = 'video'
    if a:
        info.update({'a_codec': a.get('codec_name'), 'a_rate': a.get('sample_rate'), 'a_ch': a.get('channels')})
        if not v:
            info['kind'] = 'audio'
    if path.lower().endswith(IMG):
        info['kind'] = 'image'
    return info


def collect(args):
    out = []
    for p in args:
        if os.path.isdir(p):
            for root, _, fs in os.walk(p):
                for f in sorted(fs):
                    if f.startswith('._') or f.startswith('.'):
                        continue
                    if f.lower().endswith(VID + AUD + IMG):
                        out.append(os.path.join(root, f))
        elif os.path.isfile(p):
            out.append(p)
    return out


def main():
    args = sys.argv[1:]
    js = None
    if '--json' in args:
        k = args.index('--json'); js = args[k + 1]; del args[k:k + 2]
    items = [describe(p) for p in collect(args)]
    for it in items:
        name = os.path.basename(it['file'])
        if it.get('kind') == 'video':
            print(f"[视频] {name}  {it['w']}x{it['h']}  {it['fps']}fps  {it['duration']}s  {it['codec']} {it['pix_fmt']}"
                  f"  {it['transfer'] or '-'}/{it['primaries'] or '-'}  音频:{it.get('a_codec') or '无'}")
        elif it.get('kind') == 'image':
            print(f"[图片] {name}  {it.get('w')}x{it.get('h')}")
        else:
            print(f"[音频] {name}  {it['duration']}s  {it.get('a_codec')} {it.get('a_rate')}Hz {it.get('a_ch')}ch")
        for n in it['notes']:
            print('       !', n)
    if js:
        json.dump(items, open(js, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('->', js)


if __name__ == '__main__':
    main()
