"""iPhone HLG(BT.2020) -> SDR(BT.709) 转换。自建 65³ 3D LUT（本机 ffmpeg 无 zscale/tonemap）。
用法：python3 hdr2sdr.py <输入文件或文件夹> <输出文件夹> [--size 1080x1920] [--fps 30] [--white 260] [--jobs 4]
  --size  目标画幅，按"铺满后居中裁切"处理；省略则保持原尺寸
  --white 参考白亮度(nit)，越小画面越亮；260 适合手机屏，标准值约 203
输出 H.264 crf 12、GOP 10（便于后续频繁跳帧读取），无音轨。SDR 输入会被跳过。
"""
import json, os, subprocess, sys
import compat  # noqa: F401
from concurrent.futures import ThreadPoolExecutor
import numpy as np


def make_lut(path, white=260.0, n=65, knee=0.78):
    a, b, c = 0.17883277, 0.28466892, 0.55991073
    g = np.linspace(0, 1, n)
    B, G, R = np.meshgrid(g, g, g, indexing='ij')           # .cube 中 R 变化最快
    e = np.stack([R, G, B], -1).reshape(-1, 3)
    E = np.where(e <= 0.5, e * e / 3.0, (np.exp((e - c) / a) + b) / 12.0)   # HLG 反 OETF
    Ys = E[:, 0] * 0.2627 + E[:, 1] * 0.6780 + E[:, 2] * 0.0593
    Fd = E * np.power(np.maximum(Ys, 1e-6), 0.2)[:, None]    # OOTF γ=1.2，1.0 = 1000 nit
    x = Fd / (white / 1000.0)
    M = np.array([[1.6605, -0.5876, -0.0728], [-0.1246, 1.1329, -0.0083], [-0.0182, -0.1006, 1.1187]])
    x = np.maximum(np.einsum('ij,nj->ni', M, x), 0)           # BT.2020 -> BT.709
    m = np.max(x, 1)
    y = np.where(m < knee, m, knee + (1 - knee) * (1 - np.exp(-(m - knee) / (1 - knee))))  # 高光软拐点
    x = np.clip(x * (y / np.maximum(m, 1e-6))[:, None], 0, 1)
    out = np.where(x < 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(f'LUT_3D_SIZE {n}\n')
        for r in out:
            f.write(f'{r[0]:.5f} {r[1]:.5f} {r[2]:.5f}\n')
    return path


def transfer(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                        'stream=color_transfer', '-of', 'json', path], capture_output=True, text=True, encoding='utf-8', errors='replace')
    s = json.loads(r.stdout or '{}').get('streams', [{}])
    return s[0].get('color_transfer') if s else None


def convert(src, dst, lut, size=None, fps=None):
    # LUT 用相对文件名、ffmpeg 在 LUT 所在文件夹里运行：滤镜参数里不出现完整路径，
    # 避开 Windows 盘符的冒号（会被当成参数分隔符）和中文、空格的转义问题
    src, dst = os.path.abspath(src), os.path.abspath(dst)
    vf = ['scale=in_color_matrix=bt2020:in_range=tv', 'format=gbrp16le', f'lut3d=file={os.path.basename(lut)}']
    if size:
        w, h = size
        vf += [f'scale={w}:{h}:force_original_aspect_ratio=increase:out_color_matrix=bt709:out_range=tv',
               f'crop={w}:{h}']
    else:
        vf += ['scale=out_color_matrix=bt709:out_range=tv']
    if fps:
        vf.append(f'fps={fps}')
    vf += ['format=yuv420p', 'setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv']  # 否则会沿用 HLG 标记
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-an', '-vf', ','.join(vf), '-c:v', 'libx264',
                    '-crf', '12', '-preset', 'fast', '-g', '10', '-color_primaries', 'bt709', '-color_trc', 'bt709',
                    '-colorspace', 'bt709', '-color_range', 'tv', dst], check=True, cwd=os.path.dirname(os.path.abspath(lut)))
    return dst


def main():
    args = sys.argv[1:]
    opt = {'--size': None, '--fps': None, '--white': '260', '--jobs': '4'}
    for k in list(opt):
        if k in args:
            i = args.index(k); opt[k] = args[i + 1]; del args[i:i + 2]
    src, out = args[0], args[1]
    os.makedirs(out, exist_ok=True)
    size = tuple(int(v) for v in opt['--size'].split('x')) if opt['--size'] else None
    lut = make_lut(os.path.join(out, f"hlg2sdr_w{opt['--white']}.cube"), float(opt['--white']))
    files = [os.path.join(src, f) for f in sorted(os.listdir(src))] if os.path.isdir(src) else [src]
    files = [f for f in files if f.lower().endswith(('.mov', '.mp4', '.m4v')) and not os.path.basename(f).startswith('.')]
    jobs = []
    for f in files:
        tr = transfer(f)
        if tr != 'arib-std-b67':
            print(f'跳过（非 HLG，transfer={tr}）: {f}')
            continue
        jobs.append((f, os.path.join(out, os.path.splitext(os.path.basename(f))[0] + '.mp4')))
    with ThreadPoolExecutor(int(opt['--jobs'])) as ex:
        for d in ex.map(lambda j: convert(j[0], j[1], lut, size, opt['--fps']), jobs):
            print('ok', d)


if __name__ == '__main__':
    main()
