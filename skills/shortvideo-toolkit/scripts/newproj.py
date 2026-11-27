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
from svtconf import projects_root

ROOT = projects_root()
SUBS = ['素材', '脚本', '工作', '成片']


def size(p):
    r = subprocess.run(['du', '-sh', p], capture_output=True, text=True)
    return r.stdout.split('\t')[0] if r.returncode == 0 else '?'


def find(name):
    """按名称找已有项目（忽略日期前缀）。"""
    if not os.path.isdir(ROOT):
        return None
    for d in sorted(os.listdir(ROOT), reverse=True):
        if d == name or re.sub(r'^\d{8}_', '', d) == name:
            return os.path.join(ROOT, d)
    return None


def link(proj, srcs):
    for s in srcs:
        s = os.path.abspath(os.path.expanduser(s))
        if not os.path.exists(s):
            print('跳过（不存在）:', s); continue
        dst = os.path.join(proj, '素材', os.path.basename(s.rstrip('/')))
        if os.path.lexists(dst):
            if os.path.realpath(dst) == os.path.realpath(s):
                continue
            base, ext = os.path.splitext(dst)
            i = 2
            while os.path.lexists(f'{base}_{i}{ext}'):
                i += 1
            dst = f'{base}_{i}{ext}'
        os.symlink(s, dst)
        print('素材 ->', s)


def new(name, srcs):
    name = re.sub(r'[\\/:*?"<>|]', '_', name.strip())
    proj = find(name)
    if proj:
        print('项目已存在，继续使用')
    else:
        proj = os.path.join(ROOT, datetime.date.today().strftime('%Y%m%d') + '_' + name)
        for s in SUBS:
            os.makedirs(os.path.join(proj, s), exist_ok=True)
        with open(os.path.join(proj, '项目说明.md'), 'w') as f:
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
        txt = open(note).read()
        add = ''.join(f'- {os.path.abspath(os.path.expanduser(s))}\n' for s in srcs
                      if os.path.exists(os.path.expanduser(s)) and os.path.abspath(os.path.expanduser(s)) not in txt)
        if add:
            i = txt.find('## 文件夹')
            i = len(txt) if i < 0 else i
            head = txt[:i].rstrip('\n') + '\n'
            if head.endswith('## 素材来源\n'):
                head += '\n'
            open(note, 'w').write(head + add + '\n' + txt[i:])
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
            m = re.search(r'- 状态：(.*)', open(n).read())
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
