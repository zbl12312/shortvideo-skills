# shortvideo-skills

两个给 [Claude Code](https://docs.claude.com/en/docs/claude-code) 用的短视频 skill：让 Claude 用你本地的素材剪竖屏短视频（抖音 / 视频号 / 小红书），并把素材整理成一个可检索的素材库。

> Two Claude Code skills for making vertical short videos from local footage (cut talking-head clips, composite frame by frame, mix, loudness-normalize, deliver to platform spec) and for maintaining a searchable footage library. Docs and prompts are in Chinese. Works on macOS and Windows 10/11 (Linux untested).

| Skill | 做什么 | 怎么触发 |
|---|---|---|
| **shortvideo-toolkit** | 短视频制作的工具底座：素材清点、iPhone HDR 转 SDR、口播转写（逐字时间戳）和精剪、逐帧合成渲染、文字图层、点追踪、混音和人声闪避、配乐拍点分析和卡点核对、响度归一（-14 LUFS）、封面前置、交付规格自检；能检索素材库、知识库和音效库 | “用这几个素材剪一条竖屏短视频”“给这段口播做精剪加字幕” |
| **asset-intake** | 素材入库：复制进素材库（原文件不动）、去重、生成缩略图和技术参数、自动转写口播、Claude 逐条看画面写标注、更新索引、生成人读版备注；音效库原地建索引 | “把这个文件夹的素材整理进素材库”“这几个也放进去” |

两个 skill 只提供工具和流程，**不规定任何视觉风格**：没有模板、配色、字体或转场预设，每条片子由 Claude 按你的需求重新设计。

## 让 Claude 帮你装（推荐）

装好 [Claude Code](https://docs.claude.com/en/docs/claude-code) 并打开它，把下面这句话发给它就行，不用自己敲命令：

> 帮我安装这个短视频工具：https://github.com/zbl12312/shortvideo-skills 。我电脑上缺什么（Python、ffmpeg 之类）也帮我装好。装完后一项一项问我怎么配置，每一项先用大白话讲清楚是什么。

Claude 运行命令前会问你允不允许，看一眼再点 Yes。想自己在终端里装，看下面的「新手上路」。

### 给 Claude 的安装步骤

用户让你安装这个仓库时按下面做。用户多半没用过终端，每一步用大白话说明在做什么，出错时说清原因和下一步。

1. **看系统，补齐基础软件**
   - Python 3.9 以上：macOS 自带 `/usr/bin/python3`；Windows 用 `py -3` 或 `python`，没有就 `winget install Python.Python.3.12`。
   - ffmpeg 和 ffprobe：macOS 用 `brew install ffmpeg`。没有 Homebrew 时，它的安装要输开机密码，你的命令行输不了：请用户在「终端」里自己运行 brew.sh 首页那条命令，装完告诉你。Windows 用 `winget install Gyan.FFmpeg`。
   - Windows 上用 winget 装完新软件后，当前这个 Claude Code 里找不到新命令：请用户输入 `/exit` 退出、再输入 `claude` 重新打开，然后说「继续安装」。
2. **下载**：`git clone https://github.com/zbl12312/shortvideo-skills.git ~/shortvideo-skills`。已经有这个文件夹就进去 `git pull`。
3. **安装，先不配置**：在仓库文件夹里运行 `python3 install.py --no-config`（Windows 用 `python install.py --no-config` 或 `py -3 install.py --no-config`）。不加 `--no-config` 的话，没有交互窗口时会直接用默认位置配置，不会问用户。
4. **在对话里配置**（配置脚本在 `~/.claude/skills/shortvideo-toolkit/scripts/configure.py`，Windows 命令用 `python`）：
   - 讲法照搬向导里的说明（先读 `configure.py` 里 `intro`、`step_projects`、`step_library`、`step_brand`、`step_sfx` 的文字），一次只问一两个问题，用户说「用默认的」就用默认值。
   - 项目文件夹和素材库：默认 `~/短视频项目`、`~/短视频素材库`。一定讲到：素材库要选**新的空文件夹**，不是用户现在放素材的地方。问完运行 `configure.py -y --projects <目录> --library <目录> --library-name <名称>`，有报错或提醒就照着跟用户商量。
   - 品牌要求（可选，问用户要不要）：按 `configure.py` 文件头 `--brand-json` 的字段问（品牌名、一句话介绍、口号、logo 文件、logo 放在哪、发布平台、话题标签、文案注意事项、发前确认项），写进 `~/.claude/skills/shortvideo-toolkit/brand/answers.json`，再运行 `configure.py -y --brand-json <这个文件>`，把生成的 `brand.md` 要点念给用户听。
   - 音效库（可选）：用户有现成的音效文件夹就运行 `configure.py -y --sfx <文件夹> --sfx-license 可商用|待确认 --sfx-scan`。
   - 最后运行 `configure.py --status` 给用户看结果。
5. **收尾**：告诉用户输入 `/exit` 退出、再输入 `claude` 重新打开，新装的两个 skill 才会加载。然后给几句可以直接说的话，比如「把 ~/Downloads/产品照片 整理进素材库」「用素材库里的素材做一条 30 秒的竖屏视频」。

以后用户说「更新到最新版」：进仓库文件夹 `git pull`，再运行 `install.py --no-config`（原来的配置、品牌要求和 logo 会保留），最后请用户重开 Claude Code。

## 新手上路（第一次用看这里）

### 先搞懂四样东西

```
原始素材（相机、手机、微信里的文件，放在哪都行）
    │  跟 Claude 说「把这些整理进素材库」→ 复制一份进来，自动写说明，原文件不动
    ▼
① 素材库：长期积累、反复使用的素材仓库（产品图、logo、实拍空镜、口播原片、产品资料）
    │  做视频时，Claude 自动从这里找镜头
    ▼
② 项目文件夹：每条视频一个子文件夹（素材/ 脚本/ 工作/ 成片/），所有中间文件都在里面
    │
    ▼
成片/ 里拿到：视频、封面、发布文案

③ 品牌要求（可选）：每条视频都要有的 logo、口号、话题标签、发布前要核对的事，填一次，每条自动照做
④ 音效库（可选）：你已有的音效文件夹，原地建索引，方便 Claude 挑声音
```

| | 放哪里 | 要求 |
|---|---|---|
| ① 素材库 | 一个**新的空文件夹**，默认 `~/短视频素材库`；素材多就放外置硬盘 | **不是你现在放素材的文件夹**，现在的素材不用挪，以后让 Claude 复制进来；空间要够大；不要放在 iCloud、网盘这类同步文件夹里 |
| ② 项目文件夹 | 默认 `~/短视频项目` | 放在电脑本机（渲染读写频繁，外置盘慢、会掉盘）；留 20 GB 以上；不要和素材库套在一起 |
| ③ 品牌要求 | 向导自动生成 `brand.md`，logo 复制到 `brand/` | 给公司、品牌、店铺账号做视频时设置；个人账号可以跳过 |
| ④ 音效库 | 原地不动，只建索引 | 可选；没有的话 Claude 会自己合成音效 |

`~` 代表你的个人文件夹（访达左侧那个小房子图标）。

### 安装：三步

**第 1 步：准备好这几样**（已经有的跳过）

| | macOS | Windows 10 / 11 |
|---|---|---|
| Claude Code | 按 [官方文档](https://docs.claude.com/en/docs/claude-code) 安装 | 按官方文档安装（Windows 上它需要 Git for Windows，文档里有说明） |
| Python 3.9 以上 | 系统自带，不用装 | 在 PowerShell 运行 `winget install Python.Python.3.12`，或到 [python.org](https://www.python.org/downloads/) 下载，安装时勾选「Add python.exe to PATH」 |
| ffmpeg | 先装 [Homebrew](https://brew.sh)，再运行 `brew install ffmpeg` | 在 PowerShell 运行 `winget install Gyan.FFmpeg`，装完**关掉窗口重新打开** |

**第 2 步：下载并安装**

macOS：在「终端」里逐行运行

```bash
git clone https://github.com/zbl12312/shortvideo-skills.git
cd shortvideo-skills
./install.sh
```

Windows：下载仓库（用 git clone，或者在 GitHub 页面点绿色 **Code** → **Download ZIP** 再解压），然后**双击文件夹里的 `install.cmd`**。

**第 3 步：跟着配置向导走**

安装最后会自动打开配置向导，分 4 步：项目文件夹 → 素材库 → 品牌要求 → 音效库。每一步都会说明这是什么、有什么用、有什么要求，并给出默认值；不确定就直接回车。

- 选文件夹、选 logo 时，直接从访达（Windows 是资源管理器）把文件夹或图片**拖进窗口**，再按回车。
- 选错位置会提醒你，例如选了云盘、选了现在放素材的乱文件夹、两个文件夹套在一起、磁盘空间不够。
- 品牌这一步一问一答，问完先给你看生成的 `brand.md`，确认了才保存。
- 中途按 Ctrl+C 退出，什么都不会改。

装完打开（或重新打开）Claude Code，直接说需求：

- 「把 ~/Downloads/产品照片 这个文件夹整理进素材库」
- 「用素材库里的素材，做一条 30 秒的产品介绍竖屏视频，发抖音」
- 「这是我的口播视频 ~/Movies/口播.mov，帮我精剪、加字幕和配乐」

### 以后想改配置

```bash
python3 ~/.claude/skills/shortvideo-toolkit/scripts/configure.py               # 重新走一遍向导（Windows 用 python）
python3 ~/.claude/skills/shortvideo-toolkit/scripts/configure.py --only 品牌   # 只改品牌（或 --only 文件夹 / --only 音效）
python3 ~/.claude/skills/shortvideo-toolkit/scripts/configure.py --status      # 只看当前配置
```

不想碰终端的话，直接在 Claude Code 里说「帮我设置品牌要求」「把口号改成……」「素材库换到外置盘」。Claude 会一项项问你，再帮你写好配置。

## 系统要求

- **macOS** 或 **Windows 10 / 11**。Linux 大部分功能应该能用，但没有测试过。
- **Python 3.9+**：macOS 自带的 `/usr/bin/python3` 就行；Windows 要自己装（见上表）。
- **ffmpeg / ffprobe**：需要 libx264、loudnorm、ebur128、lut3d。Homebrew 版和 Windows 的 Gyan full 版都有。不需要 drawtext（文字由 Python 渲染）。
- **Claude Code**
- 磁盘：Whisper 语音模型第一次用时自动下载，small 约 500MB。

## 安装程序做了什么

`install.sh`（macOS / Linux）、`install.cmd` / `install.ps1`（Windows）只负责找到 Python 3.9 以上的版本，真正的安装是 `install.py`，各系统一样。可以重复运行，用来更新：

1. 检查 Python 和 ffmpeg，缺了会告诉你怎么装。
2. 装 Python 依赖（`requirements.txt`：numpy、opencv-python、Pillow、scipy、faster-whisper、pypdf；Windows 另装 pillow-heif 读 HEIC 照片）。
3. 把两个 skill 复制到 `~/.claude/skills/`。原来装过的旧版本移到 `~/.claude/skills-backup/`，你的配置、品牌要求和 logo 自动保留。
   - Windows 上还会在 Claude Code 的 `settings.json` 里加一个环境变量 `PYTHONUTF8=1`（原文件先备份），让 Claude 运行的 Python 读写中文都用 UTF-8。
4. 检查环境：ffmpeg 功能、Python 组件、中文字体、语音模型。
5. 运行配置向导（`scripts/configure.py`）。

常用参数（Windows 在 PowerShell 里用 `.\install.ps1 参数`，或 `install.cmd 参数`）：

```bash
./install.sh --library /Volumes/素材盘/短视频素材库 --projects ~/短视频项目 -y   # 不提问，用给定位置（品牌、音效以后再配）
./install.sh --project-dir ~/视频工作室   # 装成项目级：放进 ~/视频工作室/.claude/skills，只在这个文件夹里启动 Claude Code 时可用
./install.sh --link        # 用链接安装：改仓库里的文件立即生效，适合自己改 skill
./install.sh --no-deps     # 不装 Python 依赖（自己管理环境时）
./install.sh --no-config   # 不运行配置向导
./install.sh --help
```

> **Homebrew 的 Python** 不允许 `pip install --user`（报 `externally-managed-environment`）时，先建虚拟环境：
> `python3 -m venv ~/.venvs/shortvideo && source ~/.venvs/shortvideo/bin/activate && ./install.sh`，
> 之后要在这个环境里启动 Claude Code。最省事的是直接用 macOS 自带的 `/usr/bin/python3`。
> 下载慢可以用国内镜像：先设置环境变量 `PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple` 再安装。

### Windows 上和 Mac 的不同

这些都已经在脚本里处理好了，列出来是让你知道会看到什么：

| 情况 | 怎么处理的 |
|---|---|
| 命令是 `python`，不是 `python3` | 文档里写 `python3` 的地方换成 `python`；Claude 会自己换 |
| 中文 Windows 默认 GBK 编码 | 所有脚本按 UTF-8 读写；安装时在 Claude Code 设置里加了 `PYTHONUTF8=1` |
| 普通用户不能建符号链接 | 新建项目时自动改用硬链接（同一个盘）或目录联接（文件夹、跨盘），都不占额外空间；实在不行才复制并告诉你占了多少。打开 Windows 设置里的「开发人员模式」后能直接建符号链接 |
| OpenCV 读写中文路径会悄悄失败 | 脚本里已换成支持中文路径的读写方式 |
| ffmpeg 滤镜参数里盘符的冒号 | HDR 转换改成只在参数里写文件名，避开 `C:` |
| HEIC 照片、Word 文档 | HEIC 用 pillow-heif 读；.docx / .pptx / .xlsx / .rtf / .pdf 都能读文字；老格式 **.doc 和 .pages 读不了文字**，照样能入库，要让 Claude 看内容请另存为 .docx 或 .pdf |
| 硬件编码器 | 环境检查列的是 nvenc / qsv / amf，没有 Mac 的 videotoolbox，交付本来就用 libx264，不影响 |
| 装成项目级 | `--project-dir` 装好后，要先 `cd /d 那个文件夹` 再运行 `claude` |

## 本机配置文件

下面这些文件只在你的电脑上，**都在 `.gitignore` 里，不会进 git**。仓库里只放 `*.example.*` 模板。

| 文件（都在 `~/.claude/skills/` 下） | 内容 | 谁生成 |
|---|---|---|
| `shortvideo-toolkit/config.json` | `projects`：视频项目根目录 | 配置向导 |
| `shortvideo-toolkit/library/libraries.json` | 素材库登记表：接了哪些素材库、音效库，各在哪 | 配置向导建空表，`intake.py init` / `sfx-scan` 自动登记 |
| `shortvideo-toolkit/brand.md` | 可选，品牌要求（见下文） | 配置向导生成，也可以手写（参考 `brand.example.md`） |
| `shortvideo-toolkit/brand/` | logo 文件，和 `answers.json`（上次填的品牌答案，修改时当默认值） | 配置向导 |
| `asset-intake/config.json` | `library`：素材库位置；`registry`：登记表位置；`sfx`：音效库（可选） | 配置向导 |

环境变量（可选，优先级高于配置文件）：

| 变量 | 作用 |
|---|---|
| `SVT_PROJECTS` | 视频项目根目录 |
| `ASSET_INTAKE_LIBRARY` | 临时换一个素材库（有多个素材库时用） |
| `HF_ENDPOINT` | Whisper 模型下载地址。转写脚本默认用国内镜像 `https://hf-mirror.com`；在国外想直连就设成 `https://huggingface.co` |
| `SONGDL_BIN` / `SONGDL_HOME` / `SONGDL_PORT` | 在线找歌用的 go-music-dl 程序位置、数据目录、端口（可选功能） |

## 素材库

`intake.py init` 建出来的结构：

```
素材库根目录/
├── 素材库/              素材本体，按 NN_名称/ 编号文件夹存放
│   └── 素材备注.md      人读版逐条说明（自动生成，不要手改）
├── 素材索引/
│   ├── clips.json       机读索引（唯一数据来源）
│   ├── strips/ meta/ notes/   缩略图、技术参数、标注和口播文字稿
│   ├── 入库规范.md      这个库的约定（文件夹、命名、字段取值），第一批入库时补全
│   ├── 素材备注模板.md  生成 素材备注.md 用的模板
│   ├── 入库记录.md      每批入库的记录
│   └── 备份/            每次写入前的备份
└── 知识库/              文字资料（产品资料、行业背景），README.md 是目录和使用须知
```

用法：在 Claude Code 里说“把 ~/Downloads/新素材 整理进素材库”。Claude 会复制、分析、看画面写标注，碰到需要你决定的（和库无关的文件、要替换旧素材、一批超过 50 个）会先问你。

要多个素材库（比如某次展会单独一个库）：`ASSET_INTAKE_LIBRARY=/路径/展会素材库 python3 ~/.claude/skills/asset-intake/scripts/intake.py init --name 展会素材库`，之后入库时告诉 Claude 用哪个库。

## 可选功能

### 品牌要求（`brand.md`）

想让每条片子都带固定的品牌内容（片头标题卡、logo 落款、口号、话题标签、额外的发前确认项），运行向导的品牌这一步：

```bash
python3 ~/.claude/skills/shortvideo-toolkit/scripts/configure.py --only 品牌
```

一共 8 个问题：品牌名、一句话介绍、口号、logo、logo 出现在哪、发布平台、话题标签、文案注意事项，最后选每条要核对的事。会按你选的平台写好安全区（避开底部文案和右侧按钮），选了小红书会自动加 3:4 封面。也可以手写，参考 `brand.example.md`。`brand.md` 只规定画面里**必须有什么**，版式、配色、动效仍然每条重新设计。没有这个文件就没有品牌要求。

### 音效库

音效库**原地建索引，不复制**。改 `~/.claude/skills/asset-intake/config.json` 的 `sfx`：

```json
"sfx": {
  "name": "音效库",
  "root": "/Volumes/素材盘/音效",
  "index": "/Volumes/素材盘/音效索引",
  "sources": [
    {"dir": "转场音效", "prefix": "zc", "source": "自己录的", "license": "自有"},
    {"dir": "下载的音效", "prefix": "dl", "source": "某音效网站", "license": "待确认"}
  ]
}
```

然后运行 `python3 ~/.claude/skills/asset-intake/scripts/intake.py sfx-scan`。更省事的是用向导：`configure.py --only 音效`，把音效文件夹拖进去就行。它给每个音效写客观特征（长度、明暗、起音、质地、各段起止和最响点）和波形图，并自动登记到 shortvideo-toolkit。索引故意不写“推荐”“精选”，免得每条片子都挑同一批声音。授权写“待确认”的音效，成片用到时会进发布前确认清单。

### 在线找歌（`songdl.py`）

> ⚠️ **版权提醒**：这个功能通过第三方开源程序 [go-music-dl](https://github.com/guohuiyuan/go-music-dl) 从网易云、QQ、酷狗等音乐平台搜歌、下载。平台上的歌绝大多数是商业版权曲，下载下来**没有公开发布的授权**。本功能只用于选曲参考和个人学习；成片要公开发布（尤其是企业号、带货、广告），请用自己有授权的音乐或免版权曲库。用了就会写进发前确认清单，后果由使用者自己承担。

本仓库不附带 go-music-dl。要用的话从它的 Releases 下载程序，放到 `~/.local/bin/music-dl` 并 `chmod +x`，详细说明在 [`docs/在线找歌.md`](skills/shortvideo-toolkit/docs/在线找歌.md)。不装也不影响其他功能：配乐可以用你给的歌，或者让 Claude 用 numpy 现写。

## 默认的交付标准

shortvideo-toolkit 默认按这个规格交付，`deliver.py --check` 不达标就不算交付（`brand.md` 里可以加要求）：

- 视频：1080×1920，30fps，H.264 High，crf 18，yuv420p，bt709，faststart
- 音频：AAC 320k / 48kHz，-14 LUFS，真峰值 ≤ -1.5 dBTP
- 封面前置 0.2s；`成片/` 里有配乐版视频、`封面.jpg`、`发布文案.md`（标题、正文、话题、发前确认清单）

## 目录结构

```
shortvideo-skills/
├── install.sh                macOS / Linux 安装入口
├── install.cmd               Windows 安装入口（双击）
├── install.ps1               Windows 安装入口（PowerShell）
├── install.py                真正的安装程序，各系统通用
├── requirements.txt
└── skills/
    ├── shortvideo-toolkit/
    │   ├── SKILL.md              Claude 读的说明
    │   ├── brand.example.md      品牌要求示例（一般用配置向导生成）
    │   ├── config.example.json
    │   ├── docs/                 按需阅读的方法说明（卡点预告、在线找歌）
    │   ├── library/              素材库登记表说明和示例
    │   └── scripts/              命令行工具，用法写在各文件开头（configure.py 是配置向导）
    └── asset-intake/
        ├── SKILL.md
        ├── checklist.md          入库问题清单（发布风险、技术问题）
        ├── config.example.json
        ├── templates/            新素材库的模板（init 时复制）
        └── scripts/              intake.py（入库）、notes.py（生成备注）、sfxscan.py（音效索引）
```

## 更新和卸载

- 更新：`git pull && ./install.sh`（Windows：`git pull` 后双击 `install.cmd`；用压缩包的重新下载解压再双击）。本机配置保留，旧版本移到 `~/.claude/skills-backup/`。
- 卸载：删掉 `~/.claude/skills/shortvideo-toolkit` 和 `~/.claude/skills/asset-intake`。素材库和视频项目是你的文件，不会被动到。

## License

[MIT](LICENSE)。go-music-dl 和下载到的音乐不在本许可范围内，以它们各自的许可和版权为准。
