"""逐帧合成底座：读帧器 + 并行分块渲染 + 单帧预览。画面长什么样完全由你的 scene 脚本决定。

scene 脚本（任意 .py）需提供：
    W, H, FPS, NFRAMES          # 画幅、帧率、总帧数
    def render_frame(i): ...    # 返回第 i 帧，H x W x 3 的 uint8 BGR 数组
    def cleanup(): ...          # 可选：子进程结束前调用（关闭读帧器等）

用法：
    python3 framepipe.py test   scene.py <输出文件夹> 1.5 12.0 33.2   # 渲染指定秒数的单帧 jpg，先看图再整片渲
    python3 framepipe.py range  scene.py 10 18 preview.mp4            # 渲一小段预览
    python3 framepipe.py render scene.py video.mp4 [--workers 8]      # 全片并行渲染（无音轨）
中间编码 crf 15 / bt709，分 workers*2 块并行，最后无损拼接。

在 scene 脚本里读素材帧：
    from framepipe import Reader
    r = Reader('clip.mp4', size=(W, H), fps=FPS)   # 输出尺寸/帧率可强制统一
    f = r.frame(i)       # 第 i 帧（顺序读最快；倒退或跳超过 60 帧会自动精确 seek）
    f = r.at(2.37)       # 按秒取帧
"""
import importlib.util, math, os, subprocess, sys, time
import compat  # noqa: F401
import numpy as np

_SCENE = None


class Reader:
    def __init__(self, path, size=None, fps=None, matrix='bt709'):
        self.path, self.p, self.pos, self.cache = path, None, 0, {}
        info = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                               'stream=width,height,r_frame_rate:format=duration', '-of', 'default=nw=1', path],
                              capture_output=True, text=True, encoding='utf-8', errors='replace').stdout
        kv = dict(l.split('=', 1) for l in info.split() if '=' in l)
        a, b = kv.get('r_frame_rate', '30/1').split('/')
        self.src_fps = float(a) / float(b)
        self.fps = fps or self.src_fps
        self.w, self.h = size or (int(kv['width']), int(kv['height']))
        self.n = int(float(kv.get('duration', 0)) * self.fps)
        self.size, self.matrix = size, matrix

    def close(self):
        if self.p:
            self.p.kill(); self.p.wait(); self.p = None

    def _start(self, i):
        self.close()
        ss = max(0.0, (i - 0.5) / self.fps)
        vf = [f'scale=in_color_matrix={self.matrix}:in_range=tv']
        if self.size:
            vf = [f'scale={self.w}:{self.h}:force_original_aspect_ratio=increase:in_color_matrix={self.matrix}:in_range=tv',
                  f'crop={self.w}:{self.h}']
        vf.append(f'fps={self.fps}')
        self.p = subprocess.Popen(['ffmpeg', '-v', 'error', '-ss', f'{ss:.4f}', '-i', self.path, '-vf', ','.join(vf),
                                   '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-'], stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, bufsize=self.w * self.h * 6)
        self.pos = i

    def frame(self, i):
        i = int(min(max(i, 0), max(self.n - 1, 0)))
        if i in self.cache:
            return self.cache[i]
        if self.p is None or i < self.pos or i - self.pos > 60:
            self._start(i)
        f, sz = None, self.w * self.h * 3
        while self.pos <= i:
            buf = self.p.stdout.read(sz)
            if len(buf) < sz:
                break
            f = np.frombuffer(buf, np.uint8).reshape(self.h, self.w, 3)
            self.cache[self.pos] = f
            self.pos += 1
        if f is None:
            f = self.cache[max(self.cache)] if self.cache else np.zeros((self.h, self.w, 3), np.uint8)
        while len(self.cache) > 4:
            del self.cache[min(self.cache)]
        return f

    def at(self, s):
        return self.frame(math.floor(s * self.fps + 1e-6))


def load_scene(path):
    global _SCENE
    if _SCENE is None:
        path = os.path.abspath(path)
        sys.path.insert(0, os.path.dirname(path))
        spec = importlib.util.spec_from_file_location('scene', path)
        _SCENE = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_SCENE)
    return _SCENE


def render_chunk(job):
    scene_path, a, b, out = job
    S = load_scene(scene_path)
    enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24',
                            '-s', f'{S.W}x{S.H}', '-r', str(S.FPS), '-i', '-',
                            '-vf', 'scale=out_color_matrix=bt709:out_range=tv,'
                                   'setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv',
                            '-c:v', 'libx264', '-preset', 'medium',
                            '-crf', '15', '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709',
                            '-color_trc', 'bt709', '-color_range', 'tv', out], stdin=subprocess.PIPE)
    for i in range(a, b):
        enc.stdin.write(np.ascontiguousarray(S.render_frame(i), np.uint8).tobytes())
    enc.stdin.close()
    enc.wait()
    if hasattr(S, 'cleanup'):
        S.cleanup()
    return out


def main():
    mode, scene = sys.argv[1], sys.argv[2]
    if mode == 'test':
        import cv2
        compat.cv2_unicode_paths()
        S = load_scene(scene)
        os.makedirs(sys.argv[3], exist_ok=True)
        for ts in sys.argv[4:]:
            p = os.path.join(sys.argv[3], f'{float(ts):08.3f}.jpg')
            cv2.imwrite(p, S.render_frame(round(float(ts) * S.FPS)), [cv2.IMWRITE_JPEG_QUALITY, 90])
            print('->', p)
        return
    if mode == 'range':
        S = load_scene(scene)
        render_chunk((scene, round(float(sys.argv[3]) * S.FPS), round(float(sys.argv[4]) * S.FPS), sys.argv[5]))
        print('->', sys.argv[5])
        return
    if mode == 'render':
        import multiprocessing as mp
        args = sys.argv[3:]
        nw = os.cpu_count() or 4
        if '--workers' in args:
            k = args.index('--workers'); nw = int(args[k + 1]); del args[k:k + 2]
        out = args[0]
        S = load_scene(scene)
        n, nch = S.NFRAMES, nw * 2
        cdir = os.path.splitext(out)[0] + '_chunks'
        os.makedirs(cdir, exist_ok=True)
        bounds = [round(n * k / nch) for k in range(nch + 1)]
        jobs = [(scene, bounds[k], bounds[k + 1], os.path.join(cdir, f'c{k:03d}.mp4')) for k in range(nch)]
        t0 = time.time()
        with mp.get_context('spawn').Pool(nw) as p:
            for r in p.imap_unordered(render_chunk, jobs):
                print('done', os.path.basename(r), f'{time.time() - t0:.0f}s', flush=True)
        lst = os.path.join(cdir, 'list.txt')
        with open(lst, 'w', encoding='utf-8') as f:
            for j in jobs:
                f.write(f"file '{os.path.abspath(j[3])}'\n")
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', out],
                       check=True)
        print(f'-> {out}  {n} 帧  用时 {time.time() - t0:.0f}s')


if __name__ == '__main__':
    main()
