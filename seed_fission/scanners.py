"""模式扫描：把种子缺陷泛化成规则，在全仓同一枚举族内确定性扫描。结果只是候选，需逐条判定。"""
import collections
import os
import re

from .config import ENUM_DIR, SRC_ROOT

_SUB = re.compile(r'^\s+(\w+)\(ConfigType\.(\w+)\s*,\s*"([^"]*)"', re.M)
_CFG = re.compile(r'^\s+(\w+)\("([^"]*)",\s*"[^"]*",\s*\(short\)\s*(\d+)', re.M)
_SUB_CODE = re.compile(r'^\s+(\w+)\(ConfigType\.\w+\s*,[^\n]*?,\s*(\d{4,})\s*\)', re.M)
_CFG_SET = re.compile(r'Set<ConfigType>\s+(\w+)\s*=\s*Sets\.newHashSet\(([^;]*)\);')
_COLLECTION = re.compile(r'(?:List\.of|Set\.of|Arrays\.asList|Sets\.newHashSet|Lists\.newArrayList|ImmutableList\.of)\(([^;()]*)\)')
_SUB_REF = re.compile(r'(?<![\w.])SubConfigType\.(\w+)')
_CFG_REF = re.compile(r'(?<![\w.])ConfigType\.(\w+)')


def _enum_src(name):
    """枚举源码：显式枚举目录没有时在源码根里找同名文件（源码根可能只含部分仓库）；都没有返回空串。"""
    if ENUM_DIR is not None:
        f = ENUM_DIR / name
        if f.exists():
            return f.read_text(encoding='utf-8')
    if not os.path.isdir(SRC_ROOT):
        return ''
    for d, _, files in os.walk(SRC_ROOT, followlinks=True):
        if name in files and 'node_modules' not in d:
            return open(os.path.join(d, name), encoding='utf-8', errors='ignore').read()
    return ''


def load_enums():
    sub_src = _enum_src('SubConfigType.java')
    cfg_src = _enum_src('ConfigType.java')
    parent = {m[0]: m[1] for m in _SUB.findall(sub_src)}
    sub_name = {m[0]: m[2] for m in _SUB.findall(sub_src)}
    cfg = {m[0]: {'name': m[1], 'type': int(m[2])} for m in _CFG.findall(cfg_src)}
    code = {m[0]: int(m[1]) for m in _SUB_CODE.findall(sub_src)}
    sets = {m[0]: re.findall(r'\w+', m[1]) for m in _CFG_SET.findall(cfg_src)}
    children = collections.defaultdict(list)
    for s, p in parent.items():
        children[p].append(s)
    return {'parent': parent, 'sub_name': sub_name, 'cfg': cfg, 'children': dict(children), 'code': code, 'sets': sets}


def _norm(s):
    return s.replace('_', '').lower()


def in_family(name, family):
    return bool(family) and _norm(name).startswith(_norm(family))


def guess_family(source_lines):
    """种子源码里引用最多的枚举前缀；首段过短时取前两段（如 Ad_Law）。"""
    refs = _SUB_REF.findall('\n'.join(source_lines)) + _CFG_REF.findall('\n'.join(source_lines))
    heads = collections.Counter()
    for r in refs:
        parts = [p for p in re.split(r'_|(?<=[a-z])(?=[A-Z])', r) if p]
        if parts:
            heads[parts[0] if len(parts[0]) > 3 or len(parts) == 1 else parts[0] + '_' + parts[1]] += 1
    return heads.most_common(1)[0][0] if heads else ''


def _java_files():
    for root, _, files in os.walk(SRC_ROOT, followlinks=True):
        if '/test/' in root or 'node_modules' in root:
            continue
        for f in files:
            if f.endswith('.java'):
                p = os.path.join(root, f)
                yield os.path.relpath(p, SRC_ROOT), open(p, encoding='utf-8', errors='ignore').read()


def _line(text, offset):
    return text.count('\n', 0, offset) + 1


def enum_parent_mismatch(family, enums):
    """同一语句里 ConfigType.X 与 SubConfigType.Y 搭配，Y 的父级必须是 X。"""
    parent, hits = enums['parent'], []
    for path, text in _java_files():
        for m in re.finditer(r'[^;{}]*ConfigType\.\w+[^;{}]*;', text):
            stmt = m.group(0)
            cfgs = [x for x in _CFG_REF.findall(stmt) if x in enums['cfg']]
            subs = [x for x in _SUB_REF.findall(stmt) if x in parent]
            if len(set(cfgs)) != 1 or not subs:
                continue
            bad = [s for s in subs if parent[s] != cfgs[0]]
            if bad and (in_family(cfgs[0], family) or any(in_family(s, family) for s in bad)):
                start = m.start() + len(stmt) - len(stmt.lstrip())
                hits.append({'rule': 'enum_parent_mismatch', 'path': path, 'line': _line(text, start),
                             'detail': f'ConfigType.{cfgs[0]} 搭配 ' + '、'.join(f'{s}（父级应为 {parent[s]}）' for s in bad),
                             'stmt': ' '.join(stmt.split())[:220]})
    return hits


def enum_set_incomplete(family, enums):
    """SubConfigType 集合字面量：成员重复，或同一父级的子项没列全。"""
    parent, children, hits = enums['parent'], enums['children'], []
    for path, text in _java_files():
        for m in _COLLECTION.finditer(text):
            args = [a.strip() for a in m.group(1).split(',') if a.strip()]
            items = [_SUB_REF.fullmatch(a).group(1) for a in args if _SUB_REF.fullmatch(a)]
            if not items or len(items) != len(args) or not any(in_family(s, family) for s in items):
                continue
            dup = [s for s, c in collections.Counter(items).items() if c > 1]
            parents = {parent.get(s) for s in items}
            missing = []
            if len(parents) == 1 and None not in parents:
                missing = [s for s in children.get(parents.pop(), []) if s not in items and in_family(s, family)]
            if dup or missing:
                detail = []
                if dup:
                    detail.append('重复：' + '、'.join(dup))
                if missing:
                    detail.append('同父级未列入：' + '、'.join(missing))
                hits.append({'rule': 'enum_set_incomplete', 'path': path, 'line': _line(text, m.start()),
                             'detail': '；'.join(detail), 'stmt': ' '.join(m.group(0).split())[:220],
                             'strength': '强' if dup else '弱（可能是有意取子集）'})
    return hits


SCANNERS = {'enum_parent_mismatch': enum_parent_mismatch, 'enum_set_incomplete': enum_set_incomplete}
