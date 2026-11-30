"""环境检查：ffmpeg 能力、Python 库、可用字体、语音模型缓存、CPU 核数。
用法：python3 check_env.py            # 人类可读
      python3 check_env.py --brief    # 简短版（安装时用）：能不能用、缺什么
      python3 check_env.py --json     # 机器可读
"""
import glob, importlib, json, os, shutil, subprocess, sys
import compat

FILTERS = ['drawtext', 'subtitles', 'lut3d', 'zscale', 'tonemap', 'libplacebo', 'loudnorm', 'ebur128']
LIBS = ['numpy', 'cv2', 'PIL', 'scipy', 'faster_whisper', 'soundfile', 'librosa']
FONT_DIRS = compat.font_dirs()
# 硬件编码器只列本系统可能有的：Mac 是 videotoolbox，Windows 看显卡（NVIDIA nvenc / Intel qsv / AMD amf）
HW = ['h264_videotoolbox'] if compat.IS_MAC else ['h264_nvenc', 'h264_qsv', 'h264_amf'] if compat.IS_WIN else ['h264_nvenc', 'h264_vaapi']
FONT_EXT = ('.ttf', '.ttc', '.otf')


def ffmpeg_info():
    if not shutil.which('ffmpeg'):
        return {'ffmpeg': None}
    ver = subprocess.run(['ffmpeg', '-version'], capture_output=True, text=True, encoding='utf-8', errors='replace').stdout.split('\n')[0]
    flt = subprocess.run(['ffmpeg', '-hide_banner', '-filters'], capture_output=True, text=True, encoding='utf-8', errors='replace').stdout
    names = {ln.split()[1] for ln in flt.splitlines() if len(ln.split()) > 2 and ln[:1] == ' '}
    enc = subprocess.run(['ffmpeg', '-hide_banner', '-encoders'], capture_output=True, text=True, encoding='utf-8', errors='replace').stdout
    return {'ffmpeg': ver, 'ffprobe': bool(shutil.which('ffprobe')),
            'filters': {f: f in names for f in FILTERS},
            'encoders': {e: (' ' + e + ' ') in enc for e in ['libx264', 'libx265', 'aac'] + HW}}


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
    info = {'python': sys.version.split()[0], 'python_cmd': compat.PY, 'python_exe': sys.executable, 'os': sys.platform,
            'cpu': os.cpu_count(), **ffmpeg_info(), 'libs': libs(),
            'whisper_models': whisper_models(), 'fonts': fonts()}
    if '--json' in sys.argv:
        print(json.dumps(info, ensure_ascii=False, indent=1))
        return
    if '--brief' in sys.argv:
        brief(info)
        return
    print(f"Python {info['python']}（命令：{info['python_cmd']}，{info['python_exe']}）   CPU {info['cpu']} 核")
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


def brief(info):
    """安装时用的简短版：只说能不能用、缺什么、怎么补。"""
    need = []
    print(f"  ✓ Python {info['python']}（本机命令：{info['python_cmd']}）")
    ff = info.get('ffmpeg')
    print(f"  {'✓' if ff else '✗'} ffmpeg" + ('' if ff else '：没有，运行 brew install ffmpeg'))
    if ff:
        for k, why in (('libx264', '导出 H.264 视频'), ('loudnorm', '响度统一'), ('ebur128', '响度测量'), ('lut3d', 'HDR 转 SDR')):
            ok = info['encoders'].get(k) if k == 'libx264' else info['filters'].get(k)
            if not ok:
                need.append(f'ffmpeg 缺少 {k}（{why}），换成 Homebrew 版：brew reinstall ffmpeg')
    names = {'numpy': '数值计算', 'cv2': '图像处理（OpenCV）', 'PIL': '图片和文字（Pillow）', 'scipy': '音频滤波', 'faster_whisper': '语音转写'}
    miss = [f'{k}（{v}）' for k, v in names.items() if not info['libs'].get(k)]
    print(f"  {'✓' if not miss else '✗'} Python 组件" + ('' if not miss else '：缺 ' + '、'.join(miss)))
    if miss:
        need.append('Python 组件没装全：重新运行 ./install.sh（不要加 --no-deps）')
    fz = info['fonts']
    pf = any('PingFang' in f['name'] for f in fz['cjk'])
    print(f"  {'✓' if fz['cjk'] else '✗'} 中文字体 {len(fz['cjk'])} 款" + ('（含苹方）' if pf else ''))
    if not fz['cjk']:
        need.append('没找到中文字体，字幕会变成方块')
    wm = info['whisper_models']
    print(f"  {'✓' if wm else '·'} 语音模型" + ('：' + '、'.join(m.split('--')[-1] for m in wm) if wm else
                                            '：还没下载，第一次转写时自动下载（small 约 500MB）'))
    if need:
        print('  需要处理：')
        for n in need:
            print('    - ' + n)
    else:
        print('  环境没问题。')


if __name__ == '__main__':
    main()
