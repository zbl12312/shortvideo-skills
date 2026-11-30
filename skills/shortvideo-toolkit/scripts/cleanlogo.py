"""透明底 logo 清理：去掉透明通道里的底雾、孤立噪点，平滑抖动的轮廓，输出单色干净 PNG。
用法：python3 cleanlogo.py <logo.png> <输出.png> [--color ffffff] [--scale 2] [--smooth 41] [--lo 35] [--hi 235]
  --color 填充色（十六进制 RGB，默认白）；--scale 输出是原图几倍（放大后边缘重绘，不是插值糊上去的）
  --smooth 沿轮廓平滑的窗口（越大越圆润，细节越少；41 适合 1000px 宽的字标）
  --lo/--hi 透明度低于 lo 的当底雾清掉，lo–hi 之间拉伸到 0–255
同目录另出 *_preview.jpg（深色底预览），用 Read 看一眼再用。
为什么需要：素材库的"透明白字"logo 常见问题是 alpha 里有一层 a≈1–30 的半透明雾（叠到深色画面上露出灰框），
以及压缩/抠图造成的锯齿、毛边。直接模糊再阈值会把字形糊成一团，沿轮廓平滑才能保住形状。
原图只读，不改。只适合单色 logo（会丢掉原有颜色，统一填 --color）。
"""
import os, sys
import cv2
import compat
compat.cv2_unicode_paths()   # Windows：中文路径
import numpy as np


def main():
    a = sys.argv[1:]
    opt = {'--color': 'ffffff', '--scale': '2', '--smooth': '41', '--lo': '35', '--hi': '235'}
    for k in list(opt):
        if k in a:
            i = a.index(k); opt[k] = a[i + 1]; del a[i:i + 2]
    src, out = a
    im = cv2.imread(src, cv2.IMREAD_UNCHANGED)
    if im is None or im.ndim < 3 or im.shape[2] != 4:
        sys.exit('需要带透明通道的 PNG')
    lo, hi = float(opt['--lo']), float(opt['--hi'])
    al = np.clip((im[..., 3].astype(np.float32) - lo) / (hi - lo), 0, 1)
    n, lab, st, _ = cv2.connectedComponentsWithStats((al > 0.5).astype(np.uint8))
    keep = np.isin(lab, [k for k in range(1, n) if st[k, cv2.CC_STAT_AREA] >= 40])
    al *= cv2.dilate(keep.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    k, sc, sm = 4, float(opt['--scale']), int(opt['--smooth'])
    m = cv2.resize(al, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC) > 0.5
    cs, hier = cv2.findContours(m.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    canvas = np.zeros(m.shape, np.uint8)
    for j, c in enumerate(cs):
        p = c[:, 0].astype(np.float32)
        w = min(sm, len(p) // 3 * 2 + 1)
        if w >= 3:
            pad = np.concatenate([p[-(w // 2):], p, p[:w // 2]])
            ker = np.ones(w) / w
            p = np.stack([np.convolve(pad[:, d], ker, 'valid') for d in (0, 1)], 1)
        cv2.fillPoly(canvas, [np.round(p * 16).astype(np.int32)], 255 if hier[0][j][3] < 0 else 0, cv2.LINE_AA, shift=4)
    al = cv2.resize(canvas.astype(np.float32) / 255, None, fx=sc / k, fy=sc / k, interpolation=cv2.INTER_AREA)
    ys, xs = np.where(al > 0.02)
    al = al[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    rgb = [int(opt['--color'][i:i + 2], 16) for i in (0, 2, 4)]
    res = np.zeros(al.shape + (4,), np.uint8)
    res[..., :3] = rgb[::-1]
    res[..., 3] = (al * 255).astype(np.uint8)
    cv2.imwrite(out, res)
    bg = (48, 30, 14) if sum(rgb) > 380 else (235, 235, 235)
    prev = np.full(al.shape + (3,), bg, np.float32) * (1 - al[..., None]) + np.array(rgb[::-1]) * al[..., None]
    cv2.imwrite(os.path.splitext(out)[0] + '_preview.jpg', prev.astype(np.uint8))
    print(f'-> {out}  {res.shape[1]}x{res.shape[0]}')


if __name__ == '__main__':
    main()
