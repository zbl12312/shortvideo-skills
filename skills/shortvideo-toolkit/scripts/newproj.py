"""项目文件夹：每条视频的所有产出（脚本、中间文件、成片）都放在同一个项目文件夹里，用户不用时整个删掉即可。
根目录读 ../config.json 的 projects（默认 ~/短视频项目/，环境变量 SVT_PROJECTS 优先）。项目名 = 日期_名称，如 20261028_新品开箱。

用法：python3 newproj.py 名称 [素材路径 ...]   # 新建；同名项目已存在则直接复用（继续做）
      python3 newproj.py list                 # 列出已有项目、大小、状态
输出最后一行是项目绝对路径。

结构：
  素材/   用户本次素材的软链接（不复制大文件，不改原文件）
  脚本/   scene 脚本、剪辑表、文案草稿等你写的代码和文本
  工作/   转码、音频、帧、单帧样张、联系表等中间文件（可随时清空）
  成片/   交付文件：成片、封面、无配乐版、发布文案
  项目说明.md  做什么、哪天建的、素材来源、当前进度
"""
import datetime, os, re, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compat
from svtconf import projects_root

ROOT = projects_root()
SUBS = ['素材', '脚本', '工作', '成片']


def size(p):
    """项目自己占的空间。素材/ 里只是链接，不算。"""
    tot = 0
    for dp, dns, fns in os.walk(p):
        if dp == p:
            dns[:] = [d for d in dns if d != '素材']
        for f in fns:
            fp = os.path.join(dp, f)
            if not os.path.islink(fp):
                try:
                    tot += os.path.getsize(fp)
                except OSError:
                    pass
    for unit in ('B', 'K', 'M', 'G'):
        if tot < 1024 or unit == 'G':
            return f'{tot:.0f}{unit}' if unit in ('B', 'K') else f'{tot:.1f}{unit}'
        tot /= 1024


def find(name):
    """按名称找已有项目（忽略日期前缀）。"""
    if not os.path.isdir(ROOT):
        return None
    for d in sorted(os.listdir(ROOT), reverse=True):
        if d == name or re.sub(r'^\d{8}_', '', d) == name:
            return os.path.join(ROOT, d)
    return None


def free_name(dst, target):
    """dst 已被别的东西占用时加序号；已经指向 target 就返回 None（不用再链接）。"""
    if os.path.lexists(dst) and os.path.realpath(dst) == os.path.realpath(target):
        return None
    base, ext = os.path.splitext(dst)
    i, cand = 2, dst
    while os.path.lexists(cand):
        cand = f'{base}_{i}{ext}'
        i += 1
    return cand


def junction(src_dir, dst):
    import _winapi                       # Windows 自带；目录联接不需要管理员权限，也能跨盘
    _winapi.CreateJunction(src_dir, dst)


def link_one(s, mat):
    """把素材 s 放进 素材/ 文件夹，不复制大文件。
    macOS / Linux 用符号链接。Windows 普通用户没有建符号链接的权限（除非打开了「开发人员模式」），依次退到：
    文件：硬链接（同一个盘，不占空间）→ 把文件所在的文件夹做成目录联接（跨盘也行）→ 实在不行才复制；文件夹：目录联接。"""
    dst = free_name(os.path.join(mat, os.path.basename(s.rstrip('/\\'))), s)
    if dst is None:
        return
    try:
        os.symlink(s, dst, target_is_directory=os.path.isdir(s))
        print('素材 ->', s)
        return
    except (OSError, NotImplementedError):
        if not compat.IS_WIN:
            raise
    if os.path.isdir(s):
        try:
            junction(s, dst)
            print('素材 ->', s, '（目录联接）')
            return
        except OSError:
            pass
    else:
        try:
            os.link(s, dst)
            print('素材 ->', s, '（硬链接，不占额外空间）')
            return
        except OSError:
            pass
        parent = os.path.dirname(s)
        jd = free_name(os.path.join(mat, os.path.basename(parent.rstrip('/\\')) or 'source'), parent)
        try:
            if jd is not None:
                junction(parent, jd)
            jd = jd or os.path.join(mat, os.path.basename(parent.rstrip('/\\')))
            print('素材 ->', s, f'（不在同一个盘，已把它所在的文件夹联接进来：{os.path.join(jd, os.path.basename(s))}）')
            return
        except OSError:
            pass
    import shutil
    (shutil.copytree if os.path.isdir(s) else shutil.copy2)(s, dst)
    mb = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(dst) for f in fs) if os.path.isdir(dst) else os.path.getsize(dst)
    print('素材 ->', s, f'（无法建立链接，已复制一份，占用 {mb / 1e6:.0f} MB。在 Windows 设置里打开「开发人员模式」后就能直接链接）')


def link(proj, srcs):
    mat = os.path.join(proj, '素材')
    for s in srcs:
        s = os.path.abspath(os.path.expanduser(s))
        if not os.path.exists(s):
            print('跳过（不存在）:', s); continue
        link_one(s, mat)


def new(name, srcs):
    name = re.sub(r'[\\/:*?"<>|]', '_', name.strip())
    proj = find(name)
    if proj:
        print('项目已存在，继续使用')
    else:
        proj = os.path.join(ROOT, datetime.date.today().strftime('%Y%m%d') + '_' + name)
        for s in SUBS:
            os.makedirs(os.path.join(proj, s), exist_ok=True)
        with open(os.path.join(proj, '项目说明.md'), 'w', encoding='utf-8') as f:
            f.write(f'# {name}\n\n- 建立：{datetime.datetime.now():%Y-%m-%d %H:%M}\n- 需求：\n- 状态：进行中\n\n'
                    '## 素材来源\n\n'
                    '## 文件夹\n\n- 素材/ 原素材的快捷方式（删掉不影响原文件）\n- 脚本/ 制作脚本和文案\n'
                    '- 工作/ 中间文件，可随时清空\n- 成片/ 交付文件\n\n'
                    '整个文件夹不用了可以直接删除，不会影响原素材和公共素材库。\n')
    for s in SUBS:
        os.makedirs(os.path.join(proj, s), exist_ok=True)
    link(proj, srcs)
    if srcs:
        note = os.path.join(proj, '项目说明.md')
        txt = open(note, encoding='utf-8').read()
        add = ''.join(f'- {os.path.abspath(os.path.expanduser(s))}\n' for s in srcs
                      if os.path.exists(os.path.expanduser(s)) and os.path.abspath(os.path.expanduser(s)) not in txt)
        if add:
            i = txt.find('## 文件夹')
            i = len(txt) if i < 0 else i
            head = txt[:i].rstrip('\n') + '\n'
            if head.endswith('## 素材来源\n'):
                head += '\n'
            open(note, 'w', encoding='utf-8').write(head + add + '\n' + txt[i:])
    print(proj)


def ls():
    if not os.path.isdir(ROOT):
        print('还没有项目：', ROOT); return
    for d in sorted(os.listdir(ROOT)):
        p = os.path.join(ROOT, d)
        if not os.path.isdir(p) or d.startswith('.'):
            continue
        st = '?'
        n = os.path.join(p, '项目说明.md')
        if os.path.exists(n):
            m = re.search(r'- 状态：(.*)', open(n, encoding='utf-8').read())
            st = m.group(1).strip() if m else '?'
        out = len([f for f in os.listdir(os.path.join(p, '成片')) if not f.startswith('.')]) if os.path.isdir(os.path.join(p, '成片')) else 0
        print(f'{d}  {size(p)}  状态:{st}  成片:{out} 个')
    print('根目录:', ROOT)


if __name__ == '__main__':
    a = sys.argv[1:]
    if not a:
        print(__doc__); sys.exit(1)
    if a[0] == 'list':
        ls()
    else:
        new(a[0], a[1:])
