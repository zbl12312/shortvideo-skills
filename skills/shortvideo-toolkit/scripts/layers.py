"""图层工具（不含任何风格预设）：按字形覆盖找字体、文字转 RGBA 图层、预乘 alpha 合成、基础缓动。
本机 ffmpeg 没有 drawtext 时，所有文字都用这里渲染成图层后合到帧上。

    from layers import find_font, text_layer, over, ease
    fp, idx = find_font('中文한국')                  # 找到同时含这些字形的字体（优先苹方/系统字体）
    fp, idx = find_font(name='DIN Condensed')        # 或按名称找
    lay = text_layer('标题', fp, 120, (255, 255, 255), index=idx, track=4)   # 预乘 RGBA uint8
    over(frame_bgr, lay, x, y, alpha=0.8)            # 原地合成到 BGR 帧，(x, y) 为图层左上角
"""
import functools, glob, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compat

_DIRS = compat.font_dirs()


@functools.lru_cache(None)
def _all_faces():
    files = []
    for d in _DIRS:
        for p in glob.glob(d):
            for root, _, fs in os.walk(p):
                files += [os.path.join(root, f) for f in fs if f.lower().endswith(('.ttf', '.ttc', '.otf'))]
    faces = []
    for f in sorted(set(files)):
        for i in range(32):
            try:
                ft = ImageFont.truetype(f, 32, index=i)
            except Exception:
                break
            faces.append((f, i, ' '.join(ft.getname())))
            if not f.lower().endswith('.ttc'):
                break
    return faces


def list_fonts(contains=''):
    """列出所有字体（可按名称子串过滤），返回 [(文件, index, 名称)]。"""
    return [x for x in _all_faces() if contains.lower() in x[2].lower()]


def _covers(path, idx, chars):
    try:
        ft = ImageFont.truetype(path, 32, index=idx)
        t = ft.getmask('￿')
        tofu = (t.size, bytes(t)) if t.getbbox() else None
        for c in chars:
            m = ft.getmask(c)
            # 只比外框会误判（S、C 等字母的外框可能恰好和缺字方块一样），所以比整张字形像素
            if m.getbbox() is None or (tofu and c.strip() and (m.size, bytes(m)) == tofu):
                return False
        return True
    except Exception:
        return False


def find_font(chars='', name=None):
    """按名称和/或字形覆盖找字体，返回 (文件路径, index)；找不到返回 None。"""
    cands = list_fonts(name) if name else _all_faces()
    pref = ('PingFang', 'Hiragino Sans GB', 'Microsoft YaHei', 'Noto Sans CJK', 'Source Han Sans', 'SimHei',
            'Apple SD Gothic', 'Malgun Gothic', 'Helvetica', 'Arial')   # macOS / Windows / Linux 常见中文、韩文、英文字体
    cands = sorted(cands, key=lambda x: next((k for k, p in enumerate(pref) if p in x[2]), 99))
    for f, i, _ in cands:
        if not chars or _covers(f, i, chars.replace(' ', '')):
            return f, i
    return None


def missing_glyphs(text, path, index=0):
    """返回该字体缺失的字符（缺字会显示成方块，需换字体或改用矢量图形绘制）。"""
    return [c for c in set(text) if c.strip() and not _covers(path, index, c)]


@functools.lru_cache(2048)
def text_layer(text, path, size, color=(255, 255, 255), index=0, track=0, stroke=0, stroke_color=(0, 0, 0),
               alpha=255, tight=False):
    """文字 -> 预乘 RGBA uint8。color 为 RGB；track 为字距像素；tight 时上下裁到字形边界。"""
    ft = ImageFont.truetype(path, size, index=index)
    pad = stroke + 8
    asc, desc = ft.getmetrics()
    ws = [ft.getlength(c) for c in text]
    tw = int(sum(ws) + track * max(0, len(text) - 1)) + pad * 2
    im = Image.new('RGBA', (max(tw, 1), asc + desc + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x = pad
    for c, w in zip(text, ws):
        d.text((x, pad), c, font=ft, fill=tuple(color) + (alpha,), stroke_width=stroke,
               stroke_fill=tuple(stroke_color) + (alpha,))
        x += w + track
    a = np.asarray(im, np.float32)
    ys = np.where(a[..., 3].max(1) > 0)[0]
    xs = np.where(a[..., 3].max(0) > 0)[0]
    if len(xs):
        a = a[:, max(0, xs[0] - 2):xs[-1] + 3]
        if tight:
            a = a[max(0, ys[0] - 2):ys[-1] + 3]
    a[..., :3] *= a[..., 3:4] / 255.0
    return a.astype(np.uint8)


def premul(rgba):
    """普通 RGBA（PIL 图或数组）-> 预乘 RGBA uint8。"""
    a = np.asarray(rgba, np.float32).copy()
    a[..., :3] *= a[..., 3:4] / 255.0
    return a.astype(np.uint8)


def over(frame, layer, x, y, alpha=1.0):
    """把预乘 RGBA 图层(RGB 顺序) 合成到 BGR 帧（uint8 或 float32，原地修改），自动裁到画面内。"""
    H, W = frame.shape[:2]
    h, w = layer.shape[:2]
    x, y = int(round(x)), int(round(y))
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0:
        return frame
    L = layer[y0 - y:y1 - y, x0 - x:x1 - x].astype(np.float32) * alpha
    reg = frame[y0:y1, x0:x1].astype(np.float32)
    out = L[..., 2::-1] + reg * (1 - L[..., 3:4] / 255.0)
    frame[y0:y1, x0:x1] = out if frame.dtype == np.float32 else np.clip(out, 0, 255).astype(frame.dtype)
    return frame


def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def prog(t, t0, d):
    """t 在 [t0, t0+d] 内的线性进度 0..1。"""
    return clamp((t - t0) / d) if d > 0 else float(t >= t0)


ease = {
    'linear': lambda x: x,
    'in2': lambda x: x * x, 'out2': lambda x: 1 - (1 - x) ** 2,
    'in3': lambda x: x ** 3, 'out3': lambda x: 1 - (1 - x) ** 3,
    'inout3': lambda x: 4 * x ** 3 if x < .5 else 1 - (-2 * x + 2) ** 3 / 2,
    'out5': lambda x: 1 - (1 - x) ** 5,
    'outexpo': lambda x: 1.0 if x >= 1 else 1 - 2 ** (-10 * x),
    'outback': lambda x, s=1.7: 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2,
}
