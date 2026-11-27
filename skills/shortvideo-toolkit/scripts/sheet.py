"""联系表：把视频按固定间隔抽帧拼成一张带时间码的大图，用来"看"素材、挑镜头、核对成片。
用法：python3 sheet.py <视频> <输出.jpg> [--step 1.0] [--cols 8] [--width 200] [--from 0] [--to 结束]
多个视频：python3 sheet.py --all <文件夹> <输出文件夹> [同上参数]   # 每个视频一张
"""
import glob, os, subprocess, sys, tempfile
from PIL import Image, ImageDraw, ImageFont


def _font(size):
    for p in ['/System/Library/Fonts/Menlo.ttc', '/System/Library/Fonts/Helvetica.ttc',
              '/System/Library/Fonts/SFNSMono.ttf']:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def sheet(src, out, step=1.0, cols=8, width=200, t0=0.0, t1=None):
    tmp = tempfile.mkdtemp()
    cmd = ['ffmpeg', '-v', 'error', '-ss', str(t0)]
    if t1:
        cmd += ['-to', str(t1)]
    cmd += ['-i', src, '-vf', f'fps=1/{step},scale={width}:-2', f'{tmp}/%05d.jpg']
    subprocess.run(cmd, check=True)
    fs = sorted(glob.glob(tmp + '/*.jpg'))
    if not fs:
        print('无帧:', src); return
    w, h = Image.open(fs[0]).size
    cols = min(cols, len(fs))
    rows = (len(fs) + cols - 1) // cols
    im = Image.new('RGB', (w * cols, h * rows), (20, 20, 20))
    ft = _font(max(12, width // 10))
    for i, p in enumerate(fs):
        fr = Image.open(p)
        d = ImageDraw.Draw(fr)
        tc = t0 + i * step
        lab = f'{int(tc // 60)}:{tc % 60:04.1f}'
        bb = d.textbbox((0, 0), lab, font=ft)
        d.rectangle([0, 0, bb[2] + 8, bb[3] + 6], fill=(0, 0, 0))
        d.text((4, 2), lab, fill=(255, 220, 0), font=ft)
        im.paste(fr, ((i % cols) * w, (i // cols) * h))
        os.remove(p)
    os.rmdir(tmp)
    im.save(out, quality=85)
    print(f'-> {out}  {len(fs)} 帧')


def main():
    args = sys.argv[1:]
    opt = {'--step': '1.0', '--cols': '8', '--width': '200', '--from': '0', '--to': None}
    for k in list(opt):
        if k in args:
            i = args.index(k); opt[k] = args[i + 1]; del args[i:i + 2]
    kw = dict(step=float(opt['--step']), cols=int(opt['--cols']), width=int(opt['--width']),
              t0=float(opt['--from']), t1=float(opt['--to']) if opt['--to'] else None)
    if args[0] == '--all':
        os.makedirs(args[2], exist_ok=True)
        for f in sorted(os.listdir(args[1])):
            if f.lower().endswith(('.mp4', '.mov', '.m4v')) and not f.startswith('.'):
                sheet(os.path.join(args[1], f), os.path.join(args[2], os.path.splitext(f)[0] + '.jpg'), **kw)
    else:
        sheet(args[0], args[1], **kw)


if __name__ == '__main__':
    main()
