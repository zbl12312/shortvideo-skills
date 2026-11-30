"""配置向导：一步步设置 项目文件夹、素材库、品牌要求（brand.md）、音效库。第一次安装时 install.sh 会自动运行，以后随时可以重新运行。

用法（Windows 上把 python3 换成 python）：
  python3 configure.py                    交互式向导（四步，中途 Ctrl+C 退出什么都不会改）
  python3 configure.py --only 品牌        只重新配置某一项：文件夹 / 品牌 / 音效
  python3 configure.py --status           只看当前配置情况

不提问的用法（install.sh -y 和 Claude 在对话里帮用户配置时用）：
  python3 configure.py -y [--projects 目录] [--library 目录] [--library-name 名称]
                          [--brand-json 答案.json] [--no-brand]
                          [--sfx 音效文件夹 ...] [--sfx-license 可商用|待确认] [--sfx-scan]
  --brand-json 的格式（只有 name 必填）：
    {"name": "品牌名", "intro": "一句话介绍", "slogan": "口号", "logo": "logo 文件路径", "logo_dark": "深色背景用的 logo",
     "logo_places": ["标题卡", "封面", "片尾", "角标"], "platforms": ["抖音", "视频号", "小红书", "快手"],
     "tags": "#话题1 #话题2", "copy_notes": "文案注意事项", "confirm": ["发前确认项", ...], "deliverables": ["另加的交付物", ...]}
    logo 会复制到 ../brand/，brand.md 写在 ../brand.md（旧的先备份），答案存进 ../brand/answers.json（下次修改时当默认值）。

写到哪里（都是本机文件，不进 git）：
  ../config.json                        项目文件夹（projects）
  ../library/libraries.json             素材库登记表（由 asset-intake 的 init / sfx-scan 登记）
  ../brand.md、../brand/                品牌要求和 logo
  ../../asset-intake/config.json        素材库位置（library）、登记表位置、音效库（sfx）
"""
import datetime, json, os, re, shlex, shutil, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compat

try:
    import readline  # noqa: F401  让输入时可以左右移动、删除中文
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
SKILLS = os.path.dirname(SKILL)
AI = os.path.join(SKILLS, 'asset-intake')
SVT_CFG = os.path.join(SKILL, 'config.json')
AI_CFG = os.path.join(AI, 'config.json')
AI_EXAMPLE = os.path.join(AI, 'config.example.json')
REG = os.path.join(SKILL, 'library', 'libraries.json')
REG_EXAMPLE = os.path.join(SKILL, 'library', 'libraries.example.json')
BRAND = os.path.join(SKILL, 'brand.md')
BRAND_DIR = os.path.join(SKILL, 'brand')
ANSWERS = os.path.join(BRAND_DIR, 'answers.json')   # 上次填的品牌答案：重新填写时当默认值，Claude 帮用户改品牌时也读它
INTAKE = os.path.join(AI, 'scripts', 'intake.py')
HOME = os.path.expanduser('~')
PY = compat.PY
FINDER = '资源管理器' if compat.IS_WIN else '访达'
HOME_HINT = (f'路径里的 ~ 代表你的用户文件夹（{HOME}）。' if compat.IS_WIN else
             '路径里的 ~ 代表你的个人文件夹（访达左侧那个小房子图标）。')

DEFAULT_PROJECTS = '~/短视频项目'
DEFAULT_LIBRARY = '~/短视频素材库'
DEFAULT_LIBNAME = '公共素材库'
AUDIO_EXT = {'.wav', '.mp3', '.m4a', '.aac', '.aif', '.aiff', '.flac', '.ogg', '.wma'}
PLACES = ['标题卡', '封面', '片尾', '角标']
PLACE_LABEL = {'标题卡': '片头标题卡的落款（推荐）', '封面': '封面', '片尾': '片尾落版', '角标': '全片角标（小水印）'}
PLATFORMS = ['抖音', '视频号', '小红书', '快手']
CONFIRMS = ['logo 和口号的使用', '画面里出现的其他公司品牌（客户、合作方、竞品）', '产品参数、价格、认证等说法', '出镜人物的肖像授权']

TTY = sys.stdout.isatty()
if compat.IS_WIN and TTY:
    os.system('')          # 打开 Windows 控制台的颜色支持
c = lambda code: (lambda s: f'\033[{code}m{s}\033[0m' if TTY else s)
bold, dim, green, yellow, red, cyan = c('1'), c('2'), c('32'), c('33'), c('31'), c('36')


class Quit(Exception):
    pass


# ---------------------------------------------------------------- 输入输出

def say(text=''):
    print(text, flush=True)


def block(lines):
    for ln in lines:
        print('  ' + ln)


def tilde(p):
    p = os.path.abspath(os.path.expanduser(p))
    if p == HOME or p.startswith(HOME.rstrip(os.sep) + os.sep):
        return '~' + p[len(HOME):].replace(os.sep, '/')
    return p


ME = tilde(os.path.abspath(__file__))


def ask(question, default='', hint=''):
    """问一句。回车 = 默认值。问题和提示单独打印，输入行只有 ›，免得 readline 算错光标位置。"""
    if question:
        say(bold(question))
    if hint:
        say(dim('  ' + hint))
    if default:
        say(dim(f'  直接回车 = {default}'))
    try:
        a = input('  › ').strip()
    except (EOFError, KeyboardInterrupt):   # 输入结束（Ctrl+D）或 Ctrl+C：退出，不写任何东西
        raise Quit()
    say()
    return a or default


def ask_yes(question, default=True, hint=''):
    while True:
        a = ask(question + ('（Y/n）' if default else '（y/N）'), '', hint).lower()
        if not a:
            return default
        if a in ('y', 'yes', '是', '要', '好', '对', '1'):
            return True
        if a in ('n', 'no', '否', '不', '不要', '不用', '0'):
            return False
        say(yellow('  请输入 y（是）或 n（否）'))


def ask_pick(question, options, default, multi=False, hint=''):
    """编号选择。options 是显示文字列表；返回下标（multi 时返回下标列表）。default 为下标或下标列表。"""
    say(bold(question))
    for i, o in enumerate(options, 1):
        say(f'    {i}. {o}')
    dd = (','.join(str(i + 1) for i in default) or '-') if multi else str(default + 1)
    while True:
        tip = '可以多选，用逗号隔开，例如 1,3' if multi else '输入编号'
        a = ask('', dd, (hint or tip) + ('；输入 - 表示都不选' if multi else ''))
        if multi and a in ('-', '0', '无', '不选'):
            return []
        nums = re.findall(r'\d+', a)
        idx = [int(n) - 1 for n in nums]
        if idx and all(0 <= i < len(options) for i in idx) and (multi or len(idx) == 1):
            return sorted(set(idx)) if multi else idx[0]
        say(yellow(f'  请输入 1–{len(options)} 之间的编号'))


def parse_path(a):
    """把输入变成绝对路径。拖进窗口的路径：macOS 终端里空格前带反斜杠、可能带引号；
    Windows 里带双引号（PowerShell 有时前面还有 & ）。Windows 路径本身用反斜杠，不能按 shell 规则拆。"""
    a = a.strip()
    if not a:
        return ''
    if compat.IS_WIN:
        a = re.sub(r'^&\s*', '', a).strip().strip('\'"')
    else:
        try:
            parts = shlex.split(a)
            a = ' '.join(parts) if parts else a
        except ValueError:
            a = a.strip('\'"')
    return os.path.abspath(os.path.expanduser(a))


def gb(n):
    return f'{n / 1e9:.0f} GB'


def nearest_existing(p):
    while not os.path.exists(p):
        p = os.path.dirname(p)
    return p


def load(p, default=None):
    try:
        return json.load(open(p, encoding='utf-8'))
    except (FileNotFoundError, ValueError):
        return {} if default is None else default


def save(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + '.tmp'
    json.dump(d, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def step_title(n, total, title, tag):
    say()
    say(cyan('─' * 60))
    say(bold(f'第 {n} 步（共 {total} 步）：{title}') + '  ' + dim(tag))
    say(cyan('─' * 60))


# ---------------------------------------------------------------- 文件夹检查

FORBIDDEN = ['/', HOME, '/System', '/Library', '/Applications', '/usr', '/bin', '/sbin', '/private', '/etc', '/var',
             '/Volumes', os.path.join(HOME, 'Library'), os.path.join(HOME, 'Desktop'), os.path.join(HOME, 'Documents'),
             os.path.join(HOME, 'Downloads'), os.path.join(HOME, 'Movies'), os.path.join(HOME, 'Pictures'),
             os.path.join(HOME, 'Videos'), os.path.join(HOME, 'OneDrive')]
WIN = os.environ.get('WINDIR') or r'C:\Windows'
SYS_DIRS = ([WIN, os.environ.get('ProgramFiles') or r'C:\Program Files', os.environ.get('ProgramFiles(x86)') or r'C:\Program Files (x86)',
             os.environ.get('ProgramData') or r'C:\ProgramData', os.path.join(HOME, 'AppData')] if compat.IS_WIN else
            ['/System', '/Library', '/Applications', '/usr', '/bin', '/sbin', '/private', '/etc'])
CLOUD = ['/Library/Mobile Documents', '/Library/CloudStorage', 'Dropbox', 'OneDrive', 'Google Drive', 'iCloud', '百度网盘',
         'BaiduNetdisk', '坚果云', 'Nutstore']


def inside(a, b):
    """a 是否就是 b 或在 b 里面。不在同一个盘时（Windows）commonpath 会报错，当作不在。"""
    a, b = os.path.normcase(os.path.realpath(a)), os.path.normcase(os.path.realpath(b))
    try:
        return os.path.commonpath([a, b]) == b
    except ValueError:
        return False


def is_drive_root(p):
    """整个磁盘的根：/、/Volumes/某盘、C:\\、F:\\。"""
    rp = os.path.realpath(p)
    drive, rest = os.path.splitdrive(rp)
    return rest in ('', '\\', '/') or rp in ('/', '/Volumes') or os.path.dirname(rp) == '/Volumes'


def is_library(p):
    return os.path.isfile(os.path.join(p, '素材索引', 'clips.json'))


def library_counts(p):
    d = load(os.path.join(p, '素材索引', 'clips.json'))
    cs = d.get('clips', [])
    return sum(1 for x in cs if x.get('kind', 'video') == 'video'), sum(1 for x in cs if x.get('kind') == 'image')


def visible(p):
    try:
        return [f for f in os.listdir(p) if not f.startswith('.')]
    except OSError:
        return []


def unique(p):
    """p 已存在且不是空文件夹时，加序号找一个能用的新名字。"""
    k, q = 2, p
    while os.path.exists(q) and (visible(q) if os.path.isdir(q) else True) and not is_library(q):
        q, k = f'{p}{k}', k + 1
    return q


def check_folder(p, role, other=None):
    """role: projects / library。返回 (错误, 提醒, 说明, 建议改用的路径)。"""
    errs, warns, notes, alt = [], [], [], None
    name = '项目文件夹' if role == 'projects' else '素材库'
    rp = os.path.realpath(p)
    same = lambda x, y: os.path.normcase(x) == os.path.normcase(y)
    if any(same(rp, os.path.realpath(f)) for f in FORBIDDEN if os.path.exists(f)) or (is_drive_root(p) and not os.path.dirname(rp) == '/Volumes'):
        errs.append(f'不能直接用这个系统/常用文件夹或整个磁盘，要在它里面新建一个专门的文件夹，例如 {tilde(os.path.join(p, "短视频项目" if role == "projects" else "短视频素材库"))}')
    if inside(p, SKILLS) or inside(p, os.path.join(HOME, '.claude')):
        errs.append('不能放在 ~/.claude 里（那是 Claude Code 自己的文件夹）')
    for sys_dir in SYS_DIRS:
        if inside(p, sys_dir) and not inside(p, '/Volumes') and (compat.IS_WIN or not inside(p, HOME)):
            errs.append('不能放在系统文件夹里')
            break
    if os.path.exists(p) and not os.path.isdir(p):
        errs.append('这是一个文件，不是文件夹')
    if other and (inside(p, other) or inside(other, p)):
        errs.append('项目文件夹和素材库不能放在一起，也不能一个套在另一个里面')
    if errs:
        return errs, warns, notes, alt
    base = nearest_existing(p)
    if not os.access(base, os.W_OK):
        errs.append(f'没有权限在 {tilde(base)} 里写文件，换一个位置')
        return errs, warns, notes, alt
    if any(k in p for k in CLOUD):
        warns.append('这像是一个云同步文件夹（iCloud / 网盘）。视频文件很大，会一直往云上传，建议换一个不同步的位置')
    elif inside(p, os.path.join(HOME, 'Desktop')) or inside(p, os.path.join(HOME, 'Documents')):
        notes.append('提示：如果你开了 iCloud 的「桌面与文稿」同步，这里的大文件会被上传到 iCloud，那就换个位置')
    on_ext = p.startswith('/Volumes/')     # macOS 外置盘；Windows 上分不清，不提示
    if on_ext and role == 'projects':
        warns.append('项目文件夹在外置硬盘上：渲染时读写很频繁，外置盘慢，中途掉盘会让渲染失败。建议放本机')
    if on_ext and role == 'library':
        notes.append('素材库在外置硬盘上：没插盘时 Claude 会自动跳过素材库，插上就能用')
    try:
        free = shutil.disk_usage(base).free
        need = 20e9 if role == 'projects' else 50e9
        (warns if free < need else notes).append(f'这个位置所在的磁盘还剩 {gb(free)}' +
                                                 (f'，偏少（{name}建议至少留 {gb(need)}）' if free < need else ''))
    except OSError:
        pass
    if role == 'library':
        if is_library(p):
            v, i = library_counts(p)
            notes.append(f'这里已经是一个素材库（视频 {v} 条，图片 {i} 张），会直接接上，里面的东西不会改动')
            return errs, warns, notes, alt
        par = os.path.dirname(p)
        if os.path.basename(p) in ('素材库', '素材索引', '知识库') and is_library(par):
            warns.append(f'你选的是素材库里面的子文件夹。素材库的位置应该是上一层：{tilde(par)}')
            alt = par
            return errs, warns, notes, alt
        if os.path.isdir(p) and visible(p):
            n = len(visible(p))
            warns.append(f'这个文件夹里已经有 {n} 个文件/文件夹，但它还不是素材库。\n'
                         '      素材库要用一个新的空文件夹：你现在的素材不用挪，以后让 Claude「整理进素材库」时它会复制进来')
            # 外置盘根目录就在盘里新建；普通文件夹就在它旁边新建（不放进原素材文件夹里面，免得以后整理这个文件夹时把素材库也扫进去）
            alt = unique(os.path.join(p if is_drive_root(p) else os.path.dirname(p), '短视频素材库'))
    else:
        if os.path.isdir(p):
            items = visible(p)
            if items and not all(re.match(r'^\d{8}_', f) for f in items):
                warns.append(f'这个文件夹里已经有 {len(items)} 个别的文件/文件夹。项目文件夹最好是专用的，方便以后整理和删除')
                alt = os.path.join(p, '短视频项目')
            elif items:
                notes.append(f'这里已经有 {len(items)} 个视频项目，会继续用')
    if not os.path.exists(p):
        notes.append('这个文件夹还不存在，配置完成时会自动创建')
    return errs, warns, notes, alt


def ask_folder(question, default, role, other=None, hint=''):
    while True:
        p = parse_path(ask(question, tilde(default), hint))
        errs, warns, notes, alt = check_folder(p, role, other)
        say(f'  你选的位置：{bold(tilde(p))}')
        for e in errs:
            say(red('  ✗ ' + e))
        for w in warns:
            say(yellow('  ! ' + w))
        for n in notes:
            say(dim('  · ' + n))
        say()
        if errs:
            say('  请换一个位置。')
            say()
            continue
        if alt:
            k = ask_pick('怎么办？', [f'改用 {tilde(alt)}（推荐）', f'就用 {tilde(p)}', '重新输入一个位置'], 0)
            if k == 0:
                errs2, _, notes2, _ = check_folder(alt, role, other)
                if errs2:
                    say(red('  ✗ ' + errs2[0]))
                    continue
                for n in notes2:
                    say(dim('  · ' + n))
                say()
                return alt
            if k == 2:
                continue
            return p
        if warns and not ask_yes('还是用这个位置吗？', False):
            continue
        return p


# ---------------------------------------------------------------- 第 1、2 步：文件夹

def intro():
    say()
    say(bold('短视频工具配置向导'))
    say()
    block(['接下来分 4 步，把工具需要的几个位置和你的品牌信息设置好，大约 3–5 分钟。',
           '每一步都有默认值，不确定就直接回车。中途按 Ctrl+C 退出，什么都不会改。',
           '以后想改，随时重新运行这个向导。',
           '',
           '先看看这几样东西是什么关系：',
           '',
           '  原始素材（相机、手机、微信里的文件，放在哪都行）',
           '      │  跟 Claude 说「把这些整理进素材库」→ 复制一份进来，自动写说明，原文件不动',
           '      ▼',
           '  ① 素材库：长期积累、反复使用的素材仓库',
           '      │  做视频时，Claude 自动从这里找镜头、logo、产品图',
           '      ▼',
           '  ② 项目文件夹：每条视频一个子文件夹，放剪辑脚本、中间文件和成片',
           '      │',
           '      ▼',
           '  成片/ 里拿到：视频、封面、发布文案',
           '',
           '  ③ 品牌要求（可选）：每条视频都要有的 logo、口号等，填一次，每条自动照做',
           '  ④ 音效库（可选）：你已有的音效文件夹，建个索引方便 Claude 挑声音',
           '',
           HOME_HINT,
           f'要选文件夹时，可以直接从{FINDER}把文件夹拖进这个窗口，再按回车。'])


def step_projects(cur, n, total):
    step_title(n, total, '项目文件夹', '[必填]')
    block(['是什么：每做一条视频，Claude 会在这里新建一个子文件夹（例如 20261128_新品开箱/），',
           '        里面分好 素材/ 脚本/ 工作/ 成片/ 四个文件夹。',
           '有什么用：一条视频用到的东西都在一处：剪辑脚本、转码和渲染的中间文件、成片、封面、发布文案。',
           '        不会乱放到桌面；某条视频不要了，整个子文件夹删掉就行。',
           '        素材/ 里放的是原素材的替身（快捷方式），不会复制大文件。',
           '要求：',
           '  · 放在电脑本机的硬盘上（渲染时读写很频繁，外置盘慢，掉盘会失败）',
           '  · 留够空间：一条视频的中间文件通常几百 MB 到几 GB，建议至少留 20 GB',
           '  · 不要放在 iCloud、百度网盘、Dropbox 这类同步文件夹里',
           '  · 用一个专门的新文件夹，不要和素材库放在一起',
           ''])
    return ask_folder('项目文件夹放在哪？', cur or DEFAULT_PROJECTS, 'projects',
                      hint='不确定就直接回车用默认位置')


def step_library(cur, cur_name, projects, n, total):
    step_title(n, total, '素材库', '[必填]')
    block(['是什么：长期积累、反复使用的素材仓库：产品图、logo、实拍空镜、口播原片、产品资料文档等。',
           '有什么用：素材整理一次，以后每条视频都能用。入库时自动生成缩略图和技术参数，',
           '        Claude 还会逐条看画面写说明（拍了什么、哪几秒能用、有什么要注意的）。',
           '        做视频时 Claude 按需要来这里找，比如「开场用的工厂全景」「透明底的 logo」。',
           '',
           yellow('注意：这里不是选「你现在放素材的文件夹」！'),
           '        现在的素材放在哪都行，不用挪。以后跟 Claude 说「把 XX 文件夹整理进素材库」，',
           '        它会复制一份进来。所以这里要选一个新的空文件夹，里面的结构向导会帮你建好。',
           '要求：',
           '  · 空间要大：素材是复制进来的，要预留和素材差不多大的空间',
           '  · 可以放在外置硬盘上（素材多时推荐）；没插盘时 Claude 会跳过素材库，不会出错',
           '  · 不要放在同步网盘里，不要和项目文件夹套在一起',
           '  · 以前用这个工具建过素材库（比如换了电脑），直接选那个素材库的文件夹就能接上',
           ''])
    lib = ask_folder('素材库放在哪？', cur or DEFAULT_LIBRARY, 'library', other=projects,
                     hint='素材不多就直接回车；素材很多就选外置盘上的一个新文件夹')
    if is_library(lib):
        name = load(os.path.join(lib, '素材索引', 'clips.json')).get('name') or cur_name or os.path.basename(lib)
        say(dim(f'  素材库名称：{name}（已有素材库，沿用原名称）'))
        return lib, name
    name = ask('给素材库起个名字', cur_name or DEFAULT_LIBNAME, '会显示在素材说明的标题里，例如「某某公司素材库」')
    return lib, name


# ---------------------------------------------------------------- 第 3 步：品牌

def image_info(p):
    try:
        from PIL import Image
        im = Image.open(p)
        alpha = im.mode in ('RGBA', 'LA', 'PA') or 'transparency' in im.info
        if alpha:
            lo, _ = im.convert('RGBA').getchannel('A').getextrema()
            alpha = lo < 255
        return {'w': im.width, 'h': im.height, 'alpha': bool(alpha)}
    except Exception:
        return None


CLEAR = ('-', '无', '没有', '清空')


def ask_text(question, old, hint):
    """文字题：有旧答案时回车保留，输入 - 清空。"""
    if old:
        hint = (hint + '。' if hint else '') + '输入 - 清空'
    a = ask(question, old or '', hint)
    return '' if a in CLEAR else a


def ask_logo(question, hint, default=None):
    while True:
        if default and os.path.isfile(default):
            say(dim(f'  现在的：{os.path.basename(default)}（直接回车保留，输入 - 去掉）'))
        a = ask(question, '', hint)
        if a in CLEAR:
            return None
        if not a:
            return default if default and os.path.isfile(default) else None
        p = parse_path(a)
        if not os.path.isfile(p):
            say(red(f'  ✗ 找不到这个文件：{tilde(p)}'))
            say()
            continue
        info = image_info(p)
        if not info:
            say(red('  ✗ 打不开这个图片。请用 PNG（最好）或 JPG 格式'))
            say()
            continue
        say(f"  {os.path.basename(p)}：{info['w']}×{info['h']}，" + (green('透明底 ✓') if info['alpha'] else yellow('不是透明底')))
        if not info['alpha']:
            say(yellow('  ! 不是透明底的 logo 叠到画面上会带一块底色。有透明底的 PNG 最好；没有也能用，Claude 会尽量处理'))
        if max(info['w'], info['h']) < 600:
            say(yellow('  ! 图片比较小，放大后可能发虚。有更大的版本最好'))
        say()
        return p


def step_brand(n, total):
    """返回 ('keep'|'remove'|'skip'|'new', 答案)"""
    step_title(n, total, '品牌要求', '[可选，企业 / 品牌账号推荐设置]')
    block(['是什么：如果你的视频是给某个公司、品牌、店铺账号发的，有些内容每条都要有：',
           '        logo、口号、固定话题标签、发布前一定要核对的事……',
           '有什么用：在这里填一次，生成一份 brand.md。以后每条视频开工前 Claude 都会先读它，自动照做，',
           '        不用每次重复交代。',
           '它只管「必须有什么」，不管「长什么样」：版式、配色、动效每条片子还是按你的需求重新设计。',
           '不需要的话：个人随手拍、没有品牌的账号，直接跳过。以后想加，重新运行向导就行。',
           ''])
    if os.path.exists(BRAND):
        head = next((ln for ln in open(BRAND, encoding='utf-8') if ln.startswith('# ')), '# brand.md').strip('# \n')
        say(f'  已经有品牌要求：{bold(head)}（{tilde(BRAND)}）')
        say()
        k = ask_pick('怎么处理？', ['保留不动', '修改（上次填的内容当默认值，只改要改的；旧文件会备份）',
                                   '删掉，不要品牌要求了（会备份）'], 0)
        if k == 0:
            return 'keep', None
        if k == 2:
            return 'remove', None
    elif not ask_yes('要设置品牌要求吗？', True, '给公司、品牌、店铺账号做视频选 y；个人账号选 n'):
        return 'skip', None
    old = load(ANSWERS) if os.path.exists(BRAND) else {}
    if old:
        say(dim('  下面每题都带着上次的答案：不改就直接回车。'))
        say()
    pick = lambda opts, vals, dflt: [i for i, o in enumerate(opts) if o in vals] if old else dflt
    ans = {}
    ans['name'] = ''
    while not ans['name']:
        ans['name'] = ask('1/8  品牌（或账号）叫什么？', old.get('name', ''), '例如：某某科技、某某咖啡、某某的小店')
    ans['intro'] = ask_text('2/8  用一句话介绍你们是做什么的', old.get('intro'),
                            '帮 Claude 写对主语和说法，例如：一家做户外露营装备的工厂。可以回车跳过')
    ans['slogan'] = ask_text('3/8  有口号（slogan）吗？', old.get('slogan'), '例如：让露营更简单。没有就回车跳过')
    say(bold('4/8  logo 文件'))
    block([f'从{FINDER}把 logo 图片拖进这个窗口，再按回车。会复制一份保存起来，原文件不动。',
           '最好是透明底的 PNG。没有 logo 就直接回车跳过。'])
    say()
    ans['logo'] = ask_logo('logo 文件：', '', old.get('logo'))
    ans['logo_dark'] = None
    if ans['logo']:
        ans['logo_dark'] = ask_logo('还有放在深色画面上用的版本吗（比如白色 / 反白 logo）？', '有就拖进来，没有就回车跳过',
                                    old.get('logo_dark'))
        idx = ask_pick('5/8  logo 要出现在哪里？', [PLACE_LABEL[p] for p in PLACES], pick(PLACES, old.get('logo_places', []), [0, 1]),
                       multi=True, hint='标题卡是开头之后、正片之前的那一张；可以多选，用逗号隔开')
        ans['logo_places'] = [PLACES[i] for i in idx]
    else:
        say(dim('  （没有 logo，跳过第 5 题）'))
        say()
        ans['logo_places'] = []
    plats = PLATFORMS + ['其他']
    idx = ask_pick('6/8  主要发布在哪些平台？', plats, pick(plats, old.get('platforms', []), [0]), multi=True,
                   hint='用来避开各平台遮挡画面的区域（底部文案、右侧按钮）；可以多选')
    ans['platforms'] = [plats[i] for i in idx]
    ans['tags'] = ask_text('7/8  每条视频都要带的话题标签', old.get('tags'), '用空格隔开，例如：#某某品牌 #新能源。没有就回车跳过')
    ans['copy_notes'] = ask_text('8/8  写文案时有什么特别要注意的？', old.get('copy_notes'),
                                 '例如：拍的是客户工厂，不要写成自家工厂；不要说「全网最低价」。没有就回车跳过')
    dflt = [i for i in range(len(CONFIRMS)) if i or ans['logo'] or ans['slogan']]   # 没 logo 没口号就不默认勾第 1 项
    idx = ask_pick('最后：每条视频发布前，要提醒你核对哪些事？', CONFIRMS,
                   pick(CONFIRMS, old.get('confirm', []), dflt), multi=True,
                   hint='会写进每条视频的「发前确认」清单')
    ans['confirm'] = [CONFIRMS[i] for i in idx]
    old_extra = '；'.join(x for x in old.get('confirm', []) if x not in CONFIRMS)
    extra = ask_text('还有别的要每条都核对的吗？', old_extra, '写一句话，多条用「；」隔开，没有就回车跳过')
    ans['confirm'] += [x.strip() for x in re.split('[；;]', extra) if x.strip()]
    if old.get('deliverables'):
        ans['deliverables'] = old['deliverables']
    return 'new', ans


def render_brand(ans, logo_rel, logo_dark_rel):
    name = ans['name'].strip()
    slogan = (ans.get('slogan') or '').strip()
    places = [p for p in ans.get('logo_places') or [] if p in PLACES]
    plats = ans.get('platforms') or []
    mark = 'logo' + (f' + 口号「{slogan}」' if slogan else '')
    L = [f'# {name}', '',
         f'> 品牌要求，由配置向导生成（{datetime.date.today():%Y-%m-%d}）。可以直接改这个文件，也可以重新运行 `scripts/configure.py --only 品牌`。',
         '> shortvideo-toolkit 每次开工都会先读它。这里只写画面里**必须有什么**；版式、配色、动效每条片子重新设计。', '',
         '## 品牌信息', '', f'- 名称：{name}']
    if ans.get('intro'):
        L.append(f"- 介绍：{ans['intro'].strip()}（写文案时主语、说法以此为准）")
    if slogan:
        L.append(f'- 口号：「{slogan}」。没有官方字标图片时，用系统中文字体（如苹方）排版，并写进发前确认。')
    if plats:
        L.append(f"- 主要发布平台：{'、'.join(plats)}")
    if logo_rel:
        L += ['', '## logo', '']
        src = parse_path(ans['logo']) if ans.get('logo') else ''
        info = image_info(src if os.path.isfile(src) else os.path.join(SKILL, logo_rel)) or {}
        desc = f"{info.get('w')}×{info.get('h')}，" + ('透明底' if info.get('alpha') else '不是透明底（叠到画面上会带底色，必要时先抠图或只用在浅色画面上）')
        L.append(f'- 文件：`{logo_rel}`（完整路径 `{tilde(os.path.join(SKILL, logo_rel))}`），{desc}。')
        if logo_dark_rel:
            L.append(f'- 深色画面用：`{logo_dark_rel}`（完整路径 `{tilde(os.path.join(SKILL, logo_dark_rel))}`）。')
        L.append('- 透明底 logo 用之前先过 `scripts/cleanlogo.py`（去掉半透明底雾、噪点和锯齿边）。')
        L.append('- logo 不要占满主屏，也不要压住人脸和字幕。')
        if places:
            L += ['- 出现位置：']
            if '标题卡' in places:
                L += ['  - **片头标题卡落款**：标题卡指开头预告和正片之间那张（没有预告就是开头第一张），不是首帧封面。',
                      '    - 主角是本期主题（例如「某某站 / 某某工厂」），配一句有温度的副标题，不要写成「客户工厂实拍」这类干巴巴的说明。',
                      f'    - {mark}作为落款：比主题小，但要看得清。1080 宽的画面里 logo 约 400px 宽' +
                      ('，口号约 44 号字' if slogan else '') + '；放在主题下方、画面 0.6H 左右，比主题晚一拍出现。']
            if '封面' in places:
                L.append('  - **封面**：封面上要有 logo，不用很大，看得清就行，不压住主标题。')
            if '片尾' in places:
                L.append(f'  - **片尾落版**：最后 1–2 秒放 {mark}，配乐在这里收住。')
            if '角标' in places:
                L.append('  - **全片角标**：全片放一个小 logo（1080 宽画面里约 140px 宽，不透明度约 80%），放在角落、避开平台界面；'
                         '标题卡和片尾出现 logo 时可以隐藏。位置先出样张确认。')
    if plats:
        L += ['', '## 平台安全区', '']
        named = [p for p in plats if p != '其他'] or ['各平台']
        L.append(f"- {'、'.join(named)}：画面底部约 1/3（0.68H 以下）会被标题、文案盖住，右侧有点赞、评论、分享按钮。"
                 'logo、口号和关键文字放在 0.68H 以上，右侧留出约 1/8 宽度（数值是抖音实测，其他平台相近）。')
        L.append('- 发布前用手机预览核对一次有没有被挡住。')
    tags = ans.get('tags')
    if isinstance(tags, list):
        tags = ' '.join(tags)
    if (tags or '').strip() or ans.get('copy_notes'):
        L += ['', '## 文案', '']
        if (tags or '').strip():
            L.append(f'- 每条都带的话题标签：{tags.strip()}')
        if ans.get('copy_notes'):
            L.append(f"- 注意：{ans['copy_notes'].strip()}")
    dl = list(ans.get('deliverables') or [])
    if '小红书' in plats and not any('3:4' in d for d in dl):
        dl.append('小红书常用 3:4 封面：另出一张 `封面_3x4.jpg`，关键文字落在中心安全区。')
    if dl:
        L += ['', '## 交付物（在默认交付物之外另加）', ''] + [f'- {d}' for d in dl]
    if ans.get('confirm'):
        L += ['', '## 发前确认（每条视频都加进 发布文案.md）', ''] + [f'- {x}' for x in ans['confirm']]
    return '\n'.join(L) + '\n'


def write_brand(ans):
    os.makedirs(BRAND_DIR, exist_ok=True)
    rels = []
    for key, stem in (('logo', 'logo'), ('logo_dark', 'logo_dark')):
        src = ans.get(key)
        if not src:
            rels.append(None)
            continue
        src = parse_path(src)
        if not os.path.isfile(src):
            raise SystemExit(f'找不到 logo 文件：{src}')
        ext = os.path.splitext(src)[1].lower() or '.png'
        dst = os.path.join(BRAND_DIR, stem + ext)
        for old in os.listdir(BRAND_DIR):
            if os.path.splitext(old)[0] == stem and os.path.join(BRAND_DIR, old) != dst:
                os.remove(os.path.join(BRAND_DIR, old))
        if os.path.realpath(src) != os.path.realpath(dst):
            shutil.copy2(src, dst)
        rels.append(os.path.relpath(dst, SKILL))
    text = render_brand(ans, *rels)
    backup_brand()
    open(BRAND, 'w', encoding='utf-8').write(text)
    saved = dict(ans, logo=os.path.join(SKILL, rels[0]) if rels[0] else None,
                 logo_dark=os.path.join(SKILL, rels[1]) if rels[1] else None)
    saved['_说明'] = '配置向导保存的品牌答案（brand.md 由它生成）。可以改完用 configure.py -y --brand-json 本文件 重新生成。'
    save(ANSWERS, saved)
    return text


def backup_brand():
    if os.path.exists(BRAND):
        b = f'{BRAND}.bak-{datetime.datetime.now():%Y%m%d_%H%M%S}'
        shutil.copy2(BRAND, b)
        return b
    return None


# ---------------------------------------------------------------- 第 4 步：音效

def audio_stats(p):
    n, cats = 0, set()
    for dp, dns, fns in os.walk(p):
        dns[:] = [d for d in dns if not d.startswith('.')]
        k = sum(1 for f in fns if not f.startswith('.') and os.path.splitext(f)[1].lower() in AUDIO_EXT)
        n += k
        if k and dp != p:
            cats.add(os.path.relpath(dp, p).split(os.sep)[0])
    return n, sorted(cats)


def sfx_config(folders, license_text, library):
    """音效文件夹列表 → asset-intake config 的 sfx 段。root 取这些文件夹的共同上级，每个文件夹是一个来源。"""
    folders = [os.path.abspath(f) for f in folders]
    root = os.path.commonpath([os.path.dirname(f) for f in folders]) if len(folders) > 1 else os.path.dirname(folders[0])
    srcs = [{'dir': compat.posix(os.path.relpath(f, root)), 'prefix': 's' + 'abcdefghijklmnopqrstuvwxyz'[i % 26],
             'source': os.path.basename(f), 'license': license_text} for i, f in enumerate(folders)]   # id 形如 sa03_嗖
    return {'name': '音效库', 'root': tilde(root), 'index': tilde(os.path.join(library, '音效索引')), 'sources': srcs}


LICENSES = ['可以商用（自己录的、买了授权或明确免版权）', '不确定（网上下载的、从别的软件里导出的）']
LICENSE_TEXT = ['可商用（用户确认）', '授权待确认：成片公开发布前需确认']


def step_sfx(cur, library, n, total):
    """返回 ('keep'|'skip'|'remove'|'new', sfx 配置, 是否马上扫描)"""
    step_title(n, total, '音效库', '[可选]')
    block(['是什么：你电脑上已经有的音效文件夹（「嗖」的转场声、点击声、打字声、快门声……）。',
           '有什么用：建一份索引（每个音效多长、亮不亮、有几下），做视频时 Claude 能按感觉挑声音。',
           '        只在原地登记，不复制、不改动你的音效文件。',
           '没有也没关系：Claude 会自己用代码合成音效，直接回车跳过。',
           '要求：wav / mp3 / m4a / aiff / flac 都行；按类别分子文件夹更好（转场/ 点击/ ……），',
           '        子文件夹的名字会成为音效的分类。',
           ''])
    if cur and cur.get('root'):
        srcs = '、'.join(s['dir'] for s in cur.get('sources', []))
        say(f"  已经设置了音效库：{tilde(cur['root'])}（{srcs}）")
        say()
        k = ask_pick('怎么处理？', ['保留不动', '重新设置', '不用音效库了'], 0)
        if k == 0:
            return 'keep', cur, False
        if k == 2:
            return 'remove', None, False
    folders = []
    while True:
        q = '音效文件夹在哪？' if not folders else '还有别的音效文件夹吗？'
        a = ask(q, '', '把文件夹拖进这个窗口再按回车；' + ('没有就直接回车跳过' if not folders else '没有了就直接回车'))
        if not a:
            break
        p = parse_path(a)
        if not os.path.isdir(p):
            say(red(f'  ✗ 找不到这个文件夹：{tilde(p)}'))
            say()
            continue
        cnt, cats = audio_stats(p)
        if not cnt:
            say(red('  ✗ 这个文件夹里没有找到音频文件'))
            say()
            continue
        say(green(f'  ✓ 找到 {cnt} 个音频文件') + (f"，分类：{'、'.join(cats[:8])}{' 等' if len(cats) > 8 else ''}" if cats else '（没有分子文件夹）'))
        say()
        folders.append(p)
    if not folders:
        return 'skip', None, False
    k = ask_pick('这些音效能用在公开发布的视频里吗？', LICENSES, 1,
                 hint='选「不确定」的话，成片用到时会提醒你发布前确认授权')
    cfg = sfx_config(folders, LICENSE_TEXT[k], library)
    scan = ask_yes('现在就建索引吗？', True, '大约每 1000 个音效要 2–5 分钟；选 n 的话以后在 Claude Code 里说「给音效库建索引」')
    return 'new', cfg, scan


# ---------------------------------------------------------------- 写入

def current():
    svt, ai = load(SVT_CFG), load(AI_CFG)
    return {'projects': svt.get('projects'), 'library': ai.get('library'), 'sfx': ai.get('sfx'),
            'libname': load(os.path.join(os.path.expanduser(ai.get('library') or '/nonexistent'), '素材索引', 'clips.json')).get('name')}


def apply(projects=None, library=None, libname=None, sfx='keep', brand=('keep', None), scan=False):
    """把答案写进各配置文件。sfx：'keep' 不动 / None 删除 / dict 新配置。"""
    if projects:
        d = load(SVT_CFG)
        d.setdefault('_说明', '本机配置，不进 git。projects：项目根目录（环境变量 SVT_PROJECTS 优先）。由 scripts/configure.py 维护。')
        d['projects'] = tilde(projects)
        save(SVT_CFG, d)
        os.makedirs(os.path.expanduser(projects), exist_ok=True)
    if library or sfx != 'keep' or not os.path.exists(AI_CFG):
        d = load(AI_CFG) or load(AI_EXAMPLE)
        d['_说明'] = '本机配置，不进 git。字段说明见 config.example.json。由 shortvideo-toolkit/scripts/configure.py 维护。'
        if library:
            d['library'] = tilde(library)
        d['registry'] = tilde(REG)
        if sfx != 'keep':
            d['sfx'] = sfx or {'name': '音效库', 'root': '', 'index': '', 'sources': []}
        save(AI_CFG, d)
    if not os.path.exists(REG):
        save(REG, load(REG_EXAMPLE, {'libraries': []}))
    if sfx is None:
        d = load(REG)
        d['libraries'] = [lb for lb in d.get('libraries', []) if lb.get('kind') != 'audio']
        save(REG, d)
    mode, ans = brand
    if mode == 'new':
        write_brand(ans)
    elif mode == 'remove':
        b = backup_brand()
        if b:
            os.remove(BRAND)
        if os.path.exists(ANSWERS):
            os.replace(ANSWERS, ANSWERS + '.bak')
    if library:
        cmd = [sys.executable, INTAKE, 'init'] + (['--name', libname] if libname else [])
        r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace',
                           env=dict(os.environ, PYTHONUTF8='1'))
        out = (r.stdout + r.stderr).strip()
        if r.returncode:
            say(red('  ✗ 建素材库失败：\n' + out))
        else:
            say(dim('  ' + out.replace('\n', '\n  ')))
    if scan and isinstance(sfx, dict):
        say('  正在给音效建索引……')
        subprocess.run([sys.executable, INTAKE, 'sfx-scan'])


def status(show_tip=True):
    cur = current()
    ok, no, opt = green('✓'), red('✗'), dim('–')
    say(bold('当前配置'))
    p = cur['projects']
    if p:
        ap = os.path.expanduser(p)
        nproj = len([d for d in visible(ap) if re.match(r'^\d{8}_', d)]) if os.path.isdir(ap) else 0
        say(f'  {ok} 项目文件夹  {tilde(ap)}（{nproj} 个项目）')
    else:
        say(f'  {no} 项目文件夹  还没设置')
    lib = cur['library']
    if lib and is_library(os.path.expanduser(lib)):
        v, i = library_counts(os.path.expanduser(lib))
        say(f"  {ok} 素材库      {cur['libname'] or ''} {tilde(lib)}（视频 {v} 条，图片 {i} 张）")
    elif lib:
        say(f'  {yellow("!")} 素材库      {tilde(lib)}：找不到（外置盘没插？还没建好？）')
    else:
        say(f'  {no} 素材库      还没设置')
    if os.path.exists(BRAND):
        head = next((ln for ln in open(BRAND, encoding='utf-8') if ln.startswith('# ')), '# ').strip('# \n')
        say(f'  {ok} 品牌要求    {head}（{tilde(BRAND)}）')
    else:
        say(f'  {opt} 品牌要求    没有设置（可选）')
    s = cur['sfx'] or {}
    if s.get('root'):
        idx = load(os.path.join(os.path.expanduser(s.get('index', '')), 'sfx.json'))
        cnt = f"{idx.get('count')} 条" if idx.get('count') is not None else '还没建索引'
        say(f"  {ok} 音效库      {tilde(s['root'])}（{cnt}）")
    else:
        say(f'  {opt} 音效库      没有设置（可选）')
    if show_tip:
        say()
        say(dim(f'  修改配置：{PY} {ME}'))
    return cur


def finish():
    say()
    say(cyan('─' * 60))
    say(green(bold('配置完成 ✓')))
    say(cyan('─' * 60))
    say()
    cur = status(show_tip=False)
    proj = tilde(os.path.expanduser(cur['projects'] or DEFAULT_PROJECTS))
    say()
    say(bold('接下来怎么用'))
    block(['1. 打开（或重新打开）Claude Code。',
           '2. 先把常用素材整理进素材库，直接跟 Claude 说：',
           '     「把 ~/Downloads/产品照片 这个文件夹整理进素材库」',
           '3. 做视频，直接说需求，例如：',
           '     「用素材库里的素材，做一条 30 秒的产品介绍竖屏视频，发抖音」',
           '     「这是我的口播视频 ~/Movies/口播.mov，帮我精剪、加字幕和配乐」',
           f'4. 做好的视频在：{proj}/<日期_名称>/成片/',
           '',
           '以后要改配置：',
           f'  {PY} {ME}                重新走一遍向导',
           f'  {PY} {ME} --only 品牌    只改品牌（也可以 --only 文件夹 / --only 音效）',
           f'  {PY} {ME} --status       只看当前配置',
           '  也可以直接在 Claude Code 里说「帮我修改短视频的品牌设置」。'])
    say()


# ---------------------------------------------------------------- 入口

def wizard(only=None):
    cur = current()
    steps = {'文件夹': only in (None, '文件夹'), '品牌': only in (None, '品牌'), '音效': only in (None, '音效')}
    total = 2 * steps['文件夹'] + steps['品牌'] + steps['音效']
    n = 0
    if only is None:
        intro()
    projects = library = libname = None
    if steps['文件夹']:
        n += 1
        projects = step_projects(os.path.expanduser(cur['projects']) if cur['projects'] else None, n, total)
        n += 1
        library, libname = step_library(os.path.expanduser(cur['library']) if cur['library'] else None, cur['libname'],
                                        projects, n, total)
    brand = ('keep', None)
    if steps['品牌']:
        n += 1
        brand = step_brand(n, total)
    sfx, scan, sfx_mode = 'keep', False, 'keep'
    if steps['音效']:
        n += 1
        lib_for_sfx = library or os.path.expanduser(cur['library'] or DEFAULT_LIBRARY)
        sfx_mode, cfg, scan = step_sfx(cur['sfx'], lib_for_sfx, n, total)
        sfx = cfg if sfx_mode == 'new' else (None if sfx_mode == 'remove' else 'keep')
    # 确认
    say(cyan('─' * 60))
    say(bold('确认一下'))
    if projects:
        say(f'  项目文件夹  {tilde(projects)}')
    if library:
        say(f'  素材库      {libname}  {tilde(library)}')
    if steps['品牌']:
        say('  品牌要求    ' + {'keep': '保持不变', 'skip': '不设置', 'remove': '删掉（会备份）',
                               'new': f"{brand[1]['name'] if brand[1] else ''}（生成 brand.md）"}[brand[0]])
    if steps['音效']:
        say('  音效库      ' + ('不设置' if sfx_mode == 'skip' else '保持不变' if sfx == 'keep' else '不用了' if sfx is None else
                               f"{tilde(sfx['root'])}（{'、'.join(s['dir'] for s in sfx['sources'])}）"))
    say()
    if brand[0] == 'new':
        rels = ('brand/logo' + os.path.splitext(brand[1]['logo'])[1].lower() if brand[1].get('logo') else None,
                'brand/logo_dark' + os.path.splitext(brand[1]['logo_dark'])[1].lower() if brand[1].get('logo_dark') else None)
        say(dim('  brand.md 预览：'))
        for ln in render_brand(brand[1], *rels).split('\n')[:60]:
            say(dim('  │ ') + ln)
        say()
    if not ask_yes('保存这些设置吗？', True):
        say('没有保存，什么都没改。可以重新运行向导。')
        return
    apply(projects, library, libname, sfx, brand, scan)
    finish()


def main():
    a = sys.argv[1:]
    if '-h' in a or '--help' in a:
        print(__doc__)
        return
    if '--status' in a:
        status()
        return

    def opt(k):
        if k in a:
            i = a.index(k)
            return a[i + 1] if i + 1 < len(a) else ''
        return None

    if '-y' in a or '--yes' in a:
        cur = current()
        projects = parse_path(opt('--projects') or '') or os.path.expanduser(cur['projects'] or DEFAULT_PROJECTS)
        library = parse_path(opt('--library') or '') or os.path.expanduser(cur['library'] or DEFAULT_LIBRARY)
        for p, role, other in ((projects, 'projects', None), (library, 'library', projects)):
            errs, warns, notes, alt = check_folder(p, role, other)
            for e in errs:
                raise SystemExit(f'{tilde(p)}：{e}')
            for w in warns:
                print(f'! {tilde(p)}：{w}')
        libname = opt('--library-name') or (load(os.path.join(library, '素材索引', 'clips.json')).get('name')) or cur['libname'] or DEFAULT_LIBNAME
        brand = ('keep', None)
        if opt('--brand-json'):
            ans = load(parse_path(opt('--brand-json')))
            if not ans.get('name'):
                raise SystemExit('--brand-json 里要有 name（品牌名）')
            brand = ('new', ans)
        elif '--no-brand' in a:
            brand = ('remove', None)
        sfx = 'keep'
        sfx_dirs = []
        if '--sfx' in a:
            i = a.index('--sfx') + 1
            while i < len(a) and not a[i].startswith('--'):
                sfx_dirs.append(parse_path(a[i]))
                i += 1
            for d in sfx_dirs:
                if not os.path.isdir(d):
                    raise SystemExit(f'找不到音效文件夹：{d}')
            lic = LICENSE_TEXT[0] if (opt('--sfx-license') or '').startswith('可商用') else LICENSE_TEXT[1]
            sfx = sfx_config(sfx_dirs, lic, library)
        apply(projects, library, libname, sfx, brand, '--sfx-scan' in a)
        status()
        return
    only = opt('--only')
    alias = {'folders': '文件夹', 'folder': '文件夹', '目录': '文件夹', 'brand': '品牌', 'sfx': '音效', '音效库': '音效'}
    only = alias.get(only, only)
    if only not in (None, '文件夹', '品牌', '音效'):
        raise SystemExit('--only 只能是 文件夹 / 品牌 / 音效')
    try:
        wizard(only)
    except Quit:
        say()
        say('已退出，什么都没改。')


if __name__ == '__main__':
    main()
