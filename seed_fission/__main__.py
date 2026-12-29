"""用法：
  python3 -m seed_fission cache                                   从融合图谱构建缓存
  python3 -m seed_fission recall <seed_id> <方法名> <文件路径后缀> --desc 现象 [--family 枚举族] [--received HH:MM] [--before 修复前 --after 修复后]
  python3 -m seed_fission report <seed_id> [--refresh-experience]  由 runs/<seed_id>/findings.json 生成报告
  python3 -m seed_fission regress                                 改召回后在全部已有种子上重跑，结果写 cache/regress/，打印与正式召回的差异
"""
import argparse
import datetime
import json

from . import graph, recall, report


def main():
    ap = argparse.ArgumentParser(prog='seed_fission')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('cache')
    r = sub.add_parser('recall')
    r.add_argument('seed_id')
    r.add_argument('method')
    r.add_argument('path')
    r.add_argument('--desc', default='')
    r.add_argument('--family', default='')
    r.add_argument('--received', default='', help='收到种子的时间 HH:MM（当天），缺省取本次召回开始时间')
    r.add_argument('--before', default='', help='commit 种子：修复前的代码行（@文件 表示从文件读）')
    r.add_argument('--after', default='', help='commit 种子：修复后的代码行（@文件 表示从文件读）')
    p = sub.add_parser('report')
    p.add_argument('seed_id')
    p.add_argument('--refresh-experience', action='store_true')
    sub.add_parser('regress')
    a = ap.parse_args()
    if a.cmd == 'cache':
        print(json.dumps(graph.build_cache(), ensure_ascii=False))
    elif a.cmd == 'recall':
        received = None
        if a.received:
            h, m = map(int, a.received.split(':'))
            received = datetime.datetime.now().replace(hour=h, minute=m, second=0, microsecond=0).timestamp()
        rd = lambda v: open(v[1:], encoding='utf-8').read() if v.startswith('@') else v
        res = recall.run(a.seed_id, a.method, a.path, a.desc, a.family, received, before=rd(a.before), after=rd(a.after))
        print(json.dumps({'family': res['family'], **res['stats']}, ensure_ascii=False))
        print(f'runs/{a.seed_id}/recall.md')
    elif a.cmd == 'regress':
        for row in recall.regress():
            diff = '；'.join(f'{k} {a_}→{b}' for k, (a_, b) in row['changed'].items()) or '无变化'
            print(f"{row['seed_id']}（源码 {row['src_root']}）：{diff}")
        print(f'回放结果：{recall.REGRESS}')
    else:
        print(report.render(a.seed_id, a.refresh_experience))


if __name__ == '__main__':
    main()
