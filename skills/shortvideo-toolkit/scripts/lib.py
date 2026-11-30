"""公共素材库入口：读取 library/libraries.json 登记的素材库，列出或检索素材。
用法：python3 lib.py list
      python3 lib.py search 关键词1 [关键词2 ...] [--kind video|image] [--scene 场景] [--min-quality 4] [--json]
      python3 lib.py kb [关键词1 关键词2 ...]   知识库（文字资料）：不带关键词列出文件，带关键词列出同时含这些词的行
      python3 lib.py sfx [关键词 ...] [筛选] [--project 项目目录] [--n 8] [--page 2] [--sheet 输出.jpg] [--fresh] [--json]
          音效检索（登记表里 kind=audio 的库）。关键词任一命中即算，命中越多越靠前；同档内按项目打乱，不固定给"第一名"。
          筛选（逗号分隔多个取值）：--cat 分类  --len 极短,短,中,长,很长  --bright 闷,中,亮  --attack 瞬间,快,渐入
                --texture 噪声感,混合,音调感  --type 单次,多段,持续,音乐  --max-dur 秒（有效长度）  --hits 多段文件只看段数≥N
          --project 给了时：近 5 个项目用过的音效标"近期用过"，--fresh 直接排除；--sheet 把候选的波形/频谱图拼成一张图（放项目 工作/ 里）
登记表为空时直接提示"未接入素材库"。环境变量 SVT_LIBRARIES 可指定另一份登记表（测试用）。索引格式见 ../library/README.md。
"""
import json, os, sys
import compat  # noqa: F401  跨平台：Windows 上输出用 UTF-8

REG = os.environ.get('SVT_LIBRARIES') or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'library', 'libraries.json')


def libraries():
    if not os.path.exists(REG):
        return []
    return json.load(open(REG, encoding='utf-8')).get('libraries', [])


def load(lib):
    """返回 (可用?, clips 列表)；每条 clip 附带绝对路径 abs。"""
    if not (os.path.isdir(lib.get('root', '')) and os.path.isfile(lib.get('index', ''))):
        return False, []
    d = json.load(open(lib['index'], encoding='utf-8'))
    clips = d.get('clips', d if isinstance(d, list) else [])
    for c in clips:
        c['abs'] = os.path.join(lib['root'], c['path'])
        if c.get('strip'):
            c['strip_abs'] = os.path.join(os.path.dirname(lib['index']), c['strip'])
        c['_lib'] = lib['name']
    return True, clips


def kb_files(lib):
    """知识库里的文字资料（.md/.txt），README.md 排最前；文件夹不存在时返回空列表。"""
    root = lib.get('knowledge', '')
    out = []
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if not d.startswith('.'))
        out += [os.path.join(dp, f) for f in sorted(fns) if not f.startswith('.') and f.endswith(('.md', '.txt'))]
    return sorted(out, key=lambda f: (os.path.basename(f) != 'README.md', f))


def _text(c):
    out = []
    for k, v in c.items():
        if k in ('abs', 'strip', 'strip_abs'):
            continue
        out += [str(x) for x in v] if isinstance(v, list) else [str(v)]
    return ' '.join(out).lower()


def main():
    args = sys.argv[1:]
    libs = libraries()
    if not libs:
        print('未接入素材库（library/libraries.json 为空）')
        return
    cmd = args.pop(0) if args else 'list'
    if cmd == 'list':
        for lb in libs:
            ok, clips = load(lb)
            print(f"{lb['name']}  {'可用' if ok else '不可用（盘未挂载或路径失效）'}  {len(clips)} 条  {lb.get('note', '')}")
            print(f"    root={lb.get('root')}\n    index={lb.get('index')}")
            if ok:
                kinds = {}
                for c in clips:
                    kinds[c.get('kind', 'video')] = kinds.get(c.get('kind', 'video'), 0) + 1
                print('    ' + '  '.join(f'{k}:{v}' for k, v in kinds.items()))
            if lb.get('knowledge'):
                docs = [f for f in kb_files(lb) if os.path.basename(f) != 'README.md']
                print(f"    knowledge={lb['knowledge']}  {len(docs)} 份文档（目录与使用须知见 README.md）")
        return
    if cmd == 'kb':
        kws = [a.lower() for a in args]
        n = 0
        for lb in libs:
            if not lb.get('knowledge'):
                continue
            files = kb_files(lb)
            if not files:
                print(f"[跳过] {lb['name']} 知识库不可用", file=sys.stderr)
                continue
            for f in files:
                if not kws:
                    print(f'[{lb["name"]}] {f}')
                    n += 1
                    continue
                for i, ln in enumerate(open(f, encoding='utf-8', errors='replace'), 1):
                    if all(k in ln.lower() for k in kws):
                        print(f'{f}:{i}: {ln.strip()[:160]}')
                        n += 1
        print(f'共 {n} {"份" if not kws else "行"}（使用须知见知识库 README.md）')
        return
    if cmd == 'search':
        opt = {'--scene': None, '--min-quality': None, '--kind': None}
        as_json = '--json' in args
        args = [a for a in args if a != '--json']
        for k in list(opt):
            if k in args:
                i = args.index(k); opt[k] = args[i + 1]; del args[i:i + 2]
        kws = [a.lower() for a in args]
        hits = []
        for lb in libs:
            ok, clips = load(lb)
            if not ok:
                print(f"[跳过] {lb['name']} 不可用", file=sys.stderr)
                continue
            for c in clips:
                if opt['--scene'] and opt['--scene'] not in str(c.get('scene', '')) + c.get('path', ''):
                    continue
                if opt['--kind'] and c.get('kind', 'video') != opt['--kind']:
                    continue
                if not opt['--kind'] and c.get('kind') == 'audio':
                    continue
                if opt['--min-quality'] and (c.get('quality') or 0) < float(opt['--min-quality']):
                    continue
                t = _text(c)
                if all(k in t for k in kws):
                    hits.append(c)
        if as_json:
            print(json.dumps(hits, ensure_ascii=False, indent=1))
            return
        for c in hits:
            ok = '' if os.path.exists(c['abs']) else '  [文件缺失]'
            if c.get('kind') == 'audio':
                info = f"音效 {c.get('duration')}s [{c.get('category')}]（详细检索用 lib.py sfx）"
            elif c.get('kind') == 'image':
                info = f"图片 {c.get('width')}x{c.get('height')} 背景:{c.get('background')}"
            else:
                info = f"视频 {c.get('duration', '?')}s best={c.get('best_range')}"
            print(f"[{c['_lib']}] {c.get('title', c.get('id', ''))}  {info}  q={c.get('quality')}{ok}\n    {c['abs']}")
        print(f'共 {len(hits)} 条')

    if cmd == 'sfx':
        sfx_main(libs, args)


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from svtconf import projects_root

PROJECTS = projects_root()
FILTERS = {'--cat': None, '--len': '长度', '--bright': '明暗', '--attack': '起音', '--texture': '质地', '--type': '类型'}


def recent_use(project, k=5):
    """近 k 个项目（按项目文件夹名倒序，不含当前项目）用过的音效：{id: [项目名]}。数据来自各项目的 工作/sfx/used.json。"""
    cur = os.path.basename(os.path.abspath(project)) if project else None
    out = {}
    if not os.path.isdir(PROJECTS):
        return out
    projs = [d for d in sorted(os.listdir(PROJECTS), reverse=True)
             if d != cur and os.path.isfile(os.path.join(PROJECTS, d, '工作', 'sfx', 'used.json'))][:k]
    for d in projs:
        for u in json.load(open(os.path.join(PROJECTS, d, '工作', 'sfx', 'used.json'), encoding='utf-8')).get('used', []):
            out.setdefault(u['id'], [])
            if d not in out[u['id']]:
                out[u['id']].append(d)
    return out


def sfx_main(libs, args):
    import random
    opt = {k: None for k in list(FILTERS) + ['--max-dur', '--hits', '--project', '--n', '--page', '--sheet', '--seed']}
    flags = {f: f in args for f in ('--fresh', '--json')}
    args = [a for a in args if a not in flags]
    for k in list(opt):
        if k in args:
            i = args.index(k); opt[k] = args[i + 1]; del args[i:i + 2]
    kws = [a.lower() for a in args]
    pool = []
    for lb in libs:
        if lb.get('kind') != 'audio':
            continue
        ok, clips = load(lb)
        if not ok:
            print(f"[跳过] {lb['name']} 不可用（盘未挂载？）——可以全部改用合成", file=sys.stderr)
            continue
        idir = os.path.dirname(lb['index'])
        for c in clips:
            c['wave_abs'] = os.path.join(idir, c.get('wave', ''))
        pool += clips
    recent = recent_use(opt['--project'])
    hits = []
    for c in pool:
        L = c.get('labels', {})
        if opt['--cat'] and c.get('category') not in opt['--cat'].split(','):
            continue
        if any(opt[f] and L.get(lab) not in opt[f].split(',') for f, lab in FILTERS.items() if lab):
            continue
        if opt['--max-dur'] and c.get('active', 0) > float(opt['--max-dur']):
            continue
        if opt['--hits'] and c.get('n_hits', 1) < int(opt['--hits']):
            continue
        if flags['--fresh'] and c['id'] in recent:
            continue
        score = sum(1 for k in kws if k in (c.get('title', '') + ' ' + c.get('category', '') + ' ' + ' '.join(c.get('keywords', []))).lower())
        if kws and not score:
            continue
        hits.append((score, c))
    seed = opt['--seed'] or (os.path.basename(os.path.abspath(opt['--project'])) if opt['--project'] else None)
    rnd = random.Random(f"{seed}|{' '.join(kws)}") if seed else random.Random()
    rnd.shuffle(hits)
    hits.sort(key=lambda h: -h[0])
    n, page = int(opt['--n'] or 8), int(opt['--page'] or 1)
    show = [c for _, c in hits[(page - 1) * n:page * n]]
    if flags['--json']:
        print(json.dumps(show, ensure_ascii=False, indent=1))
        return
    for c in show:
        L = c.get('labels', {})
        lab = ' '.join(L.get(k, '') for k in ('类型', '长度', '明暗', '起音', '质地'))
        multi = f" {c.get('n_hits')}段" if c.get('n_hits', 1) > 1 else ''
        warn = f"  [近期用过：{'、'.join(recent[c['id']])}]" if c['id'] in recent else ''
        iss = f"  问题：{'；'.join(c['issues'])}" if c.get('issues') else ''
        print(f"{c['id']}  [{c.get('category')}] {c.get('title')}  有效 {c.get('active')}s{multi}  {lab}"
              f"  峰@{c.get('peak_t')}s 重心 {c.get('centroid')}Hz{warn}{iss}\n    {c['abs']}")
    print(f"共 {len(hits)} 条匹配，显示第 {page} 页 {len(show)} 条（--n / --page 翻看；同档顺序按项目打乱）")
    if opt['--sheet'] and show:
        sfx_sheet(show, opt['--sheet'], recent)


def sfx_sheet(clips, dst, recent):
    import cv2
    compat.cv2_unicode_paths()
    import numpy as np
    from layers import find_font, text_layer, over
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    fpath, fidx = find_font('音效近期用过类型')
    tiles = []
    for c in clips:
        t = np.full((150, 340, 3), 16, np.uint8)
        w = cv2.imread(c['wave_abs']) if os.path.exists(c['wave_abs']) else None
        if w is not None:
            t[44:144, 10:330] = w
        L = c.get('labels', {})
        l1 = f"{c['id']}{'  *近期用过' if c['id'] in recent else ''}"
        l2 = f"{c.get('active')}s {L.get('类型', '')} {L.get('明暗', '')} {L.get('起音', '')} {L.get('质地', '')}"
        tf = t.astype(np.float32)
        over(tf, text_layer(l1, fpath, 15, (255, 255, 255), index=fidx), 10, 4)
        over(tf, text_layer(l2, fpath, 14, (190, 190, 190), index=fidx), 10, 24)
        tiles.append(tf.astype(np.uint8))
    cols = 2
    while len(tiles) % cols:
        tiles.append(np.full_like(tiles[0], 16))
    rows = [np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)]
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    cv2.imwrite(dst, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 92])
    print('->', dst, '（上：波形，红线最响点、绿线各段开头；下：对数频谱 60Hz~16k）')


if __name__ == '__main__':
    main()
