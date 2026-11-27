"""本机配置（shortvideo-toolkit）。

读取顺序：环境变量 > ../config.json > 默认值。config.json 由 install.sh 生成，不进 git；格式见 ../config.example.json。
  projects   项目根目录，每条视频一个子文件夹（环境变量 SVT_PROJECTS），默认 ~/短视频项目
"""
import json, os

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PROJECTS = '~/短视频项目'


def config():
    try:
        return json.load(open(os.path.join(SKILL, 'config.json'), encoding='utf-8'))
    except (FileNotFoundError, ValueError):
        return {}


def projects_root():
    p = os.environ.get('SVT_PROJECTS') or config().get('projects') or DEFAULT_PROJECTS
    return os.path.abspath(os.path.expanduser(p))
