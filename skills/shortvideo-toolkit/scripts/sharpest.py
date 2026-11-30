"""在一段视频里找最清晰的帧（拉普拉斯方差），用于定格、封面取景、手持素材避开糊帧。
用法：python3 sharpest.py <视频> [--from 0] [--to 结束] [--top 5] [--export 输出文件夹]
"""
import os, sys
import cv2
import compat
compat.cv2_unicode_paths()   # Windows：中文路径


def scan(path, t0=0.0, t1=None):
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    cap.set(cv2.CAP_PROP_POS_MSEC, t0 * 1000)
    res, i = [], round(t0 * fps)
    while True:
        ok, f = cap.read()
        if not ok or (t1 is not None and i / fps > t1):
            break
        g = cv2.cvtColor(cv2.resize(f, None, fx=0.5, fy=0.5), cv2.COLOR_BGR2GRAY)
        res.append((cv2.Laplacian(g, cv2.CV_64F).var(), i / fps, i))
        i += 1
    cap.release()
    return res, fps


def main():
    args = sys.argv[1:]
    opt = {'--from': '0', '--to': None, '--top': '5', '--export': None}
    for k in list(opt):
        if k in args:
            j = args.index(k); opt[k] = args[j + 1]; del args[j:j + 2]
    src = args[0]
    res, fps = scan(src, float(opt['--from']), float(opt['--to']) if opt['--to'] else None)
    best = sorted(res, reverse=True)[:int(opt['--top'])]
    for v, t, i in best:
        print(f'{t:8.3f}s  帧{i:6d}  清晰度 {v:9.1f}')
    if opt['--export']:
        os.makedirs(opt['--export'], exist_ok=True)
        cap = cv2.VideoCapture(src)
        for v, t, i in best:
            cap.set(cv2.CAP_PROP_POS_FRAMES, i)
            ok, f = cap.read()
            if ok:
                cv2.imwrite(os.path.join(opt['--export'], f'{os.path.basename(src)}_{t:.3f}.jpg'), f,
                            [cv2.IMWRITE_JPEG_QUALITY, 95])
        cap.release()


if __name__ == '__main__':
    main()
