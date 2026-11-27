# 公共素材库

用户人工清洗过的素材在这里登记，制作视频时可以按需调用。登记表是 `libraries.json`。

## 登记表

- `libraries.json` 是本机文件，不进 git（仓库里只有 `libraries.example.json`）。
- 一般不用手写：asset-intake 的 `intake.py init` 新建素材库时会自动登记，`intake.py sfx-scan` 建音效索引时会自动登记音效库。
- 素材库的目录结构（`intake.py init` 建出来的样子）：
  - `素材库/NN_名称/`：素材本体，按编号文件夹存放；`素材库/素材备注.md`：人读版的逐条说明（由 `素材索引/素材备注模板.md` + `clips.json` 自动生成）。
  - `素材索引/clips.json`：机读索引；`strips/` 缩略条和缩略图；`meta/` 技术参数；`notes/` 逐条备注和口播文字稿。
  - `素材索引/入库规范.md`、`入库记录.md`：入库约定和每批入库记录。
  - `知识库/`：文字资料，目录和使用须知在 `知识库/README.md`。

## 登记方式

在 `libraries.json` 的 `libraries` 里加一条：

```json
{"name": "某素材库", "root": "/Volumes/某盘/某目录/素材库", "index": "/Volumes/某盘/某目录/素材索引/clips.json", "notes": "可选：人读版备注文件", "note": "一句话说明内容"}
```

- `root`：素材文件的根目录，索引里的 `path` 相对它。
- `index`：索引文件，JSON 格式。
- `notes`：可选，人读版备注（Markdown）。
- `knowledge`：可选，知识库文件夹（.md/.txt 文字资料，`README.md` 放目录和使用须知）。
- 素材库可以放在外置盘上。没插盘时，`lib.py` 会提示"不可用"并跳过，不会报错中断。
- 改了盘名或目录名，只需改这里的路径。
- 音效库加 `"kind": "audio"`：`lib.py search` 默认不列音效，音效走 `lib.py sfx`。

## 索引格式

```json
{
  "clips": [
    {"id": "唯一ID", "kind": "video", "path": "相对 root 的路径",
     "duration": 8.16, "width": 2160, "height": 3840, "fps": 50,
     "title": "一句话标题", "description": "画面描述", "scene": "场景分类",
     "keywords": ["检索词"], "best_range": [0.3, 7.8], "quality": 5,
     "strip": "缩略条，相对索引文件所在目录"},
    {"id": "img_…", "kind": "image", "path": "相对 root 的路径",
     "width": 2483, "height": 3510, "format": "jpeg", "color_mode": "RGB",
     "alpha": false, "background": "暗青绿",
     "title": "…", "description": "…", "keywords": ["…"], "quality": 5,
     "issues": ["已知问题"], "strip": "strips/img_….jpg"}
  ]
}
```

- **必填**：`path`。其余字段都是可选的，有就用。
- `kind` 可以是 `video` 或 `image`，缺省按 `video` 处理。
- 可以有额外字段，`lib.py` 检索时会一并搜索文本字段。asset-intake 写入的额外字段：
  - 视频 `speech` / `transcript`：有同期声时的说话语言，以及文字稿位置（相对索引目录，自动转写未校对）。
  - 图片 `content_bbox`：透明底图片的非透明内容范围 `[x0, y0, x1, y1]`，用来裁掉大块透明边距。

### 音效索引（`kind: audio`）

由 asset-intake 的 `sfx-scan` 自动生成，不要手改。字段说明在索引目录的 `README.md`，主要有：

- `path`（相对 root）、`alt`（同名的另一份 mp3/wav）、`category`（所在子文件夹名，通常就是分类）、`title`（原文件名）、`source`、`license`。
- 技术参数：`duration`、`codec`、`sr`、`channels`、`peak_db`、`rms_db`、`clipped`。
- 时间：`lead`（开头静音）、`peak_t`（最响点）、`attack`、`active`；`hits` 是文件里各段独立声音的起止和最响点（一个文件录了好几下的情况），`n_hits` 段数。
- 音色：`centroid`（明暗）、`flatness`（噪声感/音调感）、`env_std`（包络起伏）。
- `labels`：长度、明暗、起音、质地、类型，由上面数值按固定阈值换算。
- `issues`：只有负面的已知问题（削波、开头静音长、同名另一份损坏、后缀与编码不符）。
- `wave`：波形 + 频谱小图。

**音效索引只记事实，故意没有"精选""推荐用于""常用"之类的字段**，免得每条片子都挑同一批声音。不要往里加。

## 使用原则

- 素材库只提供"有什么素材、在哪"。用不用、怎么用，由每次视频的需求决定。
- 素材库是用户的源素材，**只读**。所有处理（转码、调色、裁切）都输出到当前项目的工作目录。
- 视频的色彩空间以 `probe.py` 的实测结果为准，不要凭文件夹名猜。
- 图片要注意以下几点：
  - 看 `color_mode`：CMYK 印刷稿读入后要先转 RGB。
  - 看 `alpha` 和 `background`：确认是否透明底。
  - 看 `issues`：了解分辨率偏低等已知问题。
  - 有 `content_bbox` 的透明底图，先按它裁掉空白再缩放。
- 涉及参数的素材（产品卡片、信息图、参数表），用于发布前提醒用户确认。
- 有人出镜、有口播的视频，看 `issues` 里的肖像授权和口播说法，发布前提醒用户确认。
- 音效库是原料，不是方案：先在项目里写声音设计，再按感觉去搜；做法见 SKILL.md 的"音效怎么做"。用到的库音效（`sfxbank.py used`）写进"发前确认"。
- 知识库用来查背景、组织说法；里面的数字、认证、公司信息、竞品评价不直接写进成片，先看知识库 `README.md` 的使用须知和“不一致”表，用到的交给用户确认。

## 命令

```bash
python3 ~/.claude/skills/shortvideo-toolkit/scripts/lib.py list                         # 已登记的素材库、可用状态、视频/图片数量
python3 ~/.claude/skills/shortvideo-toolkit/scripts/lib.py search 产品 特写             # 多关键词检索（AND）
python3 ~/.claude/skills/shortvideo-toolkit/scripts/lib.py search logo --kind image     # 只要图片（或 --kind video）
python3 ~/.claude/skills/shortvideo-toolkit/scripts/lib.py kb                           # 列出知识库文档
python3 ~/.claude/skills/shortvideo-toolkit/scripts/lib.py kb 参数 认证                 # 知识库里同时含这些词的行
python3 ~/.claude/skills/shortvideo-toolkit/scripts/lib.py search logo --min-quality 5
python3 ~/.claude/skills/shortvideo-toolkit/scripts/lib.py sfx 嗖 转场 --len 极短,短 --project <项目> --sheet <项目>/工作/sfx/候选.jpg
                                   # 音效：关键词任一命中；筛选 --cat --len --bright --attack --texture --type --max-dur --hits；
                                   # 结果按项目打乱，每页 8 条（--n --page --seed）；--project 标出最近 5 个项目用过的，--fresh 直接排除
```
