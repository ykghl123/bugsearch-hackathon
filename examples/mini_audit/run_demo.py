#!/usr/bin/env python3
"""在临时工作区里端到端运行 mini_audit 合成示例。

步骤：构建缓存 -> 召回 -> 离线验证 -> 渲染报告。
不联网、不使用任何私有数据，也不改动仓库内的已跟踪文件；cache、runs、experience 副本都写在临时目录里。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEMO = Path(__file__).resolve().parent
SEED_ID = 'mini_audit'


def main():
    work = Path(tempfile.mkdtemp(prefix='seed-fission-demo-'))
    exp_dir = work / 'experience'
    shutil.copytree(ROOT / 'experience', exp_dir)
    os.environ['SEED_GRAPH'] = str(DEMO / 'graph' / 'merged_graph.json')
    os.environ['SEED_SRC'] = str(DEMO / 'source')
    os.environ['SEED_PRD'] = str(DEMO / 'prd')
    os.environ['SEED_CACHE'] = str(work / 'cache' / 'graph.pkl')
    os.environ['SEED_RUNS'] = str(work / 'runs')
    os.environ['SEED_EXPERIENCE'] = str(exp_dir)
    sys.path.insert(0, str(ROOT))

    from seed_fission import graph, recall, report

    built = graph.build_cache()
    print('[1/4] cache built:', json.dumps(built, ensure_ascii=False))
    result = recall.run(
        SEED_ID,
        'getColorLabels',
        'LabelRegistry.java',
        '颜色标签列表首项缺失',
        'Color',
    )
    print('[2/4] recall stats:', json.dumps(result['stats'], ensure_ascii=False))
    run_dir = Path(os.environ['SEED_RUNS']) / SEED_ID
    shutil.copy(DEMO / 'findings.json', run_dir / 'findings.json')
    (run_dir / 'verify').mkdir(parents=True, exist_ok=True)
    shutil.copy(DEMO / 'verify' / 'verify_demo.py', run_dir / 'verify' / 'verify_demo.py')
    check = subprocess.run([sys.executable, str(run_dir / 'verify' / 'verify_demo.py')],
                           capture_output=True, text=True,
                           env={**os.environ, 'DEMO_ROOT': str(DEMO)})
    print('[3/4] offline verify:\n' + check.stdout.strip())
    if check.returncode != 0:
        print(check.stderr, file=sys.stderr)
        raise SystemExit('demo verification failed')

    html_path = report.render(SEED_ID)
    print('[4/4] report generated:', html_path)
    print('workspace:', work)
    print('open:', html_path)


if __name__ == '__main__':
    main()
