"""经验库：缺陷模式与误报类型。按主题键合并，同键算复用，新键新增；每次更新后重写阅读视图。"""
import datetime
import json

from .config import EXPERIENCE

_FILES = {'patterns': EXPERIENCE / 'patterns.json', 'false_positives': EXPERIENCE / 'false_positives.json'}


def load():
    return {k: json.loads(p.read_text(encoding='utf-8')) if p.exists() else [] for k, p in _FILES.items()}


def update(seed_id, exp):
    """exp 来自 findings.json 的 experience 字段：{'patterns': [...], 'false_positives': [...]}"""
    store, today = load(), datetime.date.today().isoformat()
    change = {'new': [], 'reused': []}
    for kind in _FILES:
        index = {e['key']: e for e in store[kind]}
        for item in exp.get(kind, []):
            old = index.get(item['key'])
            if old is None:
                entry = {**item, 'hits': 1, 'sources': [seed_id], 'created': today, 'updated': today}
                store[kind].append(entry)
                index[item['key']] = entry
                change['new'].append({'kind': kind, 'key': item['key'], 'name': item['name']})
                continue
            if seed_id not in old['sources']:
                old['sources'].append(seed_id)
                old['hits'] += 1
            for field, value in item.items():
                if isinstance(value, list):
                    old[field] = list(dict.fromkeys([*old.get(field, []), *value]))
                elif field == 'probe':
                    old[field] = value
                elif field not in ('key',):
                    old.setdefault(field, value)
            old['updated'] = today
            change['reused'].append({'kind': kind, 'key': item['key'], 'name': old['name']})
    EXPERIENCE.mkdir(parents=True, exist_ok=True)
    for kind, path in _FILES.items():
        path.write_text(json.dumps(store[kind], ensure_ascii=False, indent=1), encoding='utf-8')
    _write_view(store)
    return change


def _write_view(store):
    lines = ['# 经验库视图', '', '由 experience/*.json 自动生成，改经验请改 JSON。', '', '## 缺陷模式', '']
    for e in sorted(store['patterns'], key=lambda e: -e['hits']):
        lines += [f"### {e['name']}（{e['key']}）", '',
                  f"- 长什么样：{e.get('signature', '')}",
                  f"- 怎么找：{'；'.join(e.get('how_to_find', []))}",
                  f"- 断言写法：{e.get('assertion', '')}",
                  *([f"- 探针：`{e['probe']}`"] if e.get('probe') else []),
                  f"- 命中 {e['hits']} 次，来源：{'、'.join(e['sources'])}", '']
    lines += ['## 误报类型', '']
    for e in store['false_positives']:
        lines += [f"- **{e['name']}**（{e['key']}）：{e.get('reason', '')}。命中 {e['hits']} 次，来源：{'、'.join(e['sources'])}"]
    (EXPERIENCE / 'view.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
