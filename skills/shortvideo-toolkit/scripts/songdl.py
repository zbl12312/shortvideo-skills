"""在线找歌渠道：通过本机 go-music-dl 服务，在网易云/QQ/酷狗/酷我/咪咕/汽水/千千/JOOX/Jamendo/Bilibili 等平台
搜歌、搜歌单、看榜单，检测能拿到完整版还是试听片段，下载到项目里，并记下用了什么（给发前确认）。
找歌方法和各平台的实测情况见 ../docs/在线找歌.md（用这个脚本前先读）。

服务：~/music-dl 下的 go-music-dl（数据目录是相对路径，必须在那里启动）。任何命令发现服务不在线都会自动拉起。
条目引用写成 平台:id（如 netease:1958384591）。search / playlist / toplist 打印出来的条目会缓存在
~/music-dl/songdl_cache.json，之后 check / lyric / get 直接用 平台:id；没搜过的条目要先 search。

命令：
  python3 songdl.py status                                  服务是否在线（不在线就拉起）
  python3 songdl.py search "<关键词>" [--sources netease,kugou] [--type song|playlist] [--n 20] [--json]
        song：单曲（默认搜 netease,kugou,kuwo,migu,soda）；playlist：歌单（默认 netease,kugou），打印歌单名、曲目数、创建者、简介。
        平台搜索只匹配标题和歌手名，不懂风格：风格词、视频用途词要拿去搜歌单。
  python3 songdl.py playlist <平台:歌单id> [--n 0] [--json]  歌单里的歌（一次取全，最多 500 首；--n 只打印前 n 首）
  python3 songdl.py toplists [--sources netease,kugou,qq]    列出榜单（平台:榜单id 和榜单名）
  python3 songdl.py toplist <平台:榜单id> [--n 0] [--json]   榜单里的歌
  python3 songdl.py crowd [<平台:歌单id> ...] [--q "关键词" --q ...] [--sources netease,kugou] [--per 3] [--min 2] [--n 30] [--json]
        多歌单交叉：每首歌出现在几个不同歌单里（同一个歌单被多个关键词搜到只算一次）。--q 先搜歌单，每个关键词每个平台取前 --per 个。
        只输出计数，不排名、不推荐。共识只在同一个场景里算才有意义（见文档）。
  python3 songdl.py check <平台:id> ... [--json]            完整 / 试听（实际约多少秒）/ 拿不到（原因）
  python3 songdl.py lyric <平台:id> [--raw]                 歌词信号：平台标注纯音乐 / 没拿到歌词 / 有词 N 行，--raw 打印整份 LRC
  python3 songdl.py get <平台:id> ... --project <项目> --use "用途" [--no-trial] [--no-switch]
        下载到 <项目>/工作/music/下载/，旁边放同名 .json 侧车，写进 工作/music/used.json。
        先要完整版；拿不到时默认（1）同一条目的试听片段（2）换平台找同名同歌手的条目。换平台找到的不一定是原版：
        会打印歌手是否一致、时长差、曲名里的版本词，判断交给你。下载后用 ffprobe 自检实际时长和码率。
  python3 songdl.py info <音频文件>                          实际时长、码率、首尾是淡入淡出还是硬切、粗能量曲线和最响段；BPM / 小节 / drop 用 beats.py
  python3 songdl.py audition <项目>                          生成 工作/music/试听.html（本项目下载的歌，逐条可点播放），请用户听
  python3 songdl.py used <项目>                              列出本项目用过的在线曲目（来源、类型、授权、用途），给发前确认用

授权：音乐平台下载的曲子没有公开发布授权，侧车和 used.json 里都写明"授权待确认"，用了就进发前确认。
"""
import datetime, html, json, os, re, subprocess, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
import compat  # noqa: F401  跨平台：Windows 上输出用 UTF-8

HOME = os.path.expanduser(os.environ.get('SONGDL_HOME', '~/music-dl'))
BIN = os.environ.get('SONGDL_BIN') or os.path.expanduser('~/.local/bin/music-dl' + ('.exe' if compat.IS_WIN else ''))
PORT = os.environ.get('SONGDL_PORT', '8080')
BASE = f'http://localhost:{PORT}/music'
CACHE = os.path.join(HOME, 'songdl_cache.json')
SONG_SOURCES = ['netease', 'kugou', 'kuwo', 'migu', 'soda']
LIST_SOURCES = ['netease', 'kugou']
LICENSE = '商业版权曲（音乐平台下载）：公开发布授权待确认'
VERSION_WORDS = re.compile(r'sped\s*up|slowed|reverb|nightcore|\d\.\d+x|变速|降调|升调|dj版|dj |网友|改编|翻唱|翻自|cover|'
                           r'live|现场|remix|bootleg|karaoke|伴奏|instrumental|tribute|acoustic|demo|edit|mix\b', re.I)
CARD = re.compile(r'<li class="song-card"(.*?)>', re.S)
PLCARD = re.compile(r'<button [^>]*data-external-id=[^>]*>', re.S)
ATTR = re.compile(r'data-([a-z-]+)=(?:"([^"]*)"|\'([^\']*)\')')


# ---------------------------------------------------------------- 服务
def _alive():
    try:
        return urllib.request.urlopen(BASE + '/healthz', timeout=3).status == 200
    except Exception:
        return False


def ensure():
    if _alive():
        return
    if not os.path.exists(BIN):
        raise SystemExit(f'找不到 go-music-dl 程序：{BIN}（可用环境变量 SONGDL_BIN 指定）')
    os.makedirs(HOME, exist_ok=True)
    log = open(os.path.join(HOME, 'web.log'), 'a', encoding='utf-8')
    subprocess.Popen([BIN, 'web', '--port', PORT, '--no-browser'], cwd=HOME, stdout=log, stderr=log, start_new_session=True)
    for _ in range(40):
        time.sleep(0.25)
        if _alive():
            print(f'已在 {HOME} 拉起服务：{BASE}', file=sys.stderr)
            return
    raise SystemExit(f'服务没起来，看 {HOME}/web.log（端口 {PORT} 可能被占用）')


def get(path, timeout=90, **params):
    ensure()
    url = BASE + path + '?' + urllib.parse.urlencode(params, doseq=True)
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


# ---------------------------------------------------------------- 解析和缓存
def _attrs(s):
    return {k: html.unescape(a or b) for k, a, b in ATTR.findall(s)}


def _song(d):
    return {'ref': f"{d.get('source')}:{d.get('id')}", 'id': d.get('id', ''), 'source': d.get('source', ''),
            'name': d.get('name', ''), 'artist': d.get('artist', ''), 'album': d.get('album', ''),
            'duration': int(d.get('duration') or 0), 'cover': d.get('cover', ''), 'extra': d.get('extra', '')}


def songs_from(body):
    return [_song(_attrs(m.group(1))) for m in CARD.finditer(body.decode('utf-8', 'replace'))]


def _load_cache():
    try:
        return json.load(open(CACHE, encoding='utf-8'))
    except Exception:
        return {}


def remember(songs):
    c = _load_cache()
    for s in songs:
        c[s['ref']] = s
    os.makedirs(HOME, exist_ok=True)
    json.dump(c, open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False)


def lookup(ref):
    s = _load_cache().get(ref)
    if not s:
        raise SystemExit(f'没有 {ref} 的条目信息：先用 search / playlist / toplist 把它搜出来')
    return s


def _split(ref):
    if ':' not in ref:
        raise SystemExit(f'条目要写成 平台:id，收到：{ref}')
    return ref.split(':', 1)


def search_songs(q, sources=None):
    body = get('/search', q=q, type='song', sources=sources or SONG_SOURCES, page_size=500)
    out = songs_from(body)
    remember(out)
    return out


def search_playlists(q, sources=None):
    body = get('/search', q=q, type='playlist', sources=sources or LIST_SOURCES, page_size=500).decode('utf-8', 'replace')
    out = []
    for m in PLCARD.finditer(body):
        d = _attrs(m.group(0))
        if d.get('content-type', 'playlist') != 'playlist':
            continue
        out.append({'ref': f"{d.get('source')}:{d.get('external-id')}", 'name': d.get('name', ''),
                    'tracks': int(d.get('track-count') or 0), 'creator': d.get('creator', ''),
                    'desc': re.sub(r'\s+', ' ', d.get('description', ''))[:80], 'link': d.get('link', '')})
    return out


def playlist_songs(ref):
    src, pid = _split(ref)
    out = songs_from(get('/playlist', id=pid, source=src, page_size=500))
    remember(out)
    return out


def toplist_songs(ref):
    src, tid = _split(ref)
    out = songs_from(get('/toplist_songs', source=src, toplist_id=tid, page_size=500))
    remember(out)
    return out


def toplists(sources):
    body = get('/toplists', sources=sources).decode('utf-8', 'replace')
    seen, out = set(), []
    for l in re.findall(r'toplist_songs\?[^"\']+', body):
        q = urllib.parse.parse_qs(html.unescape(l).split('?', 1)[1])
        ref = f"{q.get('source', [''])[0]}:{q.get('toplist_id', [''])[0]}"
        if ref not in seen:
            seen.add(ref); out.append({'ref': ref, 'name': q.get('toplist_name', [''])[0]})
    return out


# ---------------------------------------------------------------- 检测
def _kbps(s):
    m = re.match(r'(\d+)', s or '')
    return int(m.group(1)) if m else 0


def _mb(s):
    m = re.match(r'([\d.]+)\s*MB', s or '')
    return float(m.group(1)) if m else 0.0


def check(s):
    """{'kind': full|trial|none, 'reason', 'bitrate', 'size', 'est_s'}。
    码率是服务按"文件大小 ÷ 列表时长"算的：试听片段会显示异常低的码率，按 128k 估算实际秒数。"""
    try:
        i = json.loads(get('/inspect', timeout=60, id=s['id'], source=s['source'], duration=s['duration'], extra=s['extra']))
    except Exception as e:
        return {'kind': 'none', 'reason': f'检测出错：{str(e)[:60]}'}
    if not i.get('valid'):
        return {'kind': 'none', 'reason': i.get('reason') or i.get('status') or '未知'}
    k, mb = _kbps(i.get('bitrate')), _mb(i.get('size'))
    est = round(mb * 8 * 1024 / 128) if mb else None
    trial = (0 < k < 90) or (0 < s['duration'] <= 61)
    return {'kind': 'trial' if trial else 'full', 'bitrate': i.get('bitrate'), 'size': i.get('size'),
            'est_s': (est if (k and k < 90) else s['duration']) if trial else None, 'reason': ''}


def _norm_artist(a):
    a = unicodedata.normalize('NFKC', a or '').lower()
    return [re.sub(r'[^\w]+', '', x) for x in re.split(r'[、/&,，;]|\bfeat\.?|\bx\b', a) if re.sub(r'[^\w]+', '', x)]


def _norm_title(n):
    n = unicodedata.normalize('NFKC', n or '').lower()
    return re.sub(r'[^\w]+', '', re.sub(r'[\(（\[【].*?[\)）\]】]', '', n))


def identity(orig, cand):
    """候选和原条目是不是同一首：歌手是否一致、时长差、曲名里的版本词（只陈述事实）。"""
    oa, ca = _norm_artist(orig['artist']), _norm_artist(cand['artist'])
    same_artist = bool(oa and ca and (oa[0] in ca or any(a in oa for a in ca)))
    words = sorted({w.lower().strip() for w in VERSION_WORDS.findall(cand['name'] + ' ' + cand['artist'])}
                   - {w.lower().strip() for w in VERSION_WORDS.findall(orig['name'] + ' ' + orig['artist'])})
    dd = cand['duration'] - orig['duration'] if orig['duration'] and cand['duration'] else None
    return {'same_artist': same_artist, 'dur_diff': dd, 'version_words': words,
            'same_title': _norm_title(orig['name']) == _norm_title(cand['name'])}


def describe_identity(idt):
    parts = ['歌手一致' if idt['same_artist'] else '歌手不一致']
    if idt['dur_diff'] is not None:
        parts.append(f"时长差 {idt['dur_diff']:+d}s")
    if not idt['same_title']:
        parts.append('曲名不同')
    if idt['version_words']:
        parts.append('版本词：' + '/'.join(idt['version_words']))
    return '，'.join(parts)


def lyric_signal(s):
    try:
        l = get('/lyric', timeout=60, id=s['id'], source=s['source'], name=s['name'], artist=s['artist'], extra=s['extra']).decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return '没拿到歌词（只说明没有歌词数据，不说明是纯音乐）', ''
    except Exception as e:
        return f'歌词接口出错：{str(e)[:60]}', ''
    if '纯音乐，请欣赏' in l:
        return '平台标注纯音乐（网易云"纯音乐，请欣赏"）', l
    if l.strip() == '[00:00.00] 纯音乐 / 无歌词':
        return '没拿到歌词（这是 go-music-dl 的兜底文案，不说明是纯音乐）', l
    body = [x for x in l.splitlines() if re.match(r'\s*\[\d', x) and not re.search(r'作[词曲]|编曲|制作|混音|监制|录音|lyrics by|composed by', x, re.I)]
    text = [re.sub(r'\[[^\]]*\]', '', x).strip() for x in body]
    text = [t for t in text if t]
    rep = len(text) - len(set(text))
    return f'有词 {len(text)} 行（其中重复 {rep} 行；有词不代表有人声，可能是网友填词）', l


# ---------------------------------------------------------------- 下载
def _ffprobe(p):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration,bit_rate,format_name', '-of', 'json', p],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    try:
        f = json.loads(r.stdout)['format']
        return float(f.get('duration', 0)), round(int(f.get('bit_rate', 0)) / 1000), f.get('format_name', '')
    except Exception:
        return 0.0, 0, ''


def _safe(s):
    return re.sub(r'[\\/:*?"<>|\n\r\t]+', '_', s).strip(' ._')[:80] or 'untitled'


def _project(p):
    p = os.path.abspath(os.path.expanduser(p))
    if not os.path.isdir(p):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from svtconf import projects_root
        root = projects_root()
        hits = [os.path.join(root, d) for d in sorted(os.listdir(root), reverse=True) if p.split(os.sep)[-1] in d] if os.path.isdir(root) else []
        if not hits:
            raise SystemExit(f'找不到项目：{p}（先用 newproj.py 建项目）')
        p = hits[0]
    return p


def _download(s, dst_dir, kind):
    data = get('/download', timeout=300, id=s['id'], source=s['source'], name=s['name'], artist=s['artist'], extra=s['extra'], stream='1')
    head = data[:12]
    ext = '.mp3' if head[:3] == b'ID3' or head[:2] in (b'\xff\xfb', b'\xff\xf3', b'\xff\xf2') else \
          '.m4a' if head[4:8] == b'ftyp' else '.flac' if head[:4] == b'fLaC' else '.ogg' if head[:4] == b'OggS' else '.audio'
    tag = '' if kind == 'full' else '_试听'
    base = _safe(f"{s['artist']} - {s['name']}{tag}")
    path = os.path.join(dst_dir, base + ext)
    n = 2
    while os.path.exists(path):
        path = os.path.join(dst_dir, f'{base}_{n}{ext}'); n += 1
    open(path, 'wb').write(data)
    return path


def _alternatives(s):
    title = re.sub(r'[\(（].*?[\)）]', '', s['name']).strip()
    q = title + ' ' + (_norm_artist(s['artist']) or [''])[0]
    try:
        res = search_songs(q, ['netease', 'kugou', 'kuwo', 'migu', 'soda', 'qianqian', 'joox'])
    except Exception:
        return []
    cands = [c for c in res if c['ref'] != s['ref'] and _norm_title(s['name'])[:6] in _norm_title(c['name'])]
    cands.sort(key=lambda c: (not identity(s, c)['same_artist'], bool(identity(s, c)['version_words']),
                              abs(identity(s, c)['dur_diff'] or 999)))
    return cands[:8]


def _switch_label(orig, alt):
    return ('换条目（同平台）：' if alt['source'] == orig['source'] else f"换平台（{alt['source']}）：")


def cmd_get(refs, project, use, allow_trial=True, allow_switch=True):
    proj = _project(project)
    dst = os.path.join(proj, '工作', 'music', '下载'); os.makedirs(dst, exist_ok=True)
    used_p = os.path.join(proj, '工作', 'music', 'used.json')
    used = json.load(open(used_p, encoding='utf-8')) if os.path.exists(used_p) else {'used': []}
    for ref in refs:
        s = lookup(ref)
        tried = []
        pick, info, note = None, None, ''
        c = check(s); tried.append((s, c))
        if c['kind'] == 'full':
            pick, info = s, c
        else:
            alts = _alternatives(s) if allow_switch else []
            for a in alts:
                ca = check(a); tried.append((a, ca))
                if ca['kind'] == 'full':
                    pick, info, note = a, ca, _switch_label(s, a) + describe_identity(identity(s, a)); break
            if not pick and allow_trial:
                for a, ca in tried:
                    if ca['kind'] == 'trial':
                        pick, info = a, ca
                        note = '试听片段' + ('' if a is s else '，' + _switch_label(s, a) + describe_identity(identity(s, a))); break
        if not pick:
            why = '；'.join(f"{a['source']} {c2['kind']}{('(' + c2['reason'] + ')') if c2.get('reason') else ''}" for a, c2 in tried[:6])
            print(f'✗ {s["name"]} - {s["artist"]}：拿不到（{why}）')
            continue
        have = next((u for u in used['used'] if u.get('ref') == pick['ref'] and os.path.exists(os.path.join(proj, u['file']))), None)
        if have:
            print(f"= 已下载过：{have['file']}"); continue
        try:
            path = _download(pick, dst, info['kind'])
        except Exception as e:
            time.sleep(2)
            try:
                path = _download(pick, dst, info['kind'])
            except Exception as e2:
                print(f'✗ {s["name"]} - {s["artist"]}：下载失败（{str(e2)[:80]}），可以稍后重试或换平台'); continue
        dur, kb, fmt = _ffprobe(path)
        kind = info['kind']
        if kind == 'full' and pick['duration'] and dur and dur < pick['duration'] - 15:
            kind, note = 'trial', (note + '；' if note else '') + f'实际只有 {dur:.0f}s（列表 {pick["duration"]}s），按试听片段处理'
        meta = {'file': os.path.relpath(path, proj), 'ref': pick['ref'], 'requested': ref, 'name': pick['name'], 'artist': pick['artist'],
                'album': pick['album'], 'kind': kind, 'listed_s': pick['duration'], 'actual_s': round(dur, 2), 'kbps': kb, 'format': fmt,
                'identity': describe_identity(identity(s, pick)) if pick is not s else '原条目', 'note': note,
                'license': LICENSE, 'use': use, 'time': datetime.datetime.now().isoformat(timespec='seconds')}
        json.dump(meta, open(os.path.splitext(path)[0] + '.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        used['used'] = [u for u in used['used'] if u.get('file') != meta['file']] + [meta]
        json.dump(used, open(used_p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print(f"✓ {'完整' if kind == 'full' else '试听'} {dur:.0f}s {kb}k  {meta['file']}" + (f'  [{note}]' if note else ''))


# ---------------------------------------------------------------- 文件信息
def cmd_info(path):
    import numpy as np
    dur, kb, fmt = _ffprobe(path)
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-ac', '1', '-ar', '8000', '-f', 'f32le', '-'], capture_output=True).stdout
    x = np.frombuffer(raw, np.float32)
    if not len(x):
        raise SystemExit('读不出音频')
    db = lambda s: 20 * np.log10(np.sqrt((s ** 2).mean()) + 1e-9)
    mid = db(x)
    head = [db(x[i * 800:(i + 1) * 800]) - mid for i in range(5)]
    tail = [db(x[len(x) - (i + 1) * 800:len(x) - i * 800]) - mid for i in range(5)][::-1]
    edge = lambda v: '淡入或静音起' if v[0] < -12 else '无淡入（直接起）' if min(v) > -6 else '较快起'
    edge_t = lambda v: '淡出或静音止' if v[-1] < -12 else '无淡出（直接断）' if min(v) > -6 else '较快收'
    side = os.path.splitext(path)[0] + '.json'
    meta = json.load(open(side, encoding='utf-8')) if os.path.exists(side) else {}
    print(f'{os.path.basename(path)}：{dur:.1f}s，{kb}kbps，{fmt}' + (f"，侧车：{meta.get('kind')} / 列表 {meta.get('listed_s')}s" if meta else ''))
    print(f"开头（每 0.1s，相对整体 dB）{' '.join(f'{v:+.0f}' for v in head)} → {edge(head)}；"
          f"结尾 {' '.join(f'{v:+.0f}' for v in tail)} → {edge_t(tail)}")
    step = 2.0 if dur <= 120 else 4.0
    n = int(dur // step)
    e = np.array([db(x[int(i * step * 8000):int((i + 1) * step * 8000)]) for i in range(n)])
    if n:
        bars = '▁▂▃▄▅▆▇█'
        lo, hi = np.percentile(e, 5), e.max()
        print(f'能量（每 {step:.0f}s）：' + ''.join(bars[int(np.clip((v - lo) / (hi - lo + 1e-9), 0, 0.999) * 8)] for v in e))
        w = max(1, int(round(min(30.0, dur / 3) / step)))
        if n > w:
            m = np.convolve(10 ** (e / 10), np.ones(w), 'valid')
            i = int(m.argmax())
            print(f'最响 {w * step:.0f}s 段：{i * step:.0f}–{(i + w) * step:.0f}s')
    print('BPM、第 1 拍、小节能量和 drop 候选：python3 beats.py ' + json.dumps(path, ensure_ascii=False))


# ---------------------------------------------------------------- 项目里的记录
def _used(proj):
    p = os.path.join(proj, '工作', 'music', 'used.json')
    return json.load(open(p, encoding='utf-8')).get('used', []) if os.path.exists(p) else []


def cmd_used(project):
    proj = _project(project)
    u = _used(proj)
    if not u:
        print('本项目没有用 songdl 下载过曲目'); return
    for m in u:
        print(f"- {m['name']} - {m['artist']}（{m['ref']}，{'完整' if m['kind'] == 'full' else '试听片段'} {m['actual_s']:.0f}s）"
              f"用途：{m.get('use') or '未写'}；授权：{m['license']}" + (f"；{m['identity']}" if m.get('identity') != '原条目' else ''))


def cmd_audition(project):
    proj = _project(project)
    u = [m for m in _used(proj) if os.path.exists(os.path.join(proj, m['file']))]
    out = os.path.join(proj, '工作', 'music', '试听.html')
    rows = []
    for m in u:
        src = urllib.parse.quote(os.path.relpath(os.path.join(proj, m['file']), os.path.dirname(out)))
        tag = '完整' if m['kind'] == 'full' else '试听片段'
        extra = ' · '.join(x for x in [m.get('use'), m.get('note')] if x)
        rows.append(f'<div class="t"><div class="h"><b>{html.escape(m["name"])}</b> — {html.escape(m["artist"])}'
                    f'<span class="k {m["kind"]}">{tag} {m["actual_s"]:.0f}s · {m["kbps"]}k</span></div>'
                    f'<div class="n">{html.escape(m["ref"])}{" · " + html.escape(extra) if extra else ""}</div>'
                    f'<audio controls preload="metadata" src="{src}"></audio></div>')
    page = f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>试听 · {html.escape(os.path.basename(proj))}</title>
<style>body{{margin:0;padding:28px;background:#101217;color:#e9ecef;font:14px/1.6 -apple-system,"PingFang SC",sans-serif}}
.w{{max-width:860px;margin:auto}}h1{{font-size:20px;margin:0 0 4px}}p{{color:#8b93a0;margin:0 0 18px}}
.t{{background:#181b22;border:1px solid #272b35;border-radius:10px;padding:12px 14px;margin-bottom:10px}}
.h{{display:flex;gap:10px;align-items:center;flex-wrap:wrap}}.n{{color:#8b93a0;font-size:12px;margin:2px 0 6px}}
.k{{font-size:12px;padding:1px 8px;border-radius:20px;background:#2b8a3e33;color:#69db7c}}.k.trial{{background:#e8590c26;color:#ffa94d}}
audio{{width:100%}}</style></head><body><div class="w"><h1>在线曲目试听 · {html.escape(os.path.basename(proj))}</h1>
<p>{len(u)} 首 · 同一时间只放一首 · 授权待确认的曲目要进发前确认</p>{"".join(rows) or "<p>没有曲目</p>"}</div>
<script>document.querySelectorAll('audio').forEach(a=>a.addEventListener('play',()=>document.querySelectorAll('audio').forEach(b=>b!==a&&b.pause())))</script>
</body></html>'''
    open(out, 'w', encoding='utf-8').write(page)
    print(out)


# ---------------------------------------------------------------- 命令行
def _opts(args, spec):
    opt = {k: v for k, v in spec.items()}
    rest, i = [], 0
    while i < len(args):
        a = args[i]
        if a in spec:
            if isinstance(spec[a], bool):
                opt[a] = True; i += 1; continue
            if isinstance(spec[a], list):
                opt[a] = opt[a] + [args[i + 1]]
            else:
                opt[a] = args[i + 1]
            i += 2; continue
        rest.append(a); i += 1
    return opt, rest


def _src(v, default):
    return [x.strip() for x in v.split(',') if x.strip()] if v else default


def _print_songs(songs, n, as_json, extra=None):
    if as_json:
        print(json.dumps(songs[:n] if n else songs, ensure_ascii=False, indent=1)); return
    for s in (songs[:n] if n else songs):
        tail = f'  ({extra(s)})' if extra else ''
        print(f"{s['ref']:<34} {s['duration']:>4}s  {s['name'][:40]} - {s['artist'][:30]}{tail}")
    if n and len(songs) > n:
        print(f'……共 {len(songs)} 首（--n 0 看全部）')


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ('-h', '--help'):
        print(__doc__); return
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == 'status':
        ensure(); print(f'在线：{BASE}（工作目录 {HOME}）')
    elif cmd == 'search':
        o, r = _opts(args, {'--sources': '', '--type': 'song', '--n': '20', '--json': False})
        if not r: raise SystemExit('缺关键词')
        if o['--type'] == 'playlist':
            pls = search_playlists(r[0], _src(o['--sources'], LIST_SOURCES))
            if o['--json']: print(json.dumps(pls, ensure_ascii=False, indent=1)); return
            for p in pls[:int(o['--n']) or None]:
                print(f"{p['ref']:<26} {p['tracks']:>4}首  {p['name'][:40]}  — {p['creator'][:16]}" + (f"\n{'':32}{p['desc']}" if p['desc'] else ''))
        else:
            _print_songs(search_songs(r[0], _src(o['--sources'], SONG_SOURCES)), int(o['--n']), o['--json'])
    elif cmd in ('playlist', 'toplist'):
        o, r = _opts(args, {'--n': '0', '--json': False})
        if not r: raise SystemExit('缺 平台:id')
        songs = (playlist_songs if cmd == 'playlist' else toplist_songs)(r[0])
        _print_songs(songs, int(o['--n']), o['--json'])
    elif cmd == 'toplists':
        o, _ = _opts(args, {'--sources': ''})
        for t in toplists(_src(o['--sources'], ['netease', 'kugou', 'qq'])):
            print(f"{t['ref']:<24} {t['name']}")
    elif cmd == 'crowd':
        o, r = _opts(args, {'--q': [], '--sources': '', '--per': '3', '--min': '2', '--n': '30', '--json': False})
        pls = {ref: ref for ref in r}
        for q in o['--q']:
            for src in _src(o['--sources'], LIST_SOURCES):
                try:
                    for p in search_playlists(q, [src])[:int(o['--per'])]:
                        pls.setdefault(p['ref'], p['name'])
                except Exception as e:
                    print(f'搜歌单出错：{q} @ {src}：{str(e)[:60]}', file=sys.stderr)
        seen, info = {}, {}
        for ref, name in pls.items():
            try:
                ss = playlist_songs(ref)
            except Exception as e:
                print(f'取歌单出错：{ref}：{str(e)[:60]}', file=sys.stderr); continue
            print(f'歌单 {ref:<26} {len(ss):>4}首  {name[:40]}', file=sys.stderr)
            for s in ss:
                k = (_norm_title(s['name']), (_norm_artist(s['artist']) or [''])[0])
                seen.setdefault(k, set()).add(ref); info.setdefault(k, s)
        keys = sorted((k for k in seen if len(seen[k]) >= int(o['--min'])), key=lambda k: -len(seen[k]))
        print(f'{len(pls)} 个歌单，{len(seen)} 首不重复；出现在 ≥{o["--min"]} 个歌单的 {len(keys)} 首', file=sys.stderr)
        top = [dict(info[k], playlists=len(seen[k])) for k in keys[:int(o['--n']) or None]]
        if o['--json']: print(json.dumps(top, ensure_ascii=False, indent=1)); return
        for s in top:
            print(f"{s['playlists']:>2} 个歌单  {s['ref']:<34} {s['duration']:>4}s  {s['name'][:38]} - {s['artist'][:26]}")
    elif cmd == 'check':
        o, r = _opts(args, {'--json': False})
        res = []
        for ref in r:
            s = lookup(ref); c = check(s); res.append(dict(s, **c))
            if not o['--json']:
                desc = {'full': f"完整 {c.get('bitrate')} {c.get('size')}", 'trial': f"试听 约{c.get('est_s')}s（{c.get('bitrate')} {c.get('size')}）",
                        'none': f"拿不到（{c.get('reason')}）"}[c['kind']]
                print(f"{ref:<34} {desc:<36} {s['name'][:36]} - {s['artist'][:24]}")
        if o['--json']: print(json.dumps(res, ensure_ascii=False, indent=1))
    elif cmd == 'lyric':
        o, r = _opts(args, {'--raw': False})
        sig, l = lyric_signal(lookup(r[0]))
        print(sig)
        if o['--raw'] and l: print(l)
    elif cmd == 'get':
        o, r = _opts(args, {'--project': '', '--use': '', '--no-trial': False, '--no-switch': False})
        if not o['--project']: raise SystemExit('缺 --project（文件只落在项目文件夹里）')
        cmd_get(r, o['--project'], o['--use'], not o['--no-trial'], not o['--no-switch'])
    elif cmd == 'info':
        cmd_info(args[0])
    elif cmd == 'audition':
        cmd_audition(args[0])
    elif cmd == 'used':
        cmd_used(args[0])
    else:
        raise SystemExit(f'没有这个命令：{cmd}（-h 看用法）')


if __name__ == '__main__':
    main()
