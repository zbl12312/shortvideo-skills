"""点追踪（模板匹配）：让图形/标注跟住画面里的某个物体（手持镜头也能贴住）。
用法：python3 track.py <视频> <t0> <t1> <t_init> <x> <y> [--out track.json] [--tpl 70] [--search 60] [--scale 0.5]
  在 t_init 时刻、坐标 (x, y)（原分辨率像素）处取模板，向前后双向追踪到 [t0, t1]。
  先用 sheet.py / 单帧截图确认 t_init 时目标的坐标。
输出 JSON：{"t0", "fps", "pts": [[x, y], ...]}，第 k 个点对应时间 t0 + k/fps，坐标为原分辨率，已 5 点平滑。
匹配度低于 0.4 时保持上一位置（遮挡/运动模糊时不乱跳）；输出后务必抽几帧目检。
"""
import json, sys
import cv2, numpy as np
import compat
compat.cv2_unicode_paths()   # Windows：中文路径


def read_frames(path, t0, t1, scale):
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    cap.set(cv2.CAP_PROP_POS_FRAMES, round(t0 * fps))
    out = []
    for _ in range(round((t1 - t0) * fps) + 1):
        ok, f = cap.read()
        if not ok:
            break
        out.append(cv2.cvtColor(cv2.resize(f, None, fx=scale, fy=scale), cv2.COLOR_BGR2GRAY))
    cap.release()
    return out, fps


def track(frames, k0, p0, tpl=70, search=60, thr=0.4):
    pts = [None] * len(frames)
    pts[k0] = tuple(p0)
    for d in (1, -1):
        p, ref, k = np.array(p0, float), frames[k0], k0
        while 0 <= k + d < len(frames):
            x, y = int(p[0]), int(p[1])
            t = ref[max(0, y - tpl):y + tpl, max(0, x - tpl):x + tpl]
            nk = k + d
            img = frames[nk]
            x0, y0 = max(0, x - tpl - search), max(0, y - tpl - search)
            win = img[y0:y + tpl + search, x0:x + tpl + search]
            if win.shape[0] > t.shape[0] and win.shape[1] > t.shape[1]:
                r = cv2.matchTemplate(win, t, cv2.TM_CCOEFF_NORMED)
                _, mv, _, ml = cv2.minMaxLoc(r)
                if mv > thr:
                    p = np.array([x0 + ml[0] + (x - max(0, x - tpl)), y0 + ml[1] + (y - max(0, y - tpl))], float)
                    ref = img
            pts[nk] = tuple(p)
            k = nk
    a = np.array(pts, float)
    ker = np.ones(5) / 5
    return np.stack([np.convolve(np.pad(a[:, i], 2, mode='edge'), ker, 'valid') for i in range(2)], 1)


def main():
    args = sys.argv[1:]
    opt = {'--out': 'track.json', '--tpl': '70', '--search': '60', '--scale': '0.5'}
    for k in list(opt):
        if k in args:
            i = args.index(k); opt[k] = args[i + 1]; del args[i:i + 2]
    src = args[0]
    t0, t1, ti, x, y = map(float, args[1:6])
    sc = float(opt['--scale'])
    fr, fps = read_frames(src, t0, t1, sc)
    k0 = min(len(fr) - 1, round((ti - t0) * fps))
    pts = track(fr, k0, (x * sc, y * sc), int(opt['--tpl']), int(opt['--search'])) / sc
    json.dump({'t0': t0, 'fps': fps, 'pts': pts.round(1).tolist()}, open(opt['--out'], 'w', encoding='utf-8'))
    print(f'{len(fr)} 帧  起 {pts[0].round(1).tolist()}  止 {pts[-1].round(1).tolist()}  -> {opt["--out"]}')


if __name__ == '__main__':
    main()
