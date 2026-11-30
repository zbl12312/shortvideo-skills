"""由 clips.json + 模板生成 素材备注.md。

模板（素材索引/素材备注模板.md）里的普通文字原样输出；单独一行的 {{指令 参数=值 ...}} 替换成按 clips.json 生成的表格/详情。
指令：
  {{文件夹表}}                                   每个有素材的文件夹一行：视频条数+总时长 / 图片张数
  {{场景索引 范围=01-09}}                         按 scene 分组的表格，组内按 id 排序
  {{产品索引 范围=01-09 类别=主机,配件,...}}       按 products 分组，组内按质量降序、id 升序；主产品加粗
  {{用途索引 范围=01-09 用途=开场,... 省略前缀=C00}}
  {{片段详情 范围=01-09 拍摄=时间|日期时间 问题=行内|注意行 短名=前缀:正则}}
  {{视频表 文件夹=03_客户现场 短名=DJI:_(\\d{4})_D$}}
  {{图片表 文件夹=02_产品图}}
  {{其余}}                                       上面没有覆盖到的文件夹自动补在这里（新文件夹忘了写进模板时兜底）
  {{数量 文件夹=X 类型=image}}                     行内用：文件夹里的素材数，类型可省略
“范围”按顶层文件夹编号（01-09 表示 01_… 到 09_…）；“文件夹”是相对 素材库/ 的文件夹路径，含其下所有子文件夹。
"""
import json, os, re

STARS = lambda q: '★' * int(q) + '☆' * (5 - int(q))


def num(x):
    return f'{x:.1f}' if isinstance(x, float) else str(x)


def rng(r, unit='s'):
    return f'{num(r[0])}–{num(r[1])}{unit}' if r else ''


def fps(x):
    return f'{x:g}' if isinstance(x, float) else str(x)


def folder_of(c):
    return os.path.dirname(c['path'])


def top_no(c):
    m = re.match(r'(\d+)_', c['path'])
    return int(m.group(1)) if m else None


def parse(line):
    m = re.fullmatch(r'\{\{(\S+)(.*)\}\}', line.strip())
    if not m:
        return None
    args = {}
    for tok in m.group(2).split():
        k, _, v = tok.partition('=')
        args[k] = v
    return m.group(1), args


class Renderer:
    def __init__(self, index_dir):
        self.idx = index_dir
        self.data = json.load(open(os.path.join(index_dir, 'clips.json'), encoding='utf-8'))
        self.clips = self.data['clips']
        self.covered = set()

    # ---------- 选取 ----------
    def pick(self, a, kind=None):
        out = []
        for c in self.clips:
            if kind and c.get('kind', 'video') != kind:
                continue
            if '范围' in a:
                lo, _, hi = a['范围'].partition('-')
                n = top_no(c)
                if n is None or not (int(lo) <= n <= int(hi or lo)):
                    continue
            if '文件夹' in a:
                f = a['文件夹'].rstrip('/') + '/'
                if not c['path'].startswith(f):
                    continue
            out.append(c)
        return out

    def short(self, c, a):
        spec = a.get('短名')
        if not spec:
            return c['id']
        pre, _, pat = spec.partition(':')
        m = re.search(pat, c['id'])
        return pre + m.group(1) if m else c['id']

    # ---------- 各指令 ----------
    def 文件夹表(self, a):
        fs = {}
        for c in self.clips:
            fs.setdefault(folder_of(c), []).append(c)
        rows = ['| 文件夹 | 片段数 | 时长 |', '|---|---|---|']
        for f in sorted(fs):
            cs = fs[f]
            if all(c.get('kind') == 'image' for c in cs):
                rows.append(f'| `{f}/` | {len(cs)} 张 | 图片 |')
            else:
                rows.append(f"| `{f}/` | {len(cs)} | {round(sum(c.get('duration') or 0 for c in cs))}s |")
        return rows

    def 场景索引(self, a):
        cs = self.pick(a, 'video')
        groups = {}
        for c in cs:
            groups.setdefault(c['scene'], []).append(c)
        out = []
        for scene, g in sorted(groups.items(), key=lambda kv: min(c['path'] for c in kv[1])):
            tops = sorted({c['path'].split('/')[0] for c in g})
            out += [f"### {scene}（{len(g)}）· 文件夹 {'、'.join(f'`{t}/`' for t in tops)}", '',
                    '| 片段 | 标题 | 时长 | 建议区间 | 景别 | 运镜 | 质量 |', '|---|---|---|---|---|---|---|']
            for c in sorted(g, key=lambda c: c['id']):
                out.append(f"| [{c['id']}](#{c['id']}) | {c['title']} | {c['duration']:.1f}s | {rng(c.get('best_range'))} | "
                           f"{c.get('shot_size', '')} | {c.get('camera_move', '')} | {c.get('quality', '')} |")
            out.append('')
        return out[:-1]

    def 产品索引(self, a):
        cs = self.pick(a, 'video')
        cats = [x for x in a.get('类别', '').split(',') if x]
        for c in cs:
            for p in c.get('products', []):
                if p not in cats:
                    cats.append(p)
        out = []
        for cat in cats:
            g = sorted([c for c in cs if cat in c.get('products', [])], key=lambda c: (-(c.get('quality') or 0), c['id']))
            if not g:
                continue
            out += [f'### {cat}（{len(g)}）', '', '| 片段 | 标题 | 场景 | 建议区间 | 质量 | 文件 |', '|---|---|---|---|---|---|']
            for c in g:
                t = f"**{c['title']}**" if c['products'][0] == cat else c['title']
                out.append(f"| [{c['id']}](#{c['id']}) | {t} | {c['scene']} | {rng(c.get('best_range'))} | {c.get('quality', '')} | `{c['path']}` |")
            out.append('')
        return out[:-1]

    def 用途索引(self, a):
        cs = self.pick(a, 'video')
        uses = [x for x in a.get('用途', '').split(',') if x]
        for c in cs:
            for u in c.get('use_for', []):
                if u not in uses:
                    uses.append(u)
        pre = a.get('省略前缀', '')
        out = []
        for u in uses:
            g = sorted([c for c in cs if u in c.get('use_for', [])], key=lambda c: (-(c.get('quality') or 0), c['id']))
            if g:
                items = [(c['id'][len(pre):] if pre and c['id'].startswith(pre) else c['id']) + ('★' if (c.get('quality') or 0) >= 4 else '') for c in g]
                out.append(f"- **{u}**（{len(g)}）：{'、'.join(items)}")
        return out

    def 视频表(self, a):
        cs = self.pick(a, 'video')
        out = ['| 片段 | 标题 | 时长 | 建议区间 | 景别 | 质量 |', '|---|---|---|---|---|---|']
        for c in cs:
            q = c.get('quality') or 0
            out.append(f"| [{self.short(c, a)}](#{c['id']}) | {c['title']} | {c['duration']:.1f}s | {rng(c.get('best_range'))} | "
                       f"{c.get('shot_size', '')} | {q}{'★' if q >= 4 else ''} |")
        self.covered.update(c['id'] for c in cs)
        return out

    def _shot(self, c, mode):
        if c.get('recorded_note'):
            return f" ｜ {c['recorded_note']}"
        r = c.get('recorded')
        if not r:
            return ''
        m = re.match(r'(\d{4}-\d\d-\d\d)T(\d\d:\d\d)', r)
        if not m:
            return f' ｜ 拍摄 {r}'
        utc = ' UTC' if r.endswith('Z') else ''
        return f" ｜ 拍摄 {m.group(2) if mode == '时间' else m.group(1) + ' ' + m.group(2)}{utc}"

    def _transcript_lines(self, c):
        t = c.get('transcript')
        if not t:
            return False
        p = os.path.join(self.idx, t)
        try:
            return bool(json.load(open(p, encoding='utf-8')).get('transcript'))
        except Exception:
            return False

    def 片段详情(self, a):
        cs = self.pick(a, 'video')
        mode = a.get('拍摄', '日期时间')
        inline = a.get('问题', '行内') == '行内'
        out = []
        for c in cs:
            b = [f'<a id="{c["id"]}"></a>', f"### {self.short(c, a)} · {c['title']}", '',
                 f"- 文件：`{c['path']}` ｜ {c['duration']:.1f}s ｜ {c['width']}×{c['height']} {fps(c['fps'])}fps{self._shot(c, mode)}",
                 f"- 场景：{c['scene']} ｜ 景别：{c.get('shot_size', '')} ｜ 运镜：{c.get('camera_move', '')} ｜ 人物：{c.get('people', '')} ｜ motion {c.get('motion')}",
                 f"- 内容：{c['description']}"]
            s = f"- 主体：{'、'.join(c.get('subjects', []))}"
            if c.get('products'):
                s += f" ｜ 产品：{'、'.join(c['products'])}"
            b.append(s)
            if c.get('segments'):
                b.append('- 分段：' + '；'.join(f"{num(x['start'])}–{num(x['end'])}s {x['note']}" for x in c['segments']))
            if c.get('speech'):
                sp = c['speech']
                if self._transcript_lines(c):
                    sp += f"，文字稿 `../素材索引/{c['transcript']}`"
                b.append(f'- 声音：{sp}')
            line = f"- 建议区间：**{rng(c.get('best_range'))}** ｜ 用途：{'、'.join(c.get('use_for', []))} ｜ 质量：{STARS(c.get('quality') or 0)}"
            if inline and c.get('issues'):
                line += ' ｜ 问题：' + '、'.join(c['issues'])
            b.append(line)
            if not inline and c.get('issues'):
                b.append('- 注意：' + '；'.join(c['issues']))
            b += [f"- 关键词：{'、'.join(c.get('keywords', []))}", f"- 缩略图：![](../素材索引/{c['strip']})", '']
            out += b
        self.covered.update(c['id'] for c in cs)
        return out[:-1]

    def 图片表(self, a):
        cs = self.pick(a, 'image')
        folder = a.get('文件夹', '').rstrip('/') + '/'
        out = ['| 文件 | 标题 | 尺寸 | 背景 | 质量 | 说明 |', '|---|---|---|---|---|---|']
        for c in cs:
            q = c.get('quality') or 0
            desc = c['description'] + ('；**注意**：' + '；'.join(c['issues']) if c.get('issues') else '')
            out.append(f"| `{c['path'][len(folder):] if c['path'].startswith(folder) else c['path']}` | {c['title']} | "
                       f"{c['width']}×{c['height']} | {c.get('background', '')} | {q}{'★' if q >= 4 else ''} | {desc} |")
        self.covered.update(c['id'] for c in cs)
        return out

    def 其余(self, a):
        rest = [c for c in self.clips if c['id'] not in self.covered]
        out = []
        for f in sorted({folder_of(c) for c in rest}):
            out += [f'### `{f}/`（未写进模板，自动补入）', '']
            if any(c.get('kind', 'video') == 'video' for c in rest if folder_of(c) == f):
                out += self.视频表({'文件夹': f}) + [''] + self.片段详情({'文件夹': f}) + ['']
            if any(c.get('kind') == 'image' for c in rest if folder_of(c) == f):
                out += self.图片表({'文件夹': f}) + ['']
        return out[:-1] if out else []


def count(r, a):
    """{{数量 文件夹=X [类型=image|video]}}：文件夹里的素材数；写了类型就只数这一种（同一个文件夹视频图片都有时用）。"""
    return str(len(r.pick(a, a.get('类型'))))


def render(index_dir, template_path):
    r = Renderer(index_dir)
    lines = open(template_path, encoding='utf-8').read().split('\n')
    # 先渲染除“其余”以外的指令，记录覆盖范围（范围类指令也算覆盖）
    out, deferred = [], None
    for ln in lines:
        p = parse(ln)
        if not p:
            out.append(re.sub(r'\{\{数量 ([^}]*)\}\}', lambda m: count(r, parse('{{x ' + m.group(1) + '}}')[1]), ln))
            continue
        name, args = p
        if name == '其余':
            deferred = len(out)
            out.append(None)
            continue
        fn = getattr(r, name, None)
        if fn is None:
            raise SystemExit(f'模板里有未知指令：{ln.strip()}')
        out += fn(args)
    rest = [c['id'] for c in r.clips if c['id'] not in r.covered]
    if deferred is not None:
        out[deferred:deferred + 1] = r.其余({})
    elif rest:
        out += ['', '## 未写进模板的素材（自动补入）', ''] + r.其余({})
    return '\n'.join(out), rest
