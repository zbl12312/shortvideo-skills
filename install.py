"""安装 shortvideo-toolkit 和 asset-intake 两个 skill（macOS / Windows / Linux 通用）。
一般不直接运行这个文件：macOS / Linux 用 ./install.sh，Windows 双击 install.cmd（或在 PowerShell 里运行 install.ps1）。

做 5 件事：检查基础软件 → 装 Python 组件 → 装进 Claude Code → 检查环境 → 运行配置向导。可以重复运行（用来更新）。

参数：
  --library DIR       素材库位置（不提问模式下使用，默认 ~/短视频素材库）
  --projects DIR      视频项目根目录（不提问模式下使用，默认 ~/短视频项目）
  --project-dir DIR   装成「项目级」skill：放进 DIR/.claude/skills，只有在 DIR 里启动 Claude Code 时才能用
  --link              用链接安装：改仓库里的文件立即生效（适合自己改 skill）
  --no-deps           不装 Python 组件
  --no-config         不运行配置向导（以后再运行 scripts/configure.py）
  -y, --yes           不提问：配置用默认值或上面给的参数，品牌和音效先不设置
  -h, --help          显示本说明
环境变量 CLAUDE_SKILLS_DIR 可以直接指定安装位置（测试用）。
"""
import datetime, json, os, shutil, subprocess, sys

if sys.version_info < (3, 9):
    sys.exit(f'Python 版本太低（{sys.version.split()[0]}），要 3.9 以上')

REPO = os.path.dirname(os.path.abspath(__file__))
SKILLS = ['shortvideo-toolkit', 'asset-intake']
# 本机文件和文件夹：更新时从旧版本里拿回来，不进 git
LOCAL = ['shortvideo-toolkit/config.json', 'shortvideo-toolkit/brand.md', 'shortvideo-toolkit/brand',
         'shortvideo-toolkit/library/libraries.json', 'asset-intake/config.json']
IS_WIN, IS_MAC = os.name == 'nt', sys.platform == 'darwin'
PY = 'python' if IS_WIN else 'python3'

if IS_WIN:
    os.system('')                                   # 打开控制台颜色
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass
TTY = sys.stdout.isatty()
_c = lambda code: (lambda s: f'\033[{code}m{s}\033[0m' if TTY else s)
bold, yellow, red, green = _c('1'), _c('33'), _c('31'), _c('32')


def step(t):
    print('\n' + bold(t), flush=True)


def info(t=''):
    print('  ' + t, flush=True)


def warn(t):
    print(yellow('  ! ' + t), flush=True)


def die(t):
    print(red('  ✗ ' + t), file=sys.stderr, flush=True)
    sys.exit(1)


def parse(argv):
    o = {'library': None, 'projects': None, 'project_dir': None, 'link': False, 'deps': True, 'config': True, 'yes': False}
    a = list(argv)
    while a:
        k = a.pop(0)
        if k in ('-h', '--help'):
            print(__doc__); sys.exit(0)
        elif k in ('--library', '--projects', '--project-dir'):
            if not a:
                die(f'{k} 后面要跟一个文件夹')
            o[k[2:].replace('-', '_')] = a.pop(0)
        elif k == '--link':
            o['link'] = True
        elif k == '--no-deps':
            o['deps'] = False
        elif k in ('--no-config', '--no-init'):
            o['config'] = False
        elif k in ('-y', '--yes'):
            o['yes'] = True
        else:
            die(f'不认识的参数：{k}（--help 看用法）')
    return o


# ---------------------------------------------------------------- 1. 基础软件

def check_basics():
    step('1/5 检查基础软件')
    if not (IS_MAC or IS_WIN):
        warn('Linux 上没有完整测试过，大部分功能应该能用')
    info(f'Python（运行所有脚本）：{sys.version.split()[0]}  {sys.executable}')
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        warn('没有 ffmpeg（处理视频和音频的基础工具，必须装）。安装方法：')
        if IS_MAC:
            info('  1) 先装 Homebrew（macOS 的软件安装工具）：打开 https://brew.sh ，把首页那一行命令复制到「终端」运行')
            info('  2) 再运行：brew install ffmpeg')
        elif IS_WIN:
            info('  1) 在 PowerShell 里运行：winget install Gyan.FFmpeg')
            info('     （没有 winget 的话：到 https://www.gyan.dev/ffmpeg/builds/ 下载 full 版，解压后把 bin 文件夹加进 PATH）')
            info('  2) 关掉这个窗口，重新打开一个，ffmpeg 才能被找到')
        else:
            info('  sudo apt install ffmpeg（或用你的发行版的包管理器）')
        info('  装好后重新运行安装')
        die('缺少 ffmpeg')
    ver = subprocess.run(['ffmpeg', '-version'], capture_output=True, text=True, encoding='utf-8', errors='replace').stdout
    info('ffmpeg（处理视频和音频）：' + ' '.join(ver.split('\n')[0].split()[:3]))


# ---------------------------------------------------------------- 2. Python 组件

def install_deps(o):
    step('2/5 安装 Python 组件（numpy、OpenCV、Pillow、scipy、faster-whisper 语音识别等）')
    if not o['deps']:
        info('跳过（--no-deps）'); return
    info('第一次装要下载几百 MB，需要几分钟……')
    venv = sys.prefix != getattr(sys, 'base_prefix', sys.prefix) or os.environ.get('VIRTUAL_ENV')
    cmd = [sys.executable, '-m', 'pip', 'install', '-q', '-r', os.path.join(REPO, 'requirements.txt')] + ([] if venv else ['--user'])
    if subprocess.run(cmd).returncode:
        warn('安装失败。常见原因和办法：')
        if not IS_WIN:
            warn('· Homebrew 的 Python 不允许直接装（提示 externally-managed-environment）：建一个虚拟环境后重跑')
            warn(f'    {PY} -m venv ~/.venvs/shortvideo && source ~/.venvs/shortvideo/bin/activate && ./install.sh')
            warn('  之后也要在这个环境里启动 Claude Code')
        warn('· 网络慢：用国内镜像重跑，先设置环境变量 PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple')
        die('Python 组件没装好')
    info('已装好')


# ---------------------------------------------------------------- 3. 装进 Claude Code

def dest_dir(o):
    if os.environ.get('CLAUDE_SKILLS_DIR'):
        return os.path.abspath(os.environ['CLAUDE_SKILLS_DIR'])
    if o['project_dir']:
        return os.path.join(os.path.abspath(os.path.expanduser(o['project_dir'])), '.claude', 'skills')
    return os.path.join(os.path.expanduser('~'), '.claude', 'skills')


def link_dir(src, dst):
    try:
        os.symlink(src, dst, target_is_directory=True)
        return '软链接'
    except OSError:
        if not IS_WIN:
            raise
    import _winapi                                  # Windows 普通用户不能建符号链接，用目录联接
    _winapi.CreateJunction(src, dst)
    return '目录联接'


def remove_link(p):
    """p 是上次 --link 装的链接（符号链接或 Windows 目录联接）就删掉链接本身，返回 True；是真文件夹返回 False。"""
    if os.path.islink(p):
        os.unlink(p)
        return True
    here = os.path.join(os.path.realpath(os.path.dirname(p)), os.path.basename(p))
    if IS_WIN and os.path.isdir(p) and os.path.normcase(os.path.realpath(p)) != os.path.normcase(here):
        os.rmdir(p)                                 # 目录联接：rmdir 只删联接，不动它指向的文件
        return True
    return False


def install_skills(o, dest):
    step(f'3/5 装进 Claude Code（{dest}）')
    os.makedirs(dest, exist_ok=True)
    backup = os.path.join(os.path.dirname(dest), 'skills-backup')   # 放在 skills 外面，否则会被当成同名 skill 加载
    ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    moved = {}
    for s in SKILLS:
        src, dst = os.path.join(REPO, 'skills', s), os.path.join(dest, s)
        if os.path.lexists(dst) and not remove_link(dst):
            os.makedirs(backup, exist_ok=True)
            moved[s] = os.path.join(backup, f'{s}-{ts}')
            shutil.move(dst, moved[s])
            info(f'旧版本已备份到 {moved[s]}')
        if o['link']:
            info(f'{s} → {link_dir(src, dst)}到 {src}')
        else:
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns(   # 本机文件不从仓库复制（用过 --link 的话仓库里会有）
                '__pycache__', '*.pyc', '.DS_Store', 'config.json', 'libraries.json', 'brand.md', 'brand.md.bak-*', 'brand'))
            info(f'{s} → 已装好')
    for rel in LOCAL:
        s, sub = rel.split('/', 1)
        if s not in moved:
            continue
        old, new = os.path.join(moved[s], *sub.split('/')), os.path.join(dest, s, *sub.split('/'))
        if os.path.exists(old) and not os.path.exists(new):
            os.makedirs(os.path.dirname(new), exist_ok=True)
            (shutil.copytree if os.path.isdir(old) else shutil.copy2)(old, new)
            info(f'保留你原来的设置：{rel}')


def windows_settings(o, dest):
    """Windows：让 Claude Code 里运行的 Python 都用 UTF-8（中文 Windows 默认 GBK，读写中文会报编码错误）。
    写进 Claude Code 的 settings 文件的 env 里，只影响 Claude Code，不改系统设置。"""
    if not IS_WIN:
        return
    claude_dir = os.path.dirname(dest)
    path = os.path.join(claude_dir, 'settings.local.json' if o['project_dir'] else 'settings.json')
    try:
        d = json.load(open(path, encoding='utf-8')) if os.path.exists(path) else {}
    except ValueError:
        warn(f'{path} 格式不对，没有改它。请手动在里面的 "env" 加上 "PYTHONUTF8": "1"')
        return
    if (d.get('env') or {}).get('PYTHONUTF8') == '1':
        return
    if os.path.exists(path):
        shutil.copy2(path, path + '.bak-' + datetime.datetime.now().strftime('%Y%m%d_%H%M%S'))
    d.setdefault('env', {})['PYTHONUTF8'] = '1'
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    info(f'已在 {path} 里设置 PYTHONUTF8=1（Claude Code 里的 Python 读写中文用 UTF-8；原文件已备份）')


# ---------------------------------------------------------------- 4、5

def run_py(args, **kw):
    return subprocess.run([sys.executable] + args, env=dict(os.environ, PYTHONUTF8='1'), **kw).returncode


def main():
    o = parse(sys.argv[1:])
    dest = dest_dir(o)
    print(bold('短视频工具安装'))
    info('一共 5 步：检查基础软件 → 装 Python 组件 → 装进 Claude Code → 检查环境 → 配置向导。')
    if o['project_dir']:
        info(f'装成项目级：以后要在 {os.path.abspath(o["project_dir"])} 里启动 Claude Code，这两个 skill 才能用。')
    check_basics()
    install_deps(o)
    install_skills(o, dest)
    windows_settings(o, dest)

    step('4/5 检查环境')
    if run_py([os.path.join(dest, 'shortvideo-toolkit', 'scripts', 'check_env.py'), '--brief']):
        warn('环境检查没跑完，看上面的报错')

    step('5/5 配置')
    conf = os.path.join(dest, 'shortvideo-toolkit', 'scripts', 'configure.py')
    if not o['config']:
        info(f'跳过（--no-config）。以后运行：{PY} "{conf}"')
    elif o['yes'] or not sys.stdin.isatty():
        args = [conf, '-y'] + (['--projects', o['projects']] if o['projects'] else []) + (['--library', o['library']] if o['library'] else [])
        run_py(args)
        info('')
        info(f'已用默认设置。想一步步设置（包括品牌要求、音效库），运行：{PY} "{conf}"')
    else:
        run_py([conf])
    if o['project_dir']:
        info('')
        info(f'记得：在 {os.path.abspath(o["project_dir"])} 里启动 Claude Code。')


if __name__ == '__main__':
    main()
