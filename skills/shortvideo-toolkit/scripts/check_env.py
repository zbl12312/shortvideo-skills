"""环境检查：ffmpeg 能力、Python 库、可用字体、语音模型缓存、CPU 核数。
用法：python3 check_env.py            # 人类可读
      python3 check_env.py --json     # 机器可读
"""
import glob, importlib, json, os, shutil, subprocess, sys

FILTERS = ['drawtext', 'subtitles', 'lut3d', 'zscale', 'tonemap', 'libplacebo', 'loudnorm', 'ebur128']
LIBS = ['numpy', 'cv2', 'PIL', 'scipy', 'faster_whisper', 'soundfile', 'librosa']
FONT_DIRS = ['/System/Library/Fonts', '/System/Library/Fonts/Supplemental', '/Library/Fonts',
             os.path.expanduser('~/Library/Fonts'),
             '/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData']
FONT_EXT = ('.ttf', '.ttc', '.otf')


def ffmpeg_info():
    if not shutil.which('ffmpeg'):
        return {'ffmpeg': None}
    ver = subprocess.run(['ffmpeg', '-version'], capture_output=True, text=True).stdout.split('\n')[0]
    flt = subprocess.run(['ffmpeg', '-hide_banner', '-filters'], capture_output=True, text=True).stdout
    names = {ln.split()[1] for ln in flt.splitlines() if len(ln.split()) > 2 and ln[:1] == ' '}
    enc = subprocess.run(['ffmpeg', '-hide_banner', '-encoders'], capture_output=True, text=True).stdout
    return {'ffmpeg': ver, 'ffprobe': bool(shutil.which('ffprobe')),
            'filters': {f: f in names for f in FILTERS},
            'encoders': {e: (' ' + e + ' ') in enc for e in ['libx264', 'libx265', 'h264_videotoolbox', 'aac', 'libfdk_aac']}}


def libs():
    out = {}
    for m in LIBS:
        try:
            mod = importlib.import_module(m)
            out[m] = getattr(mod, '__version__', 'ok')
        except Exception:
            out[m] = None
    return out


def fonts():
    files = []
    for d in FONT_DIRS:
        for p in glob.glob(d):
            for root, _, fs in os.walk(p):
                files += [os.path.join(root, f) for f in fs if f.lower().endswith(FONT_EXT)]
    try:
        from PIL import ImageFont
    except Exception:
        return {'count': len(files), 'cjk': [], 'korean': []}
    cjk, kr = [], []
    for f in sorted(set(files)):
        for idx in range(0, 32):
            try:
                ft = ImageFont.truetype(f, 40, index=idx)
            except Exception:
                break
            fam = ' '.join(ft.getname())
            def has(ch):
                try:
                    m = ft.getmask(ch)
                    return m.size[0] > 0 and ft.getbbox(ch) != ft.getbbox('￿')
                except Exception:
                    return False
            if has('中') and has('文'):
                cjk.append({'file': f, 'index': idx, 'name': fam})
            if has('한') and has('국'):
                kr.append({'file': f, 'index': idx, 'name': fam})
            if not f.lower().endswith('.ttc'):
                break
    return {'count': len(files), 'cjk': cjk, 'korean': kr}


def whisper_models():
    hub = os.path.expanduser('~/.cache/huggingface/hub')
    return sorted(d for d in os.listdir(hub) if 'whisper' in d.lower()) if os.path.isdir(hub) else []


def main():
    info = {'python': sys.version.split()[0], 'cpu': os.cpu_count(), **ffmpeg_info(), 'libs': libs(),
            'whisper_models': whisper_models(), 'fonts': fonts()}
    if '--json' in sys.argv:
        print(json.dumps(info, ensure_ascii=False, indent=1))
        return
    print(f"Python {info['python']}   CPU {info['cpu']} 核")
    print(f"ffmpeg: {info['ffmpeg']}")
    if info['ffmpeg']:
        print('  滤镜:', '  '.join(f"{k}{'✓' if v else '✗'}" for k, v in info['filters'].items()))
        print('  编码器:', '  '.join(f"{k}{'✓' if v else '✗'}" for k, v in info['encoders'].items()))
        if not info['filters']['drawtext']:
            print('  ! 没有 drawtext：文字需用 PIL 渲染成图层再合成')
    print('Python 库:', '  '.join(f"{k}{'✓' if v else '✗'}" for k, v in info['libs'].items()))
    print('Whisper 模型缓存:', ', '.join(info['whisper_models']) or '无（首次识别会下载，国内设 HF_ENDPOINT=https://hf-mirror.com）')
    fz = info['fonts']
    print(f"字体文件 {fz['count']} 个；含中文字形 {len(fz['cjk'])} 款，含韩文字形 {len(fz['korean'])} 款")
    for k, lab in (('cjk', '中文'), ('korean', '韩文')):
        print(f'  [{lab}] ' + ' | '.join(f['name'] for f in fz[k]))
    print('  （字体文件路径与 index 用 --json 查看，或在脚本里用 layers.find_font()）')


if __name__ == '__main__':
    main()
