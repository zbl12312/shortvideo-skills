"""素材入库：把新素材复制进公共素材库，生成缩略图/分析数据，标注后写入 clips.json 并重新生成 素材备注.md。

用法：
  python3 intake.py init [--name 素材库名称]              新建一个空素材库（素材库/ 素材索引/ 知识库/ 和模板），并登记到 shortvideo-toolkit；
        已有的文件一律不覆盖，可以重复运行
  python3 intake.py info                                 素材库位置、现有数量、文件夹、各字段已用过的取值
  python3 intake.py stage <文件或文件夹...> [--name 批次名] [--no-asr]
        复制到 素材索引/_暂存/<批次>/files/ 并校验；跳过隐藏文件/代理文件/微信封面/与库内重复的文件；
        视频出 6 帧缩略条 + 12 帧接触表 + motion/亮度/音量 + 语音转写；图片出缩略图 + 透明区域/色彩模式；文档出文字预览。
        结果写 manifest.json，并生成待填写的 annotations.json
  python3 intake.py commit <批次目录> [--dry-run]
        校验 annotations.json → 备份 → 把文件从暂存区移入素材库/知识库 → 写 strips/meta/notes → 更新 clips.json
        → 更新模板与 素材备注.md → 追加 入库记录.md → 更新素材库登记说明 → 删除暂存批次 → 自检
  python3 intake.py render-notes [--check]              按 clips.json + 模板重新生成 素材备注.md（--check 只比较不写入）
  python3 intake.py check                                自检：文件存在、id 唯一、数量、缩略图、文字稿、库内未登记文件
  python3 intake.py discard <批次目录>                    放弃一个暂存批次（只删暂存区里的副本，原文件不受影响）
  python3 intake.py sfx-scan [--force] [--workers 8]    音效库：原地扫描 config.json 里 sfx.sources 登记的文件夹（不复制），
        写客观特征到 音效索引/sfx.json + 波形图 + README.md，增量更新（详见 sfxscan.py）
素材库位置读 ../config.json 的 library（含 素材库/ 素材索引/ 知识库/ 三个子文件夹）。config.json 由 install.sh 生成，格式见 ../config.example.json。
环境变量 ASSET_INTAKE_LIBRARY / ASSET_INTAKE_REGISTRY 可临时指向另一个素材库或登记表（多个素材库、测试时用）。
"""
import datetime, filecmp, hashlib, json, os, re, shutil, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compat
import notes as notes_mod

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
    CFG = json.load(open(os.path.join(SKILL, 'config.json'), encoding='utf-8'))
except FileNotFoundError:
    CFG = {}
ROOT = os.path.abspath(os.path.expanduser(os.environ.get('ASSET_INTAKE_LIBRARY') or CFG.get('library') or '~/短视频素材库'))
REGISTRY = (os.environ.get('ASSET_INTAKE_REGISTRY') or CFG.get('registry') or      # 没写就用同级 shortvideo-toolkit 的登记表
            os.path.join(os.path.dirname(SKILL), 'shortvideo-toolkit', 'library', 'libraries.json'))
TEMPLATES = os.path.join(SKILL, 'templates')
LIB, IDX, KB = (os.path.join(ROOT, x) for x in ('素材库', '素材索引', '知识库'))
CLIPS, NOTES_MD = os.path.join(IDX, 'clips.json'), os.path.join(LIB, '素材备注.md')
TEMPLATE, LOG = os.path.join(IDX, '素材备注模板.md'), os.path.join(IDX, '入库记录.md')
STAGE, BACKUP = os.path.join(IDX, '_暂存'), os.path.join(IDX, '备份')

VIDEO_EXT = {'.mp4', '.mov', '.m4v', '.avi', '.mkv', '.mts', '.m2ts', '.webm', '.3gp', '.mpg', '.mpeg', '.wmv', '.flv'}
IMAGE_EXT = {'.jpg', '.jpeg', '.png', '.webp', '.tif', '.tiff', '.bmp', '.gif', '.heic', '.heif'}
DOC_EXT = {'.md', '.txt', '.docx', '.doc', '.pdf', '.html', '.htm', '.rtf', '.pptx', '.ppt', '.xlsx', '.xls', '.csv', '.pages', '.key', '.numbers'}
JUNK_EXT = {'.lrf', '.thm', '.xmp', '.aae', '.ds_store', '.ini', '.db', '.tmp', '.part', '.crdownload', '.lnk', '.url'}


def die(msg):
    print('错误：' + msg, file=sys.stderr)
    sys.exit(1)


def need_lib():
    if not os.path.isfile(CLIPS):
        if not CFG and not os.environ.get('ASSET_INTAKE_LIBRARY'):
            die(f'还没配置素材库：没有 {SKILL}/config.json（运行仓库里的 install.sh，或复制 config.example.json 后运行 intake.py init）')
        die(f'素材库不可用：找不到 {CLIPS}（新库先运行 intake.py init；移动硬盘没插上或路径变了就改 {SKILL}/config.json）')


def load_index():
    return json.load(open(CLIPS, encoding='utf-8'))


def save_json(p, d):
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def inside(p, root):
    """p 是否在 root 里面。Windows 上两个路径不在同一个盘时 commonpath 会报错，当作不在。"""
    p, root = os.path.realpath(p), os.path.realpath(root)
    try:
        return os.path.commonpath([p, root]) == root
    except ValueError:
        return False


def stamp():
    return datetime.datetime.now().strftime('%Y%m%d_%H%M%S')


# ---------------------------------------------------------------- 分析：视频

def probe(f):
    r = subprocess.run(['ffprobe', '-v', 'error', '-print_format', 'json', '-show_streams', '-show_format', f], capture_output=True, text=True, encoding='utf-8', errors='replace')
    j = json.loads(r.stdout or '{}')
    vs = [s for s in j.get('streams', []) if s.get('codec_type') == 'video' and s.get('disposition', {}).get('attached_pic') != 1]
    if not vs:
        return None
    v = vs[0]
    a, _, b = v.get('avg_frame_rate', '0/1').partition('/')
    fps = round(int(a) / int(b), 2) if b and int(b) else 0
    fps = int(fps) if fps == int(fps) else fps
    tags = {**j['format'].get('tags', {}), **v.get('tags', {})}
    w, h = int(v['width']), int(v['height'])
    rot = v.get('tags', {}).get('rotate') or next((str(int(sd.get('rotation', 0))) for sd in v.get('side_data_list', []) if 'rotation' in sd), '0')
    if rot.lstrip('-') in ('90', '270'):
        w, h = h, w
    return {'duration': round(float(j['format'].get('duration', 0)), 2), 'width': w, 'height': h, 'fps': fps,
            'codec': v.get('codec_name'), 'pix_fmt': v.get('pix_fmt'), 'bit_depth': v.get('bits_per_raw_sample'),
            'color_transfer': v.get('color_transfer'), 'creation_time_utc': tags.get('creation_time'),
            'camera': ' '.join(x for x in (tags.get('com.apple.quicktime.make') or tags.get('make'), tags.get('com.apple.quicktime.model') or tags.get('model')) if x) or None,
            'location': tags.get('com.apple.quicktime.location.ISO6709') or tags.get('location'),
            'has_audio': any(s.get('codec_type') == 'audio' for s in j['streams']), 'size': int(j['format'].get('size', 0))}


def frame(f, t, w, h):
    import numpy as np
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', f'{t:.2f}', '-i', f, '-frames:v', '1', '-vf', f'scale={w}:{h}',
                          '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'], capture_output=True).stdout
    if len(raw) < w * h * 3:
        return np.zeros((h, w, 3), np.uint8)
    return np.frombuffer(raw[:w * h * 3], np.uint8).reshape(h, w, 3)


def video_strip(f, label, dur, w, h, dst):
    """与库内已有缩略条同一格式：6 帧 + 40px 标题栏（黄色时间、右侧编号与时长）。竖屏 300×534，横屏 534×300。"""
    from PIL import Image, ImageDraw, ImageFont
    font = compat.label_font(26)            # 能显示中文的字体（标题栏里的 id 可能是中文）
    fw, fh = (300, 534) if h >= w else (534, 300)
    times = [round(dur * (i + 0.5) / 6, 2) for i in range(6)]
    im = Image.new('RGB', (fw * 6, fh + 40), (17, 17, 17))
    d = ImageDraw.Draw(im)
    for i, t in enumerate(times):
        im.paste(Image.fromarray(frame(f, t, fw, fh)), (i * fw, 40))
        d.text((i * fw + 8, 6), f'{t:.1f}s', fill=(255, 210, 0), font=font)
    lab = f'{label}  {dur:.1f}s'
    while len(label) > 1 and d.textlength(lab, font=font) > fw - 100:   # 不压住最后一帧的时间
        label = label[1:]
        lab = f'{label}  {dur:.1f}s'
    d.text((fw * 6 - 8 - d.textlength(lab, font=font), 6), lab, fill='white', font=font)
    im.save(dst, quality=85)
    return times


def video_sheet(f, dur, w, h, dst, n=12):
    """标注用接触表：n 帧 4 列，每帧标时间。"""
    from PIL import Image, ImageDraw, ImageFont
    font = compat.label_font(22)
    fw, fh = (270, 480) if h >= w else (480, 270)
    cols = 4
    rows = (n + cols - 1) // cols
    im = Image.new('RGB', (fw * cols, (fh + 30) * rows), (17, 17, 17))
    d = ImageDraw.Draw(im)
    for i in range(n):
        t = dur * (i + 0.5) / n
        x, y = (i % cols) * fw, (i // cols) * (fh + 30)
        im.paste(Image.fromarray(frame(f, t, fw, fh)), (x, y + 30))
        d.text((x + 6, y + 4), f'{t:.1f}s', fill=(255, 210, 0), font=font)
    im.save(dst, quality=80)


def video_stats(f, dur, has_audio):
    import numpy as np
    ts = list(np.arange(0.5, max(dur - 0.2, 0.6), 1.5)) or [dur / 2]
    fr = [frame(f, t, 64, 114).astype(np.float32).mean(2) for t in ts]
    motion = float(np.mean([np.abs(fr[i + 1] - fr[i]).mean() for i in range(len(fr) - 1)])) if len(fr) > 1 else 0.0
    amean = amax = None
    if has_audio:
        vd = subprocess.run(['ffmpeg', '-v', 'info', '-i', f, '-vn', '-af', 'volumedetect', '-f', 'null', '-'], capture_output=True, text=True, encoding='utf-8', errors='replace').stderr
        g = lambda k: (lambda m: float(m.group(1)) if m else None)(re.search(k + r': (-?[\d.]+) dB', vd))
        amean, amax = g('mean_volume'), g('max_volume')
    return round(motion, 1), round(float(np.mean(fr)), 1), amean, amax


_whisper = None


def asr(f):
    """faster-whisper small。先中文（带静音过滤），没结果试英文，再关掉静音过滤自动识别语言（能抓到很轻的人声）。"""
    global _whisper
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return {'note': '未安装 faster-whisper，跳过转写', 'segments': []}
    if _whisper is None:
        _whisper = WhisperModel('small', device='cpu', compute_type='int8')
    tries = [('zh', True), ('en', True), (None, False)]
    for lang, vad in tries:
        segs, info = _whisper.transcribe(f, language=lang, vad_filter=vad, beam_size=5)
        out = [{'start': round(s.start, 1), 'end': round(s.end, 1), 'text': s.text.strip()} for s in segs
               if s.text.strip() and s.no_speech_prob < 0.6]
        if out:
            return {'note': f'faster-whisper small 自动转写（语言 {lang or info.language}，{"有" if vad else "无"}静音过滤），未校对',
                    'language': lang or info.language, 'segments': out}
    return {'note': '三次尝试（中文 / 英文 / 关静音过滤）都没有识别到人声', 'segments': []}


# ---------------------------------------------------------------- 分析：图片 / 文档

def image_info(f, thumb_dst):
    from PIL import Image
    src, tmp = f, None
    if f.lower().endswith(('.heic', '.heif')):
        if compat.IS_MAC and shutil.which('sips'):              # macOS 自带，旋转方向也处理好了
            tmp = tempfile.NamedTemporaryFile(suffix='.png', delete=False).name
            subprocess.run(['sips', '-s', 'format', 'png', f, '--out', tmp], capture_output=True)
            src = tmp
        else:                                                   # Windows / Linux：用 pillow-heif 直接读
            try:
                import pillow_heif
                pillow_heif.register_heif_opener()
            except ImportError:
                raise RuntimeError('读 HEIC 照片需要 pillow-heif：python -m pip install pillow-heif')
    try:
        im = Image.open(src)
        fmt, mode = (im.format or os.path.splitext(f)[1][1:]).lower(), im.mode
        frames = getattr(im, 'n_frames', 1)
        im.seek(0)
        rgba = im.convert('RGBA')
        a = rgba.getchannel('A')
        lo, _ = a.getextrema()
        alpha = 'A' in mode or 'transparency' in im.info
        real_alpha = alpha and lo < 255
        bbox = a.point(lambda v: 255 if v > 8 else 0).getbbox() if real_alpha else None
        bg = Image.new('RGBA', rgba.size, (128, 128, 128, 255))
        bg.alpha_composite(rgba)
        t = bg.convert('RGB')
        t.thumbnail((480, 480 * 20))
        if t.width != 480:
            t = t.resize((480, max(1, round(t.height * 480 / t.width))))
        t.save(thumb_dst, quality=85)
        info = {'width': im.width, 'height': im.height, 'format': 'jpg' if fmt == 'jpeg' else fmt, 'color_mode': mode,
                'alpha': bool(real_alpha), 'frames': frames}
        if bbox:
            info['content_bbox'] = list(bbox)
            info['content_ratio'] = round((bbox[2] - bbox[0]) * (bbox[3] - bbox[1]) / (im.width * im.height), 3)
        flags = []
        if mode == 'CMYK':
            flags.append('CMYK 色彩模式（印刷稿），读入时需先转 RGB')
        if alpha and not real_alpha:
            flags.append(f'图片为 {mode}，但没有透明像素')
        if max(im.width, im.height) < 1080:
            flags.append(f'分辨率较低（{im.width}×{im.height}）')
        if bbox and info['content_ratio'] < 0.5:
            flags.append('透明边距较大，使用前按 content_bbox 裁掉空白')
        if frames > 1:
            flags.append(f'动图，{frames} 帧')
        info['auto_flags'] = flags
        return info
    finally:
        if tmp and os.path.exists(tmp):
            os.remove(tmp)


def _zip_text(f, pattern, para_end):
    """docx / pptx / xlsx 都是 zip 包着的 XML：把段落结尾换成换行，去掉标签。不依赖任何系统命令或第三方库。"""
    import html, zipfile
    with zipfile.ZipFile(f) as z:
        names = [n for n in z.namelist() if re.fullmatch(pattern, n)]
        names.sort(key=lambda n: [int(x) if x.isdigit() else x for x in re.split(r'(\d+)', n)])
        out = []
        for name in names:
            x = z.read(name).decode('utf-8', 'replace')
            x = re.sub(r'<w:tab/>|<a:tab/>', '\t', x)
            x = re.sub(para_end, '\n', x)
            out.append(html.unescape(re.sub(r'<[^>]+>', '', x)))
    return '\n'.join(out)


RTF_SKIP = {'fonttbl', 'colortbl', 'stylesheet', 'info', 'pict', 'object', 'header', 'footer', 'headerl', 'headerr',
            'footerl', 'footerr', 'listtable', 'listoverridetable', 'themedata', 'colorschememapping', 'datastore',
            'latentstyles', 'rsidtbl', 'generator', 'xmlnstbl', 'mmathPr', 'filetbl', 'revtbl', 'pgdsctbl'}
RTF_CHARS = {'par': '\n', 'line': '\n', 'sect': '\n', 'page': '\n', 'row': '\n', 'tab': '\t', 'cell': '\t',
             'emdash': '—', 'endash': '–', 'lquote': '‘', 'rquote': '’', 'ldblquote': '“', 'rdblquote': '”', 'bullet': '•'}


def rtf_text(data):
    """RTF → 纯文本。中文 RTF 有两种写法：\\'c4\\'e3（按 \\ansicpg 指定的代码页，中文一般是 936 = GBK）和 \\u20320?（Unicode）。"""
    import codecs
    s = data.decode('latin-1')
    m = re.search(r'\\ansicpg(\d+)', s)
    enc = f'cp{m.group(1)}' if m else 'cp1252'
    try:
        codecs.lookup(enc)
    except LookupError:
        enc = 'cp1252'
    out, buf, stack = [], bytearray(), []
    ignorable, uc, skip = False, 1, 0

    def flush():
        if buf:
            out.append(buf.decode(enc, 'replace'))
            buf.clear()
    tok = re.compile(r"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|[\r\n]+|(.)", re.S)
    for word, arg, hexv, sym, brace, ch in tok.findall(s):
        if brace == '{':
            flush(); stack.append((ignorable, uc))
        elif brace == '}':
            flush(); ignorable, uc = stack.pop() if stack else (False, 1)
        elif hexv:
            if skip:
                skip -= 1
            elif not ignorable:
                buf.append(int(hexv, 16))
        elif sym:
            if sym == '*':
                ignorable = True
            elif not ignorable and sym in '\\{}~':
                flush(); out.append('\xa0' if sym == '~' else sym)
        elif word:
            if word in RTF_SKIP:
                ignorable = True
            elif ignorable:
                continue
            elif word == 'uc':
                uc = int(arg or 1)
            elif word == 'u':
                flush(); v = int(arg or 0); out.append(chr(v + 65536 if v < 0 else v)); skip = uc
            elif word in RTF_CHARS:
                flush(); out.append(RTF_CHARS[word])
        elif ch:
            if skip:
                skip -= 1
            elif not ignorable:
                flush(); out.append(ch)
    flush()
    return re.sub(r'\n{3,}', '\n\n', ''.join(out)).strip()


def pdf_text(f, pages=20):
    """先用 Python 库读（PyMuPDF 或 pypdf，各系统通用）；都没装时 macOS 用 Spotlight 的索引文字。"""
    try:
        import fitz
        with fitz.open(f) as doc:
            return '\n'.join(doc[i].get_text() for i in range(min(pages, len(doc))))
    except ImportError:
        pass
    try:
        from pypdf import PdfReader
        r = PdfReader(f)
        return '\n'.join((p.extract_text() or '') for p in r.pages[:pages])
    except ImportError:
        pass
    if shutil.which('mdls'):
        t = subprocess.run(['mdls', '-raw', '-name', 'kMDItemTextContent', f], capture_output=True, text=True,
                           encoding='utf-8', errors='replace').stdout
        return '' if t.strip() == '(null)' else t
    return '(读 PDF 需要 pypdf：python -m pip install pypdf)'


def doc_preview(f, n=1500):
    ext = os.path.splitext(f)[1].lower()
    mac_textutil = compat.IS_MAC and shutil.which('textutil')
    try:
        if ext in ('.md', '.txt', '.csv', '.html', '.htm'):
            txt = open(f, encoding='utf-8', errors='replace').read()
        elif ext == '.docx':
            txt = _zip_text(f, r'word/document\.xml', r'</w:p>')
        elif ext == '.pptx':
            txt = _zip_text(f, r'ppt/slides/slide\d+\.xml', r'</a:p>')
        elif ext == '.xlsx':
            txt = _zip_text(f, r'xl/sharedStrings\.xml', r'</si>')
        elif ext == '.rtf':
            txt = rtf_text(open(f, 'rb').read())
        elif ext == '.pdf':
            txt = pdf_text(f)
        elif ext in ('.doc', '.pages') and mac_textutil:
            txt = subprocess.run(['textutil', '-convert', 'txt', '-stdout', f], capture_output=True, text=True,
                                 encoding='utf-8', errors='replace').stdout
        elif ext in ('.doc', '.pages', '.ppt', '.xls', '.key', '.numbers'):
            txt = f'(这台电脑读不了 {ext} 的文字，入库没问题；要让 Claude 看内容，请另存为 .docx / .pptx / .xlsx 或 .pdf)'
        else:
            txt = ''
    except Exception as e:
        txt = f'(读取失败：{e})'
    return {'chars': len(txt), 'preview': txt[:n]}


# ---------------------------------------------------------------- 筛选

def skip_reason(p, names_in_dir):
    b = os.path.basename(p)
    stem, ext = os.path.splitext(b)
    low = ext.lower()
    if b.startswith('._'):
        return 'macOS 资源分叉文件（._ 开头）'
    if b.startswith('.'):
        return '隐藏文件'
    if low in JUNK_EXT or b.lower() in ('thumbs.db', 'desktop.ini'):
        return f'代理/附属文件（{ext}）'
    if stem.endswith('_thumb') and low in ('.jpg', '.jpeg', '.png'):
        return '微信视频封面缩略图（_thumb）'
    if low in ('.jpg', '.jpeg', '.png') and any(stem + v in names_in_dir for v in ('.mp4', '.MP4', '.mov', '.MOV')):
        return f'同名视频（{stem}.mp4）的封面图'
    if os.path.getsize(p) == 0:
        return '空文件'
    return None


def kind_of(p):
    e = os.path.splitext(p)[1].lower()
    return 'video' if e in VIDEO_EXT else 'image' if e in IMAGE_EXT else 'doc' if e in DOC_EXT else 'other'


def library_sizes():
    m = {}
    for base in (LIB, KB):
        for dp, dns, fns in os.walk(base):
            dns[:] = [d for d in dns if not d.startswith('.')]
            for fn in fns:
                if fn.startswith('.'):
                    continue
                p = os.path.join(dp, fn)
                m.setdefault(os.path.getsize(p), []).append(p)
    return m


# ---------------------------------------------------------------- stage

def cmd_stage(args):
    need_lib()
    name, asr_on = 'batch', True
    if '--name' in args:
        i = args.index('--name'); name = args[i + 1]; del args[i:i + 2]
    if '--no-asr' in args:
        args.remove('--no-asr'); asr_on = False
    if not args:
        die('没给要入库的文件或文件夹')
    files, pruned = [], []
    for a in args:
        a = os.path.abspath(os.path.expanduser(a))
        if os.path.isdir(a):
            for dp, dns, fns in os.walk(a):
                keep = []
                for d in sorted(d for d in dns if not d.startswith('.')):
                    if os.path.realpath(os.path.join(dp, d)) == os.path.realpath(ROOT):   # 素材库就在要整理的文件夹里：跳过它
                        pruned.append(os.path.join(dp, d))
                    else:
                        keep.append(d)
                dns[:] = keep
                files += [(os.path.join(dp, f), set(fns)) for f in sorted(fns)]
        elif os.path.isfile(a):
            files.append((a, set(os.listdir(os.path.dirname(a)))))
        else:
            die(f'找不到：{a}')
    if any(inside(f, ROOT) for f, _ in files):
        die('要入库的文件已经在素材库所在文件夹里了，不要从库内再入库')
    for p in pruned:
        print(f'跳过素材库自己的文件夹：{p}', file=sys.stderr)
    batch = os.path.join(STAGE, f"{stamp()}_{re.sub(r'[^0-9A-Za-z一-龥_-]+', '_', name)}")
    for sub in ('files', 'strips', 'sheets', 'analysis'):
        os.makedirs(os.path.join(batch, sub))
    sizes = library_sizes()
    seen = {}
    items = []
    for n, (src, names) in enumerate(files, 1):
        it = {'n': n, 'src': src, 'name': os.path.basename(src), 'size': os.path.getsize(src), 'kind': kind_of(src)}
        items.append(it)
        r = skip_reason(src, names)
        if r:
            it.update(status='skip', reason=r)
            continue
        h = sha256(src)
        it['sha256'] = h
        dup = next((p for p in sizes.get(it['size'], []) if sha256(p) == h), None)
        if dup:
            it.update(status='dup', reason=f'与库内文件完全相同：{compat.posix(os.path.relpath(dup, ROOT))}')
            continue
        if h in seen:
            it.update(status='dup', reason=f'与本批第 {seen[h]} 个文件完全相同')
            continue
        seen[h] = n
        staged = os.path.join(batch, 'files', f'{n:03d}_{it["name"]}')
        shutil.copy2(src, staged)
        if not filecmp.cmp(src, staged, shallow=False):
            die(f'复制校验失败：{src}')
        it.update(status='new', staged=compat.posix(os.path.relpath(staged, batch)))
        tag = f'{n:03d}'
        try:
            if it['kind'] == 'video':
                pr = probe(staged)
                if not pr:
                    it.update(status='skip', reason='没有视频流，无法读取')
                    continue
                it['probe'] = pr
                it['strip'] = f'strips/{tag}.jpg'
                it['sample_times'] = video_strip(staged, tag, pr['duration'], pr['width'], pr['height'], os.path.join(batch, it['strip']))
                it['sheet'] = f'sheets/{tag}.jpg'
                video_sheet(staged, pr['duration'], pr['width'], pr['height'], os.path.join(batch, it['sheet']))
                it['motion'], it['brightness'], it['audio_mean_db'], it['audio_max_db'] = video_stats(staged, pr['duration'], pr['has_audio'])
                if asr_on and pr['has_audio'] and (-99 if it['audio_max_db'] is None else it['audio_max_db']) > -45:   # 0.0 dB（削顶）也要转写
                    tr = asr(staged)
                    json.dump(tr, open(os.path.join(batch, 'analysis', f'{tag}.asr.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
                    it['asr'] = f'analysis/{tag}.asr.json'
                    it['asr_lines'] = len(tr['segments'])
            elif it['kind'] == 'image':
                it['strip'] = f'strips/{tag}.jpg'
                it['image'] = image_info(staged, os.path.join(batch, it['strip']))
            elif it['kind'] == 'doc':
                it['doc'] = doc_preview(staged)
        except Exception as e:
            it['analysis_error'] = repr(e)
        print(f"[{n}/{len(files)}] {it['name']}  {it['kind']}", file=sys.stderr)
    manifest = {'batch': os.path.basename(batch), 'created': datetime.datetime.now().isoformat(timespec='seconds'),
                'sources': [os.path.abspath(os.path.expanduser(a)) for a in args], 'items': items}
    save_json(os.path.join(batch, 'manifest.json'), manifest)
    save_json(os.path.join(batch, 'annotations.json'), annotation_template(items))
    report_stage(batch, items)


def default_id(it, folder, file):
    stem = os.path.splitext(file)[0]
    if it['kind'] == 'image':
        m = re.match(r'(\d+)_', folder or '')
        return f"img_{m.group(1) if m else 'xx'}_{stem}"
    return re.sub(r'\s+', '_', stem)


def short_src(p):
    return p.replace(os.path.expanduser('~') + '/', '~/')


def annotation_template(items):
    out = {'batch_note': {'source': '素材从哪来（写进 clips.json 的 sources 和入库记录，例如“~/某文件夹（某某项目），2026-10-28 并入”）',
                          'header_bullet': '（可选）素材备注开头“素材库包含以下几部分”里新增的一条，不需要就删掉这个键',
                          'sections': []},
           'items': []}
    for it in items:
        if it['status'] != 'new':
            continue
        a = {'n': it['n'], 'name': it['name'], 'action': 'add', 'folder': '', 'file': it['name']}
        if it['kind'] == 'video':
            a.update(title='', scene='', description='', subjects=[], shot_size='', camera_move='', people='', segments=[],
                     best_range=[0, it['probe']['duration']], use_for=[], quality=0, issues=list(auto_video_flags(it)), keywords=[],
                     products=[], speech='', source=short_src(it['src']))
        elif it['kind'] == 'image':
            a.update(title='', scene='', description='', background='', products=[], use_for=[], keywords=[], quality=0,
                     issues=list(it.get('image', {}).get('auto_flags', [])), source=short_src(it['src']))
        elif it['kind'] == 'doc':
            a.update(action='doc', topic='', note='')
        else:
            a.update(action='ask', note='不认识的文件类型，问用户')
        out['items'].append(a)
    return out


def auto_video_flags(it):
    p = it['probe']
    if max(p['width'], p['height']) < 1920:
        yield f"分辨率较低（{p['width']}×{p['height']}），适合小窗或快切"
    if p['codec'] in ('hevc', 'h265'):
        yield f"HEVC 编码{' 10bit' if '10' in (p.get('pix_fmt') or '') else ''}，部分软件需转码"
    if not p['has_audio']:
        yield '没有音轨，需另配音乐或旁白'
    if p.get('location'):
        yield f"文件里带 GPS 位置（{p['location']}），公开发布前注意"


def report_stage(batch, items):
    c = {}
    for it in items:
        c[(it['status'], it['kind'])] = c.get((it['status'], it['kind']), 0) + 1
    print(f'\n暂存批次：{batch}')
    print('新素材：' + ('、'.join(f'{k} {v}' for (s, k), v in c.items() if s == 'new') or '无'))
    for it in items:
        if it['status'] != 'new':
            print(f"  [{'跳过' if it['status'] == 'skip' else '重复'}] {it['name']}：{it['reason']}")
    for it in items:
        if it['status'] == 'new':
            extra = ''
            if it['kind'] == 'video' and 'probe' in it:
                p = it['probe']
                extra = f"{p['duration']}s {p['width']}x{p['height']} {p['fps']}fps {p['codec']} 音频{'有' if p['has_audio'] else '无'} max {it.get('audio_max_db')}dB motion {it.get('motion')}"
                if 'asr_lines' in it:
                    extra += f" 转写 {it['asr_lines']} 句"
                extra += f"  条:{it['strip']} 表:{it['sheet']}"
            elif it['kind'] == 'image' and 'image' in it:
                im = it['image']
                extra = f"{im['width']}x{im['height']} {im['color_mode']} 透明:{im['alpha']}  图:{it['strip']}  {'；'.join(im['auto_flags'])}"
            elif it['kind'] == 'doc':
                extra = f"{it['doc']['chars']} 字"
            if it.get('analysis_error'):
                extra += f"  分析出错：{it['analysis_error']}"
            print(f"  #{it['n']} {it['kind']} {it['name']}  {extra}")
    print(f'\n下一步：看 strips/ sheets/ 和 analysis/，填写 {batch}/annotations.json，然后 commit')


# ---------------------------------------------------------------- commit

REQ = {'video': ['title', 'scene', 'description', 'shot_size', 'camera_move', 'people', 'best_range', 'use_for', 'quality', 'keywords'],
       'image': ['title', 'scene', 'description', 'background', 'use_for', 'quality', 'keywords']}


def validate(man, ann, idx):
    errs, warns = [], []
    by_n = {it['n']: it for it in man['items']}
    have_ids = {c['id'] for c in idx['clips']}
    have_paths = {c['path'] for c in idx['clips']}
    used = {k: {v for c in idx['clips'] for v in (c.get(k) if isinstance(c.get(k), list) else [c.get(k)]) if v}
            for k in ('scene', 'products', 'use_for', 'shot_size', 'people', 'background')}
    new_ids, new_paths = set(), set()
    done = {a['n'] for a in ann['items']}
    for it in man['items']:
        if it['status'] == 'new' and it['n'] not in done:
            errs.append(f"#{it['n']} {it['name']} 没有出现在 annotations.json 里（不收就写 action: skip 并给 reason）")
    for a in ann['items']:
        it = by_n.get(a['n'])
        if not it or it['status'] != 'new':
            errs.append(f"#{a['n']} 不是本批的新文件"); continue
        act = a.get('action')
        if act in ('skip',):
            if not a.get('reason'):
                errs.append(f"#{a['n']} skip 需要写 reason")
            continue
        if act == 'ask':
            errs.append(f"#{a['n']} {it['name']} 还标着 ask：先问用户，再改成 add / doc / skip"); continue
        if act == 'doc':
            if not a.get('topic'):
                errs.append(f"#{a['n']} 文档需要 topic（知识库下的主题文件夹名）")
            continue
        if act not in ('add', 'replace'):
            errs.append(f"#{a['n']} action 只能是 add / replace / doc / skip"); continue
        k = it['kind']
        if k not in REQ:
            errs.append(f"#{a['n']} {it['name']} 类型 {k} 不能进素材库（文档请用 action: doc）"); continue
        folder = a.get('folder', '').strip('/')
        if not re.match(r'^\d{2}_[^/]+(/[^/]+)*$', folder):
            errs.append(f"#{a['n']} folder 要写成“编号_名称[/子文件夹]”，例如 03_客户现场")
        if not a.get('file') or '/' in a['file'] or os.path.splitext(a['file'])[1].lower() != os.path.splitext(it['name'])[1].lower():
            errs.append(f"#{a['n']} file 必须是文件名且扩展名和原文件一致（{os.path.splitext(it['name'])[1]}）")
        a['folder'] = folder
        a.setdefault('id', default_id(it, folder, a['file']))
        path = f"{folder}/{a['file']}"
        if a['id'] in new_ids or path in new_paths:
            errs.append(f"#{a['n']} id 或路径与本批另一条重复：{a['id']} / {path}")
        new_ids.add(a['id']); new_paths.add(path)
        if act == 'add':
            if a['id'] in have_ids:
                errs.append(f"#{a['n']} id 已存在：{a['id']}（换个 id；要替换库内旧素材请先问用户，再用 action: replace）")
            if path in have_paths or os.path.exists(os.path.join(LIB, path)):
                errs.append(f"#{a['n']} 库里已有同名文件：{path}（改 file；要替换请先问用户，再用 action: replace）")
        else:
            if a['id'] not in have_ids:
                errs.append(f"#{a['n']} replace 的 id 在库里不存在：{a['id']}")
            if not a.get('confirmed_by_user'):
                errs.append(f"#{a['n']} replace 会覆盖库内素材，必须先问用户，确认后加 \"confirmed_by_user\": true")
        for f in REQ[k]:
            if a.get(f) in (None, '', [], 0):
                errs.append(f"#{a['n']} {it['name']} 缺字段 {f}")
        if not 1 <= int(a.get('quality') or 0) <= 5:
            errs.append(f"#{a['n']} quality 要 1–5")
        if k == 'video':
            d = it['probe']['duration']
            br = a.get('best_range') or [0, 0]
            if not (0 <= br[0] < br[1] <= d + 0.05):
                errs.append(f"#{a['n']} best_range {br} 超出 0–{d}s")
            for s in a.get('segments', []):
                if not ({'start', 'end', 'note'} <= set(s)) or not (0 <= s['start'] < s['end'] <= d + 0.05):
                    errs.append(f"#{a['n']} 分段格式或时间不对：{s}")
        for key in ('scene', 'products', 'use_for', 'shot_size', 'people', 'background'):
            vals = a.get(key) if isinstance(a.get(key), list) else [a.get(key)]
            for v in vals:
                if v and v not in used[key]:
                    warns.append(f"#{a['n']} {key} 用了库里没有的新取值“{v}”（确认不是已有取值的近义词）")
        if not folder.split('/')[0] in {c['path'].split('/')[0] for c in idx['clips']}:
            warns.append(f"#{a['n']} 新建文件夹 {folder.split('/')[0]}")
    return errs, warns


def build_entry(it, a, batch):
    k = it['kind']
    path = f"{a['folder']}/{a['file']}"
    if k == 'video':
        p = it['probe']
        rec = a.get('recorded', p.get('creation_time_utc'))
        if rec and rec.endswith('.000000Z'):
            rec = rec[:-8] + 'Z'
        e = {'id': a['id'], 'file': a['file'], 'path': path, 'duration': p['duration'], 'width': p['width'], 'height': p['height'],
             'fps': p['fps'], 'recorded': rec, 'motion': it['motion'], 'brightness': it['brightness'],
             'audio_max_db': it['audio_max_db'], 'strip': f"strips/{a['id']}.jpg"}
        for f in ('title', 'scene', 'description', 'subjects', 'shot_size', 'camera_move', 'people', 'segments', 'best_range',
                  'use_for', 'quality', 'issues', 'keywords', 'products'):
            e[f] = a.get(f, [] if f in ('subjects', 'segments', 'issues', 'keywords', 'products') else '')
        for f in ('speech', 'recorded_note'):
            if a.get(f):
                e[f] = a[f]
        tr = a.get('transcript')
        if tr is None and it.get('asr'):
            tr = json.load(open(os.path.join(batch, it['asr']), encoding='utf-8'))['segments']
        if a.get('speech') or tr:
            e['transcript'] = f"notes/{a['id']}.json"
        if a.get('source'):
            e['source'] = a['source']
        e['kind'] = 'video'
        return e, tr or []
    im = it['image']
    e = {'id': a['id'], 'kind': 'image', 'file': a['file'], 'path': path, 'width': im['width'], 'height': im['height'],
         'format': im['format'], 'color_mode': im['color_mode'], 'alpha': im['alpha'], 'background': a['background'],
         'strip': f"strips/{a['id']}.jpg"}
    if im.get('content_bbox'):
        e['content_bbox'] = im['content_bbox']
    for f in ('title', 'scene', 'description', 'products', 'use_for', 'keywords', 'quality', 'issues'):
        e[f] = a.get(f, [] if f in ('products', 'use_for', 'keywords', 'issues') else '')
    if a.get('source'):
        e['source'] = a['source']
    return e, None


def backup():
    os.makedirs(BACKUP, exist_ok=True)
    s = stamp()
    for p, n in ((CLIPS, f'clips.{s}.json'), (NOTES_MD, f'素材备注.{s}.md'), (TEMPLATE, f'素材备注模板.{s}.md')):
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(BACKUP, n))
    return s


def add_sections(tpl, sections):
    """把新文件夹的小节写进模板。视频小节插在“## 图片素材”前面，图片小节放最后（“{{其余}}”之前）。"""
    lines = tpl.rstrip('\n').split('\n')
    for s in sections:
        f = s['folder'].strip('/')
        if covered_in(tpl, f, s.get('kind', 'video')):
            continue
        if s.get('kind') == 'video':
            heading = s.get('heading') or f"## {f.split('_', 1)[-1]}"
            block = [heading, ''] + ([s['intro'], ''] if s.get('intro') else []) + \
                    [f'{{{{视频表 文件夹={f}}}}}', '', f'{{{{片段详情 文件夹={f} 问题=注意行}}}}', '']
            at = next((i for i, ln in enumerate(lines) if ln.startswith('## 图片素材')), len(lines))
        else:
            heading = s.get('heading') or f"### `{f}/`（{{{{数量 文件夹={f} 类型=image}}}}）"
            block = [heading, ''] + ([s['intro'], ''] if s.get('intro') else []) + [f'{{{{图片表 文件夹={f}}}}}', '']
            at = next((i for i, ln in enumerate(lines) if ln.strip() == '{{其余}}'), len(lines))
            if at == len(lines):
                block = [''] + block[:-1]
        lines[at:at] = block
    return '\n'.join(lines) + '\n'


def add_header_bullet(tpl, bullet):
    lines = tpl.split('\n')
    idx = [i for i, ln in enumerate(lines[:40]) if ln.startswith('> - ')]
    if not idx or not bullet:
        return tpl
    last = idx[-1]
    if lines[last].endswith('。'):
        lines[last] = lines[last][:-1] + '；'
    b = bullet if bullet.startswith('> - ') else '> - ' + bullet
    lines.insert(last + 1, b if b.endswith(('。', '；')) else b + '。')
    return '\n'.join(lines)


def update_registry(idx):
    reg = os.path.expanduser(REGISTRY)
    if not reg or not os.path.isfile(reg):
        return None
    d = json.load(open(reg, encoding='utf-8'))
    nv = sum(1 for c in idx['clips'] if c.get('kind', 'video') == 'video')
    ni = sum(1 for c in idx['clips'] if c.get('kind') == 'image')
    hit = False
    for lb in d.get('libraries', []):
        if os.path.realpath(lb.get('index', '')) == os.path.realpath(CLIPS):
            note = lb.get('note', '')
            note = re.sub(r'视频 \d+ 条', f'视频 {nv} 条', note)
            note = re.sub(r'图片 \d+ 张', f'图片 {ni} 张', note)
            lb['note'] = note
            hit = True
    if hit:
        save_json(reg, d)
    return hit


def append_log(man, ann, added, docs, skipped, s):
    new = not os.path.exists(LOG)
    with open(LOG, 'a', encoding='utf-8') as f:
        if new:
            f.write('# 入库记录\n\n> 每次入库追加一节（asset-intake 自动写）。备份在 `备份/`，文件名带同一时间戳。\n')
        f.write(f"\n## {datetime.datetime.now():%Y-%m-%d %H:%M} · {man['batch']}\n\n")
        f.write(f"- 来源：{ann.get('batch_note', {}).get('source') or '、'.join(man['sources'])}\n")
        f.write(f"- 原始路径：{'；'.join(man['sources'])}（复制入库，原文件保留）\n")
        by = {}
        for e in added:
            by.setdefault(os.path.dirname(e['path']), []).append(e)
        for fo, es in sorted(by.items()):
            f.write(f"- 收入 `{fo}/`：{len(es)} {'张' if es[0].get('kind') == 'image' else '条'} —— " +
                    '；'.join(f"{os.path.basename(e['path'])}（{e['title']}）" for e in es) + '\n')
        for d in docs:
            f.write(f"- 收入知识库 `{d}`\n")
        for name, why in skipped:
            f.write(f"- 未收：{name} —— {why}\n")
        f.write(f"- 备份时间戳：{s}\n")


def cmd_commit(args):
    need_lib()
    dry = '--dry-run' in args
    args = [a for a in args if a != '--dry-run']
    if not args:
        die('要给暂存批次目录')
    batch = os.path.abspath(args[0])
    man = json.load(open(os.path.join(batch, 'manifest.json'), encoding='utf-8'))
    ann = json.load(open(os.path.join(batch, 'annotations.json'), encoding='utf-8'))
    idx = load_index()
    errs, warns = validate(man, ann, idx)
    for w in warns:
        print('提醒：' + w)
    if errs:
        print('\n'.join('问题：' + e for e in errs))
        die(f'annotations.json 有 {len(errs)} 处要改，没有写入任何东西')
    by_n = {it['n']: it for it in man['items']}
    plan = [(by_n[a['n']], a) for a in ann['items'] if a['action'] in ('add', 'replace')]
    docs = [(by_n[a['n']], a) for a in ann['items'] if a['action'] == 'doc']
    if dry:
        for it, a in plan:
            print(f"{a['action']}  #{it['n']} {it['name']} → 素材库/{a['folder']}/{a['file']}  id={a['id']}")
        for it, a in docs:
            print(f"doc  #{it['n']} {it['name']} → 知识库/{a['topic']}/{a.get('file') or it['name']}")
        print('（dry-run，没有写入）')
        return
    s = backup()
    added = []
    for it, a in plan:
        e, tr = build_entry(it, a, batch)
        src = os.path.join(batch, it['staged'])
        dst = os.path.join(LIB, e['path'])
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if a['action'] == 'replace':
            old = next(c for c in idx['clips'] if c['id'] == a['id'])
            oldp = os.path.join(LIB, old['path'])
            if os.path.exists(oldp):
                os.makedirs(os.path.join(BACKUP, f'被替换_{s}'), exist_ok=True)
                shutil.move(oldp, os.path.join(BACKUP, f'被替换_{s}', os.path.basename(oldp)))
            idx['clips'] = [c for c in idx['clips'] if c['id'] != a['id']]
        shutil.move(src, dst)
        if it.get('sha256') and sha256(dst) != it['sha256']:
            die(f'移入后校验失败：{dst}')
        if it['kind'] == 'video':
            relabel = a['id']
            video_strip(dst, relabel, e['duration'], e['width'], e['height'], os.path.join(IDX, e['strip']))
            meta = {'file': e['file'], 'duration': e['duration'], 'w': e['width'], 'h': e['height'], 'fps': e['fps'],
                    'codec': it['probe']['codec'], 'pix_fmt': it['probe'].get('pix_fmt'), 'motion': e['motion'],
                    'brightness': e['brightness'], 'audio_mean_db': it.get('audio_mean_db'), 'audio_max_db': e['audio_max_db'],
                    'sample_times': it.get('sample_times'), 'recorded': e.get('recorded'), 'camera': it['probe'].get('camera'),
                    'creation_time_utc': it['probe'].get('creation_time_utc'), 'location': it['probe'].get('location'),
                    'source_file': it['src'], 'sha256': it.get('sha256'), 'intake_batch': man['batch']}
            save_json(os.path.join(IDX, 'meta', f"{e['id']}.json"), meta)
            note = {k: e.get(k) for k in ('file', 'title', 'scene', 'description', 'subjects', 'shot_size', 'camera_move', 'people',
                                          'segments', 'best_range', 'use_for', 'quality', 'issues', 'keywords', 'products')}
            note['transcript'] = tr
            asr_note = json.load(open(os.path.join(batch, it['asr']), encoding='utf-8'))['note'] if it.get('asr') else '未转写（无音轨或音量很低）'
            note['transcript_note'] = a.get('transcript_note') or (asr_note if tr else '无可转写的人声')
            save_json(os.path.join(IDX, 'notes', f"{e['id']}.json"), note)
        else:
            shutil.move(os.path.join(batch, it['strip']), os.path.join(IDX, e['strip']))
        added.append(e)
    doc_paths = []
    for it, a in docs:
        dst = os.path.join(KB, a['topic'], a.get('file') or it['name'])
        if os.path.exists(dst):
            die(f'知识库里已有同名文件：{dst}')
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(os.path.join(batch, it['staged']), dst)
        doc_paths.append(compat.posix(os.path.relpath(dst, KB)))
    vids = [c for c in idx['clips'] if c.get('kind', 'video') == 'video'] + [e for e in added if e.get('kind') == 'video']
    imgs = [c for c in idx['clips'] if c.get('kind') == 'image'] + [e for e in added if e.get('kind') == 'image']
    idx['clips'] = vids + imgs
    idx['count'] = {'video': len(vids), 'image': len(imgs), 'total': len(vids) + len(imgs)}
    src_note = ann.get('batch_note', {}).get('source', '')
    if src_note and not src_note.startswith('素材从哪来'):
        for kind in ('video', 'image'):
            if any(e.get('kind') == kind for e in added):
                idx.setdefault('sources', {})[kind] = (idx['sources'].get(kind, '') + '；' + src_note).lstrip('；')
    save_json(CLIPS, idx)
    tpl = open(TEMPLATE, encoding='utf-8').read()
    sections = list(ann.get('batch_note', {}).get('sections', []))
    for s_ in sections:
        s_.setdefault('kind', next((e.get('kind', 'video') for e in added if e['path'].startswith(s_['folder'].strip('/') + '/')), 'video'))
    # 按（文件夹, 类型）补小节：同一个文件夹里视频和图片都有时，两种各要一节，否则其中一种会漏进“未写进模板”
    known = {(s_['folder'].strip('/'), s_['kind']) for s_ in sections}
    for e in added:
        f, k = os.path.dirname(e['path']), e.get('kind', 'video')
        if (f, k) not in known and not covered_in(tpl, f, k):
            sections.append({'folder': f, 'kind': k})
            known.add((f, k))
    tpl = add_sections(tpl, sections)
    hb = ann.get('batch_note', {}).get('header_bullet')
    if hb and not hb.startswith('（可选）'):
        tpl = add_header_bullet(tpl, hb)
    open(TEMPLATE, 'w', encoding='utf-8').write(tpl)
    text, rest = notes_mod.render(IDX, TEMPLATE)
    open(NOTES_MD, 'w', encoding='utf-8').write(text + ('' if text.endswith('\n') else '\n'))
    skipped = [(it['name'], it['reason']) for it in man['items'] if it['status'] in ('skip', 'dup')] + \
              [(by_n[a['n']]['name'], a.get('reason', '')) for a in ann['items'] if a['action'] == 'skip']
    append_log(man, ann, added, doc_paths, skipped, s)
    reg = update_registry(idx)
    remove_batch(batch)
    print(f"已入库：{len(added)} 条素材，{len(doc_paths)} 份文档；现有 视频 {idx['count']['video']} / 图片 {idx['count']['image']}；备份 {s}")
    if reg is False:
        print('提醒：素材库登记表里没找到这个索引，没有更新登记说明')
    if doc_paths:
        print('提醒：知识库/README.md 的目录和“不一致”表要手动补上新文档')
    check(quiet=True)


def covered_in(tpl, folder, kind):
    """模板里是否已有指令会渲染这个文件夹的素材（视频看 片段详情，图片看 图片表）。"""
    d = '片段详情' if kind == 'video' else '图片表'
    for args in re.findall(r'\{\{' + d + r'([^}]*)\}\}', tpl):
        m = re.search(r'文件夹=(\S+)', args)
        if m and (folder == m.group(1).strip('/') or folder.startswith(m.group(1).strip('/') + '/')):
            return True
        m = re.search(r'范围=(\d+)-?(\d*)', args)
        n = re.match(r'(\d+)_', folder)
        if m and n and int(m.group(1)) <= int(n.group(1)) <= int(m.group(2) or m.group(1)):
            return True
    return False


# ---------------------------------------------------------------- render / check / info

def cmd_render(args):
    need_lib()
    text, rest = notes_mod.render(IDX, TEMPLATE)
    text = text + ('' if text.endswith('\n') else '\n')
    cur = open(NOTES_MD, encoding='utf-8').read() if os.path.exists(NOTES_MD) else ''
    if '--check' in args:
        print('一致' if cur == text else '不一致（运行 render-notes 重新生成）')
        return
    if cur != text:
        backup()
        open(NOTES_MD, 'w', encoding='utf-8').write(text)
        print('已重新生成 素材备注.md')
    else:
        print('素材备注.md 已是最新')
    if rest:
        print(f'提醒：{len(rest)} 条素材没写进模板，已自动补在文末：{rest[:5]}…')


def check(quiet=False):
    idx = load_index()
    clips = idx['clips']
    probs = []
    ids = [c['id'] for c in clips]
    dupe = {i for i in ids if ids.count(i) > 1}
    if dupe:
        probs.append(f'id 重复：{sorted(dupe)}')
    paths = {c['path'] for c in clips}
    for c in clips:
        if not os.path.exists(os.path.join(LIB, c['path'])):
            probs.append(f"文件缺失：{c['path']}")
        if c.get('strip') and not os.path.exists(os.path.join(IDX, c['strip'])):
            probs.append(f"缩略图缺失：{c['strip']}")
        if c.get('transcript') and not os.path.exists(os.path.join(IDX, c['transcript'])):
            probs.append(f"文字稿缺失：{c['transcript']}")
    kinds = [c.get('kind', 'video') for c in clips]
    cnt = {'video': kinds.count('video'), 'image': kinds.count('image'), 'total': len(clips)}
    if idx.get('count') != cnt:
        probs.append(f"count 不对：写的是 {idx.get('count')}，实际 {cnt}")
    if kinds != sorted(kinds, key=lambda k: k != 'video'):
        probs.append('视频条目没有全部排在图片前面')
    for dp, dns, fns in os.walk(LIB):
        dns[:] = [d for d in dns if not d.startswith('.')]
        for fn in fns:
            if fn.startswith('.') or (dp == LIB and fn == '素材备注.md'):
                continue
            rel = compat.posix(os.path.relpath(os.path.join(dp, fn), LIB))
            if rel not in paths:
                probs.append(f'库里有文件但没登记：{rel}')
    if os.path.isdir(STAGE) and os.listdir(STAGE):
        probs.append(f"暂存区还有没处理完的批次：{', '.join(os.listdir(STAGE))}")
    text, rest = notes_mod.render(IDX, TEMPLATE)
    if rest:
        probs.append(f'{len(rest)} 条素材没写进素材备注模板（自动补在文末）')
    cur = open(NOTES_MD, encoding='utf-8').read() if os.path.exists(NOTES_MD) else ''
    if cur != text + ('' if text.endswith('\n') else '\n'):
        probs.append('素材备注.md 和 clips.json 不同步（运行 render-notes）')
    if probs:
        print('自检发现问题：\n  ' + '\n  '.join(probs))
    elif not quiet:
        print(f"自检通过：视频 {cnt['video']}，图片 {cnt['image']}，共 {cnt['total']}")
    else:
        print('自检通过')
    return probs


def cmd_info(args):
    need_lib()
    idx = load_index()
    clips = idx['clips']
    print(f'素材库：{ROOT}')
    print(f"现有：{idx.get('count')}")
    fs = {}
    for c in clips:
        fs.setdefault(os.path.dirname(c['path']), []).append(c)
    print('文件夹：')
    for f in sorted(fs):
        print(f"  {f}/  {len(fs[f])} {'张' if fs[f][0].get('kind') == 'image' else '条'}")
    for k in ('scene', 'products', 'use_for', 'shot_size', 'camera_move', 'people', 'background'):
        vals = {}
        for c in clips:
            for v in (c.get(k) if isinstance(c.get(k), list) else [c.get(k)]):
                if v:
                    vals[v] = vals.get(v, 0) + 1
        print(f"{k}：" + '、'.join(f'{v}({n})' for v, n in sorted(vals.items(), key=lambda x: -x[1])))
    if os.path.isdir(KB):
        print('知识库主题：' + '、'.join(sorted(d for d in os.listdir(KB) if os.path.isdir(os.path.join(KB, d)) and not d.startswith('.'))))
    if os.path.isdir(STAGE) and os.listdir(STAGE):
        print(f"暂存区未完成批次：{os.listdir(STAGE)}")


def remove_batch(b):
    """删暂存批次。外置盘（exFAT）上的 ._ 伴生文件会随主文件一起消失，rmtree 碰到时忽略。"""
    def onerror(func, path, exc):
        if not issubclass(exc[0], FileNotFoundError):
            raise exc[1]
    shutil.rmtree(b, onerror=onerror)
    side = os.path.join(os.path.dirname(b), '._' + os.path.basename(b))
    if os.path.exists(side):
        os.remove(side)
    if os.path.isdir(STAGE) and not [f for f in os.listdir(STAGE) if not f.startswith('._')]:
        shutil.rmtree(STAGE, onerror=onerror)


def cmd_discard(args):
    if not args:
        die('要给暂存批次目录')
    b = os.path.abspath(args[0])
    if os.path.dirname(b) != os.path.abspath(STAGE):
        die('只能删 素材索引/_暂存/ 下的批次')
    remove_batch(b)
    print(f'已删除暂存批次 {os.path.basename(b)}（只是暂存副本，原文件没动）')


def cmd_init(args):
    """新建空素材库：建文件夹，从 ../templates/ 复制模板，写空的 clips.json，生成 素材备注.md，登记到 shortvideo-toolkit。不覆盖已有文件。"""
    name = os.path.basename(ROOT.rstrip('/')) or '公共素材库'
    if '--name' in args:
        name = args[args.index('--name') + 1]
    made = []
    for d in (LIB, IDX, KB, *(os.path.join(IDX, s) for s in ('strips', 'meta', 'notes', '备份'))):
        if not os.path.isdir(d):
            os.makedirs(d)
            made.append(os.path.relpath(d, ROOT) + '/')
    if not os.path.exists(CLIPS):
        save_json(CLIPS, {'_说明': '素材索引（asset-intake 维护，不要手改）。字段见 ../素材库/素材备注.md 的“字段说明”和 入库规范.md。',
                          'name': name, 'clips': [], 'count': {'video': 0, 'image': 0, 'total': 0}, 'sources': {}})
        made.append(os.path.relpath(CLIPS, ROOT))
    for src, dst in (('入库规范.md', os.path.join(IDX, '入库规范.md')), ('素材备注模板.md', TEMPLATE),
                     ('知识库README.md', os.path.join(KB, 'README.md'))):
        if not os.path.exists(dst):
            txt = open(os.path.join(TEMPLATES, src), encoding='utf-8').read().replace('{{素材库名称}}', name)
            open(dst, 'w', encoding='utf-8').write(txt)
            made.append(os.path.relpath(dst, ROOT))
    if not os.path.exists(NOTES_MD):
        text, _ = notes_mod.render(IDX, TEMPLATE)
        open(NOTES_MD, 'w', encoding='utf-8').write(text + ('' if text.endswith('\n') else '\n'))
        made.append(os.path.relpath(NOTES_MD, ROOT))
    print(f'素材库：{ROOT}')
    print('新建：' + ('、'.join(made) if made else '无（都已存在，没有改动）'))
    reg = register_library(name)
    if reg:
        print(f'已登记到 {reg}')
    check()


def register_library(name):
    """把本素材库写进 shortvideo-toolkit 的 libraries.json（已登记就跳过）。登记表不存在时新建。"""
    reg = os.path.expanduser(REGISTRY)
    if not reg:
        print('提醒：config.json 里没有 registry，素材库没有登记到 shortvideo-toolkit')
        return None
    d = json.load(open(reg, encoding='utf-8')) if os.path.isfile(reg) else \
        {'_说明': '公共素材库登记表，格式见同目录 README.md。', 'libraries': []}
    if any(os.path.realpath(lb.get('index', '')) == os.path.realpath(CLIPS) for lb in d.get('libraries', [])):
        return None
    d.setdefault('libraries', []).append({'name': name, 'root': LIB, 'index': CLIPS, 'notes': NOTES_MD, 'knowledge': KB,
                                          'note': '视频 0 条 + 图片 0 张（入库后自动更新数量）'})
    os.makedirs(os.path.dirname(reg), exist_ok=True)
    save_json(reg, d)
    return reg


def cmd_sfx_scan(args):
    import sfxscan
    sfxscan.main(args)


def main():
    a = sys.argv[1:]
    if not a:
        print(__doc__); return
    cmd = a.pop(0)
    {'init': cmd_init, 'stage': cmd_stage, 'commit': cmd_commit, 'render-notes': cmd_render, 'check': lambda x: check(),
     'info': cmd_info, 'discard': cmd_discard, 'sfx-scan': cmd_sfx_scan}.get(cmd, lambda x: print(__doc__))(a)


if __name__ == '__main__':
    main()
