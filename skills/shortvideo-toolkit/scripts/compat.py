"""跨平台小工具（macOS / Windows / Linux）。shortvideo-toolkit 和 asset-intake 的 scripts/ 里各放一份，内容相同，改的话两份一起改。

导入时自动做一件事：Windows 上把输出改成 UTF-8。Claude Code 按 UTF-8 读脚本输出，中文 Windows 默认的 GBK 会变成乱码。

    import compat                      # 放在其他 import 前面
    compat.PY                          # 给人看的 Python 命令名：Windows 是 python，其他是 python3
    compat.font_dirs()                 # 本机系统字体目录
    compat.label_font(size)            # 缩略图、联系表上的标注字体（能显示中文）
    compat.cv2_unicode_paths()         # Windows 上让 cv2.imread / imwrite 支持中文路径
    compat.posix(path)                 # 写进索引的相对路径统一用 /
"""
import glob, os, sys

IS_WIN = os.name == 'nt'
IS_MAC = sys.platform == 'darwin'
PY = 'python' if IS_WIN else 'python3'


def _utf8_stdio():
    for s in (sys.stdout, sys.stderr):
        try:
            if s is not None and (s.encoding or '').lower().replace('-', '') != 'utf8':
                s.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass


if IS_WIN:
    _utf8_stdio()
    os.environ.setdefault('PYTHONUTF8', '1')     # 这个脚本再启动的 Python 子进程也用 UTF-8


def font_dirs():
    """本机系统字体目录（可以含通配符，用 glob 展开）。"""
    home = os.path.expanduser('~')
    if IS_MAC:
        return ['/System/Library/Fonts', '/System/Library/Fonts/Supplemental', '/Library/Fonts',
                os.path.join(home, 'Library/Fonts'), '/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData']
    if IS_WIN:
        windir = os.environ.get('WINDIR') or r'C:\Windows'
        local = os.environ.get('LOCALAPPDATA') or os.path.join(home, 'AppData', 'Local')
        return [os.path.join(windir, 'Fonts'), os.path.join(local, 'Microsoft', 'Windows', 'Fonts')]
    return ['/usr/share/fonts', '/usr/local/share/fonts', os.path.join(home, '.local/share/fonts'), os.path.join(home, '.fonts')]


# 标注用字体：先找能显示中文的，再退到等宽英文字体
_LABEL_FONTS = {
    'mac': ['/System/Library/Fonts/Hiragino Sans GB.ttc', '/System/Library/Fonts/STHeiti Medium.ttc',
            '/System/Library/Fonts/Menlo.ttc', '/System/Library/Fonts/SFNSMono.ttf', '/System/Library/Fonts/Helvetica.ttc'],
    'win': ['msyh.ttc', 'msyh.ttf', 'simhei.ttf', 'Deng.ttf', 'consola.ttf', 'arial.ttf'],
    'linux': ['/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', '/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc',
              '/usr/share/fonts/truetype/wqy/wqy-microhei.ttc', '/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf'],
}


def label_font_path():
    if IS_WIN:
        windir = os.environ.get('WINDIR') or r'C:\Windows'
        cands = [os.path.join(windir, 'Fonts', f) for f in _LABEL_FONTS['win']]
    else:
        cands = _LABEL_FONTS['mac' if IS_MAC else 'linux']
    return next((p for p in cands if os.path.exists(p)), None)


def label_font(size):
    from PIL import ImageFont
    p = label_font_path()
    if p:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size)      # Pillow 10.1+
    except TypeError:
        return ImageFont.load_default()


def cv2_unicode_paths():
    """Windows 上 OpenCV 读写带中文的路径会悄悄失败（imwrite 返回 False、imread 返回 None，都不报错）。
    换成先用 numpy 读写字节、再用 OpenCV 编解码。其他系统不需要，不改。"""
    if not IS_WIN:
        return
    import cv2
    import numpy as np
    if getattr(cv2, '_unicode_paths', False):
        return

    def imread(path, flags=cv2.IMREAD_COLOR):
        try:
            data = np.fromfile(str(path), dtype=np.uint8)
        except (OSError, ValueError):
            return None
        return cv2.imdecode(data, flags) if data.size else None

    def imwrite(path, img, params=None):
        ext = os.path.splitext(str(path))[1] or '.png'
        ok, buf = cv2.imencode(ext, img, list(params or []))
        if not ok:
            return False
        try:
            buf.tofile(str(path))
        except OSError:
            return False
        return True

    cv2.imread, cv2.imwrite = imread, imwrite
    cv2._unicode_paths = True


def posix(p):
    """相对路径统一用 /（Windows 的 relpath 会给出 \\，写进索引后和别处比较就对不上）。"""
    return p.replace('\\', '/')
