"""路径配置。所有关键路径均可用环境变量覆盖；默认指向内置合成示例。"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get('SEED_DATA', ROOT / 'examples' / 'mini_audit'))
GRAPH_JSON = Path(os.environ.get('SEED_GRAPH', DATA / 'graph' / 'merged_graph.json'))
SRC_ROOT = Path(os.environ.get('SEED_SRC', DATA / 'source'))
PRD_ROOT = Path(os.environ.get('SEED_PRD', DATA / 'prd'))
CACHE = Path(os.environ.get('SEED_CACHE', ROOT / 'cache' / 'graph.pkl'))
RUNS = Path(os.environ.get('SEED_RUNS', ROOT / 'runs'))
EXPERIENCE = Path(os.environ.get('SEED_EXPERIENCE', ROOT / 'experience'))
ENUM_DIR = Path(os.environ['SEED_ENUM_DIR']) if os.environ.get('SEED_ENUM_DIR') else None
