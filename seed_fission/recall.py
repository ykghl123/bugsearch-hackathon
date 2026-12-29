"""召回：按关系类型 F1–F6 分路取候选，加孪生逐行对比和模式扫描。产物供判定步骤逐条核对。"""
import os
from pathlib import Path
import collections
import difflib
import json
import re
import time

from . import experience, fixdiff, scanners
from .srcindex import SrcIndex
from .config import PRD_ROOT, RUNS, SRC_ROOT
from .graph import Graph, read_lines

ROUTE_DESC = {
    'F1': '同一被调方法的其他调用入口', 'F2': '同一契约的平行实现', 'F3': '下游函数（接口落到实现，最多 5 跳）',
    'F4': '同一条款的其他实现', 'F5': '关联条款', 'F6': '验收场景', 'UP': '调用方（影响链）',
    'SRC': '源码兜底（图谱缺失、行号漂移或缺边时，按源码调用图补的同入口 / 下游 / 调用方）',
    'FX': '修复前写法残留（commit 种子：被替换的写法在全部源码中的残留，含 SQL 条件与调用链归一化核对）',
}
_ENUM_REF = re.compile(r'\b((?:Sub)?ConfigType|\w+(?:Group|Enum|Mapper|Type))\.([A-Z]\w+)\b')


def _norm(line):
    return re.sub(r'\s+', ' ', re.sub(r'//.*', '', line)).strip()


def _diff(g, a, b):
    keep = lambda ls: [x for x in map(_norm, ls) if x and not x.startswith('*') and not x.startswith('/*')]
    return [x for x in difflib.unified_diff(keep(g.source(a)), keep(g.source(b)), lineterm='', n=0)
            if x[:1] in '+-' and x[:3] not in ('+++', '---')]


def _static_block(lines, k):
    """第 k 行所在的 static { } 初始化块的行范围；不在块内返回 None。"""
    for a in range(k, -1, -1):
        if re.match(r'\s*static\s*\{', lines[a]):
            depth = 0
            for b in range(a, len(lines)):
                depth += lines[b].count('{') - lines[b].count('}')
                if depth == 0:
                    return (a, b) if b >= k else None
    return None


def _seed_fields(g, seed):
    """种子源码引用的、本文件声明的静态字段。"""
    text = '\n'.join(read_lines(g.code[seed]['path']))
    body = '\n'.join(g.source(seed))
    return [f for f in dict.fromkeys(re.findall(r'\b([a-z]\w+)\b', body))
            if re.search(r'static\s+[\w<>, ]+\s+' + f + r'\s*=', text)]


def _field_domain(g, seed, enums):
    """种子只引用集合字段时，顺着装填条件 if (ConfigType.SET.contains(..)) field.add(..) 解析出枚举成员。"""
    lines = read_lines(g.code[seed]['path'])
    cfgs, set_names = set(), set()
    for f in _seed_fields(g, seed):
        for k, l in enumerate(lines):
            if re.search(r'\b' + f + r'\.(?:add|put)\(', l):
                for j in range(k - 1, max(k - 8, -1), -1):
                    sets = re.findall(r'ConfigType\.([A-Z][A-Z0-9_]+)\.contains', lines[j])
                    if sets:
                        for name in sets:
                            set_names.add(name)
                            cfgs.update(enums['sets'].get(name, []))
                        break
    subs = [x for c in sorted(cfgs) for x in enums['children'].get(c, [])]
    return sorted(cfgs), subs, sorted(set_names)


def _accessors(g, seed):
    """与种子字段在同一初始化块里装填的字段族，以及读取它们的短方法；按形态和命名找出离群者。"""
    path = g.code[seed]['path']
    lines = read_lines(path)
    group = set()
    for f in _seed_fields(g, seed):
        for k, l in enumerate(lines):
            if re.search(r'\b' + f + r'\.(?:add|put)\(', l):
                blk = _static_block(lines, k)
                if blk:
                    group.update(re.findall(r'\b([a-z]\w+)\.(?:add|put)\(', '\n'.join(lines[blk[0]:blk[1] + 1])))
    if not group:
        return []
    out = []
    for i, n in g.code.items():
        if n['path'] != path or n['label'] != 'Method' or not n['start'] or n['end'] - n['start'] > 8:
            continue
        body = g.source(i)
        used = [f for f in group if re.search(r'\b' + f + r'\b', '\n'.join(body))]
        if len(used) != 1:
            continue
        stmt = ' '.join(x.strip() for x in body[1:-1])
        stem = re.sub(r'^(get|is|has|list)', '', n['name']).lower()
        out.append({**g.brief(i), 'field': used[0], 'shape': re.sub(r'\b' + used[0] + r'\b', 'F', stmt),
                    'stmt': stmt, 'name_mismatch': stem not in used[0].lower(), 'seed': i == seed})
    for kind in {x['method'].split('.')[-1][:2] for x in out}:
        same = [x for x in out if x['method'].split('.')[-1][:2] == kind]
        common = collections.Counter(x['shape'] for x in same).most_common(1)[0][0]
        for x in same:
            x['shape_outlier'] = x['shape'] != common
    return sorted(out, key=lambda x: x['lines'][0])


def _clauses_by_codes(g, codes):
    """图谱条款文本是截断的，回到 PRD 原文按行找编号，再落到该行或其上方最近的条款节点。"""
    pat = re.compile(r'(?<!\d)(?:' + '|'.join(map(str, codes)) + r')(?!\d)')
    by_doc = collections.defaultdict(list)
    for p, v in g.prd.items():
        if v['line']:
            by_doc[v['doc'].split('/')[-1]].append((v['line'], p))
    found = set()
    for doc, nodes in by_doc.items():
        f = PRD_ROOT / doc
        if not f.exists():
            continue
        nodes.sort()
        for k, line in enumerate(f.read_text(encoding='utf-8').split('\n'), 1):
            if pat.search(line):
                above = [ln for ln, _ in nodes if ln <= k]
                if above:
                    found.update(p for ln, p in nodes if ln == max(above))
    return found


def _walk(root, names=None):
    """遍历目录下的文件，跟随软链（源码根可以用软链拼装多个仓库）。"""
    for d, _, files in os.walk(root, followlinks=True):
        for f in files:
            if names is None or f in names:
                yield Path(d) / f


def _depends_on(caller_repo, module):
    """调用方仓库的 pom 是否引用了种子所在模块（跨仓调用是否真的是同一份代码）。"""
    root = SRC_ROOT / caller_repo
    return any(f'<artifactId>{module}</artifactId>' in p.read_text(encoding='utf-8', errors='ignore')
               for p in _walk(root, ('pom.xml',)) if 'node_modules' not in p.parts)


def _text_callers(g, seed, known):
    """图谱缺 CALLS 边时的兜底：全仓源码检索种子的调用点，落到所在方法，图谱里没有的才补上。
    `类名.方法名(` 为强匹配；文件提到类名且出现 `.方法名(` 为弱匹配，需研判确认。"""
    n = g.code[seed]
    cls, name = g.brief(seed)['method'].split('.')[-2:]
    module = n['path'].split('/')[1]
    strong = re.compile(r'\b' + cls + r'\.' + name + r'\s*\(')
    weak = re.compile(r'\.' + name + r'\s*\(')
    deps, hits = {}, []
    for path, text in scanners._java_files():
        if name not in text or path == n['path']:
            continue
        mentions_cls = re.search(r'\b' + cls + r'\b', text) is not None
        for k, line in enumerate(text.split('\n'), 1):
            kind = 'strong' if strong.search(line) else ('weak' if mentions_cls and weak.search(line) else None)
            if not kind:
                continue
            node = g.enclosing(path, k)
            if node in known:
                continue
            repo = path.split('/')[0]
            cross = repo != n['repo']
            if cross and repo not in deps:
                deps[repo] = _depends_on(repo, module)
            hits.append({'path': path, 'line': k, 'text': line.strip()[:200], 'kind': kind, 'node': node,
                         'method': g.brief(node)['method'] if node else None, 'repo': repo, 'cross_repo': cross,
                         'depends': deps.get(repo, True) if cross else True, 'module': module})
    return hits


MAX_SIBLING_FAN_IN = 5  # isLeader、工具类这种被到处调用的方法，不按"同样调用"展开兄弟
_CRON = re.compile(r'"((?:[\w*?/,#LW-]+\s+){5,6}[\w*?/,#LW-]+)"')
_CONF_KEY = re.compile(r'static\s+final\s+String\s+(\w+)\s*=\s*"([A-Z][A-Z0-9_]{3,}|[a-z][\w-]*(?:\.[\w-]+){1,})"')
_CONF_EXT = ('.yml', '.yaml', '.properties', '.conf', '.sh', '.env', '.json', '.xml')


def _bigrams(text):
    return {a + b for seg in re.findall(r'[\u4e00-\u9fff]+', text) for a, b in zip(seg, seg[1:])}


def _class_doc(path):
    m = re.search(r'/\*\*(.*?)\*/', '\n'.join(read_lines(path)), re.S)
    return ' ' + m.group(1) if m else ''


def _clauses_by_neighbors(g, neighbors, desc, class_doc):
    """种子无定位边、也无同域编号：取同入口 / 下游方法（工具方法除外）的定位条款，并在这些条款所在的 PRD 文档内，
    按汉字二元组重合度补上最相关的条款。现象描述的重合计 2 分、类注释计 1 分，至少 3 分。"""
    neighbors = [c for c in neighbors if len(set(g.calls_in(c))) <= MAX_SIBLING_FAN_IN]
    base = {l['prd'] for c in neighbors for l in g.loc_by_code.get(c, []) if l['type'] == 'IMPLEMENTED_BY' and l['prd'] in g.prd}
    docs, qd, qc = {g.prd[p]['doc'] for p in base}, _bigrams(desc), _bigrams(class_doc)
    scored = {p: 2 * len(qd & (b := _bigrams(n['name'] + n['text']))) + len(qc & b) for p, n in g.prd.items() if n['doc'] in docs}
    best = max(scored.values(), default=0)
    return base | {p for p, sc in scored.items() if sc >= max(3, best - 1)}


MAX_SECTION = 20


def _subtree(g, p, depth=2):
    out, frontier = set(), {p}
    for _ in range(depth):
        frontier = {c for f in frontier for c in g.prd_children[f]} - out
        out |= frontier
    return out


def _section_fill(g, clauses):
    """同节补齐：某个父条款往下两层内已有 2 条以上、且至少三分之一被召回，就补上它两层内的其余条款
    （同一张配置表的其他行、行下的补充说明）。子树超过 MAX_SECTION 条的父条款不展开，避免把整章拉进来。"""
    ups = {a for c in clauses for b in g.prd_parent[c] for a in (b, *g.prd_parent[b])}
    add = set()
    for a in ups:
        sub = _subtree(g, a)
        hit = len(sub & clauses)
        if len(sub) <= MAX_SECTION and hit >= 2 and 3 * hit >= len(sub):
            add |= {q for q in sub if q in g.prd}
    return add - clauses


MAX_DEPTH, MAX_DOWNSTREAM = 5, 80
_ACCESSOR = re.compile(r'^(get|set|is)[A-Z]')


def _downstream(g, starts, depth=MAX_DEPTH, cap=MAX_DOWNSTREAM):
    """沿 CALLS 向下走到 depth 跳，接口方法落到实现。只走同仓；工具方法（扇入超上限）收录但不再展开；
    三行以内的 get / set / is 访问器跳过。返回 (节点, 从起点到它的路径)。"""
    repo = g.code[starts[0]]['repo']
    seen, out, frontier = set(starts), [], [(s, [s]) for s in starts]
    for _ in range(depth):
        nxt = []
        for i, path in frontier:
            for j in g.calls_out_resolved(i):
                n = g.code[j]
                if j in seen or n['repo'] != repo or n['label'] != 'Method':
                    continue
                seen.add(j)
                if _ACCESSOR.match(n['name'] or '') and n['start'] and n['end'] - n['start'] <= 2:
                    continue
                out.append((j, path + [j]))
                if len(set(g.calls_in(j))) <= MAX_SIBLING_FAN_IN or g.impls(j):
                    nxt.append((j, path + [j]))
                if len(out) >= cap:
                    return out
        frontier = nxt
    return out


_ENUM_DECL = re.compile(r'\benum\s+(\w+)[^{]*\{\s*((?:[A-Z][A-Z0-9_]*\s*(?:\([^)]*\))?\s*,\s*)*[A-Z][A-Z0-9_]*\s*(?:\([^)]*\))?)\s*[;}]')
_ENUM_USE = re.compile(r'\b([A-Z]\w*)\.([A-Z][A-Z0-9_]+)\b')


def _camel_tokens(name):
    return {t.lower() for t in re.findall(r'[A-Z]?[a-z]+|[A-Z]+(?![a-z])', name or '')}


def _small_enums():
    """源码中常量不超过 20 个的枚举：枚举名 → 常量列表。"""
    if not hasattr(_small_enums, 'cache'):
        idx = {}
        for _, text in scanners._java_files():
            for m in _ENUM_DECL.finditer(text):
                consts = re.findall(r'([A-Z][A-Z0-9_]*)\s*(?:\([^)]*\))?\s*(?:,|$)', m.group(2))
                if 2 <= len(consts) <= 20:
                    idx.setdefault(m.group(1), consts)
        _small_enums.cache = idx
    return _small_enums.cache


def _name_const_mismatch(g, ids):
    """方法名点名了枚举的某个常量，方法体用的却是同枚举的另一个常量（如 recordPending 里写 Scope.PUBLISHED）。
    只比较各常量独有的词，所有常量共有的词不算。"""
    enums, hits = _small_enums(), []
    for i in dict.fromkeys(ids):
        name_tokens = _camel_tokens(g.code[i]['name'])
        src = g.source(i)
        for k, line in enumerate(src, g.code[i]['start'] or 1):
            for e, c in _ENUM_USE.findall(line):
                consts = enums.get(e)
                if not consts or c not in consts:
                    continue
                toks = {x: set(x.lower().split('_')) for x in consts}
                common = set.intersection(*toks.values())
                own = {x: t - common for x, t in toks.items()}
                named = [x for x in consts if own[x] & name_tokens]
                if named and c not in named and own[c]:
                    hits.append({**g.brief(i), 'line': k, 'text': line.strip()[:200], 'used': f'{e}.{c}', 'named': named})
    return hits


_ANY_WORDS = re.compile(r'存在|任一|任意|只要|至少一|\bany\b', re.I)
_ALL_WORDS = re.compile(r'全部|所有|均为|都要|每个都|\ball\b|\bevery\b', re.I)


def _javadoc(path, start):
    """方法上方紧邻的注释（跳过注解），没有返回空串。"""
    lines, k = read_lines(path), (start or 1) - 2
    while k >= 0 and lines[k].strip().startswith('@'):
        k -= 1
    if k < 0 or not lines[k].strip().endswith('*/'):
        return ''
    end = k
    while k >= 0 and '/**' not in lines[k] and '/*' not in lines[k]:
        k -= 1
    return ' '.join(l.strip().lstrip('/*').rstrip('*/').strip() for l in lines[max(k, 0):end + 1])


def _quantifier_mismatch(g, ids):
    """注释的量词与代码不符：注释说「存在 / 任一」而代码只用 allMatch，或注释说「全部 / 所有」而代码只用 anyMatch。"""
    hits = []
    for i in dict.fromkeys(ids):
        n = g.code[i]
        doc, body = _javadoc(n['path'], n['start']), g.source(i)
        text = '\n'.join(body)
        uses_all, uses_any = 'allMatch(' in text, 'anyMatch(' in text or 'noneMatch(' in text
        kind = ('注释说存在 / 任一，代码用 allMatch' if _ANY_WORDS.search(doc) and uses_all and not uses_any else
                '注释说全部 / 所有，代码用 anyMatch' if _ALL_WORDS.search(doc) and uses_any and not uses_all else None)
        if kind:
            k = next(k for k, l in enumerate(body, n['start'] or 1) if ('allMatch(' if uses_all else 'Match(') in l)
            hits.append({**g.brief(i), 'line': k, 'kind': kind, 'doc': doc[:160], 'text': body[k - (n['start'] or 1)].strip()[:200]})
    return hits


def _locate_field(g, name, path_suffix):
    """种子是字段或常量（图谱只建到方法）：在种子文件里找到定义行，落到引用它最多的方法上。"""
    for path in (p for p in g.by_path if p.endswith(path_suffix)):
        lines = read_lines(path)
        decl = next((k for k, l in enumerate(lines, 1) if re.search(rf'\b{name}\s*=', l) and not l.strip().startswith('//')), None)
        if not decl:
            continue
        users = collections.Counter(g.enclosing(path, k) for k, l in enumerate(lines, 1) if k != decl and re.search(rf'\b{name}\b', l))
        users.pop(None, None)
        if users:
            return users.most_common(1)[0][0], {'name': name, 'path': path, 'line': decl, 'decl': lines[decl - 1].strip(),
                                                'users': [u for u, _ in users.most_common()]}
    raise KeyError(f'图谱和源码里都找不到 {name} @ {path_suffix}')


def _config_files():
    for p in _walk(SRC_ROOT):
        if p.suffix in _CONF_EXT and p.is_file() and not {'node_modules', 'target', 'test', '.git'} & set(p.parts):
            yield str(p.relative_to(SRC_ROOT)), p.read_text(encoding='utf-8', errors='ignore')


def _field_peers(field):
    """常量种子的平行对照：其他文件的同名字段、同形态字面量（目前识别 cron 表达式），以及种子文件里配置键在配置文件中的取值。"""
    name, path = field['name'], field['path']
    cron = _CRON.search(field['decl'])
    same_name, same_shape, conf = [], [], []
    for p, text in scanners._java_files():
        for k, l in enumerate(text.split('\n'), 1):
            if p == path and k == field['line']:
                continue
            if re.search(rf'\b{name}\s*=', l):
                same_name.append({'path': p, 'line': k, 'text': l.strip()[:200]})
            elif cron and (m := _CRON.search(l)) and ('cron' in l.lower() or 'CRON' in l):
                same_shape.append({'path': p, 'line': k, 'text': l.strip()[:200], 'value': m.group(1)})
    keys = dict(_CONF_KEY.findall('\n'.join(read_lines(path))))
    for p, text in _config_files() if keys else ():
        for k, l in enumerate(text.split('\n'), 1):
            for const, key in keys.items():
                if key in l:
                    conf.append({'path': p, 'line': k, 'text': l.strip()[:200], 'key': key, 'const': const})
    return {'same_name': same_name, 'same_shape': same_shape, 'config_keys': conf}


def _probes(g, ids, patterns):
    """经验库里带 probe 正则的模式，在种子及同入口、下游方法所在文件里检索。"""
    hits = []
    for path in dict.fromkeys(g.code[i]['path'] for i in ids):
        for k, l in enumerate(read_lines(path), 1):
            for e in patterns:
                if e.get('probe') and re.search(e['probe'], l):
                    hits.append({'pattern': e['key'], 'path': path, 'line': k, 'text': l.strip()[:200]})
    return hits


def _aligned(g, i, lines_cache={}):
    """图谱节点的行号与源码一致：方法名出现在图谱给的起始行附近。"""
    n = g.code[i]
    if n['path'] not in lines_cache:
        lines_cache[n['path']] = read_lines(n['path'])
    L, s = lines_cache[n['path']], n['start'] or 0
    return 0 < s <= len(L) and re.search(r'\b' + re.escape(n['name'] or '') + r'\b', ' '.join(L[max(0, s - 3):s + 2])) is not None


def _graph_check(g, ix):
    """图谱与源码一致性：源码根里存在的仓库，逐个方法核对行号；统计源码有、图谱没有的方法和语句。"""
    repos = {n['repo'] for n in ix.nodes.values()}
    nodes = [i for i, n in g.code.items() if n['label'] == 'Method' and n['repo'] in repos]
    missing_file = [i for i in nodes if g.code[i]['path'] not in ix.text]
    drift = [i for i in nodes if g.code[i]['path'] in ix.text and not _aligned(g, i)]
    known = {(g.code[i]['path'], g.code[i]['name']) for i in nodes}
    only_src = [i for i, n in ix.nodes.items() if (n['path'], n['name']) not in known]
    return {'graph_methods': len(nodes), 'src_methods': len(ix.nodes),
            'graph_missing_file': len(missing_file), 'drift': len(drift),
            'drift_files': sorted({g.code[i]['path'] for i in drift}),
            'src_only': len(only_src), 'src_only_sql': sum(1 for i in only_src if ix.nodes[i]['kind'] == 'xml' or ix.sql(i))}


def _src_routes(g, ix, seed_path, seed_name, have):
    """按源码调用图取同入口 / 下游 / 调用方，图谱路线里已有的（同文件同名）不重复。"""
    s = ix.find(seed_name, seed_path)
    if not s:
        return []
    out, seen = [], set(have) | {(seed_path, seed_name)}

    def put(j, why):
        n = ix.nodes[j]
        if (n['path'], n['name']) not in seen and '/test/' not in n['path']:
            seen.add((n['path'], n['name']))
            out.append({**ix.brief(j), 'why': '源码兜底：' + why})
    callers = list(ix.inn.get(s, ()))
    for c in callers:
        for o in ix.out.get(c, ()):
            if ix.nodes[o]['path'] == seed_path:
                put(o, f"与种子同被 {ix.nodes[c]['name']} 调用")
    for ce in ix.out.get(s, ()):
        fan = ix.inn.get(ce, ())
        for o in fan if len(fan) <= MAX_SIBLING_FAN_IN else ():
            put(o, f"同样调用 {ix.nodes[ce]['name']}")
    frontier, depth = [s], 0
    while frontier and depth < MAX_DEPTH:
        depth += 1
        nxt = []
        for f in frontier:
            for j in ix.out.get(f, ()):
                if ix.nodes[j]['repo'] == ix.nodes[s]['repo'] and (ix.nodes[j]['path'], ix.nodes[j]['name']) not in seen:
                    put(j, f'下游第 {depth} 跳')
                    if len(ix.inn.get(j, ())) <= MAX_SIBLING_FAN_IN:
                        nxt.append(j)
        frontier = nxt
    for c in callers:
        put(c, '直接调用种子')
        for c2 in ix.inn.get(c, ()):
            put(c2, f"经 {ix.nodes[c]['name']} 两跳")
    return out


def run(seed_id, method, path_suffix, desc='', family='', received=None, out_root=None, before='', after=''):
    """out_root 缺省写 runs/<seed_id> 并记时间线；回放检查时写到别处，不碰正式结果。"""
    received = received or time.time()
    g = Graph()
    try:
        seed, field = g.find_method(method, path_suffix), None
    except KeyError:
        seed, field = _locate_field(g, method, path_suffix)
    callees, callers = list(dict.fromkeys(g.calls_out(seed))), list(dict.fromkeys(g.calls_in(seed)))
    seed_src = g.source(seed)
    family = family or scanners.guess_family(seed_src + sum((g.source(c) for c in callees), []))
    domain = {f'{a}.{b}' for a, b in _ENUM_REF.findall('\n'.join(seed_src + sum((g.source(c) for c in callees), [])))}
    enums = scanners.load_enums()
    field_cfgs, field_subs, field_sets = _field_domain(g, seed, enums)
    domain |= {f'ConfigType.{c}' for c in field_cfgs + field_sets} | {f'SubConfigType.{x}' for x in field_subs}
    domain_codes = sorted({enums['code'][x.split('.', 1)[1]] for x in domain
                           if x.startswith('SubConfigType.') and x.split('.', 1)[1] in enums['code']})

    routes = {k: {} for k in ROUTE_DESC}

    def add(route, i, why):
        if i != seed and i not in routes[route] and (SRC_ROOT / g.code[i]['path']).exists():
            routes[route][i] = {**g.brief(i), 'why': why}

    for c in callers:
        for o in g.calls_out(c):
            if g.code[o]['path'] == g.code[seed]['path']:
                add('F1', o, f'与种子同被 {g.code[c]["name"]} 调用')
    for ce in callees:
        for o in g.calls_in(ce):
            add('F1', o, f'同样调用 {g.code[ce]["name"]}')
    if field:
        for u in field['users'][1:]:
            add('F1', u, f'同样读取种子字段 {field["name"]}')
        for m in g.by_path[field['path']]:
            if m in (seed, *callers) or m in field['users']:
                continue
            add('F1', m, f'与种子字段同类的方法（{field["name"]} 所在类）')
            for ce in g.calls_out(m):
                fan_in = set(g.calls_in(ce))
                for o in fan_in if len(fan_in) <= MAX_SIBLING_FAN_IN else ():
                    if g.code[o]['path'] != field['path']:
                        add('F1', o, f'与同类方法 {g.code[m]["name"]} 同样调用 {g.code[ce]["name"]}')
    seed_twins = g.twins(seed)
    for t in seed_twins:
        add('F2', t, '种子孪生（同 AST 指纹或同名异文件）')
    twin_pairs = [(seed, t) for t in seed_twins]
    core_callees = [ce for ce in callees if len(set(g.calls_in(ce))) <= MAX_SIBLING_FAN_IN]
    for ce in core_callees:
        for t in g.twins(ce):
            add('F2', t, f'被调方 {g.code[ce]["name"]} 的孪生')
            twin_pairs.append((ce, t))
    for t, x in g.out.get(seed, []) + g.inn.get(seed, []):
        if t in ('OVERRIDES', 'IMPLEMENTS') and x in g.code:
            add('F2', x, t)
    for ce in callees:
        add('F3', ce, '种子直接调用（CALLS 种子→此方法）')
    starts = [seed] + ([m for m in g.by_path[field['path']] if m != seed and m not in callers] if field else [])
    for i, path in _downstream(g, starts):
        add('F3', i, f"下游第 {len(path) - 1} 跳：{' → '.join(g.code[x]['name'] for x in path)}")
    text_callers = _text_callers(g, seed, {seed, *callers})
    for h in text_callers:
        if h['node'] and h['depends']:
            dep = f"跨仓，{h['repo']} 的 pom 依赖 {h['module']}" if h['cross_repo'] else '同仓'
            add('UP', h['node'], f"文本补查：{h['path'].split('/')[-1]}:{h['line']} 调用种子，图谱无此 CALLS 边（{dep}；{'强' if h['kind'] == 'strong' else '弱'}匹配）")
            for c2 in g.calls_in(h['node']):
                add('UP', c2, f"经 {g.code[h['node']]['name']} 两跳（第一跳来自文本补查）")
        elif h['node'] and not h['depends']:
            add('F2', h['node'], f"文本补查：{h['repo']} 有同名调用但不依赖 {h['module']}，可能是跨仓副本（F7 候选）")
    for c in callers:
        add('UP', c, '直接调用种子')
        for c2 in g.calls_in(c):
            add('UP', c2, f'经 {g.code[c]["name"]} 两跳')

    core = {seed, *core_callees, *seed_twins, *(field or {}).get('users', [])}
    clauses = {l['prd'] for c in core for l in g.loc_by_code.get(c, []) if l['type'] == 'IMPLEMENTED_BY'}
    clause_source = 'graph'
    if not clauses and domain_codes:
        clauses = _clauses_by_codes(g, domain_codes)
        clause_source = 'text'
    if not clauses:
        clauses = _clauses_by_neighbors(g, [*routes['F1'], *routes['F3']], desc, _class_doc(g.code[seed]['path']))
        clause_source = 'neighbor'
    section_added = _section_fill(g, clauses)
    clauses |= section_added
    for p in clauses:
        for l in g.loc_by_prd[p]:
            if l['code'] in g.code and l['code'] not in core:
                add('F6' if l['type'] == 'EXERCISES' else 'F4', l['code'], f'同条款 {p}「{g.prd[p]["name"]}」 conf={l["conf"]}')
        for t, q in g.prd_nb[p]:
            if q in g.prd and q not in clauses:
                for l in g.loc_by_prd[q]:
                    if l['code'] in g.code:
                        add('F5', l['code'], f'关联条款 {t} {q}「{g.prd[q]["name"]}」')
    for c in core:
        for l in g.loc_by_code.get(c, []):
            if l['type'] == 'EXERCISES':
                add('F6', c, f'EXERCISES ← {l["prd"]}')
    for route in ('F4', 'F5'):
        for i, item in routes[route].items():
            text = '\n'.join(g.source(i))
            item['in_domain'] = (any(d in text for d in domain) or any(str(c) in text for c in domain_codes)
                                 or scanners.in_family(g.code[i]['name'], family))

    ix = SrcIndex()
    graph_check = _graph_check(g, ix)
    have = {(x['path'], x['method'].split('.')[-1]) for r in routes.values() for x in r.values()}
    routes['SRC'] = {x['id']: x for x in _src_routes(g, ix, g.code[seed]['path'], g.code[seed]['name'], have)}
    fix = fixdiff.residue(ix, before, after) if before or after else None
    for h in (fix or {}).get('java', []) + (fix or {}).get('sql', []):
        key = f"{h['path']}:{h['line']}"
        if key not in routes['FX'] and not (h['path'] == g.code[seed]['path'] and h['method'].split('.')[-1] == g.code[seed]['name']):
            routes['FX'][key] = {**h, 'why': f"{h['role']}：{h['text'][:120]}"}
    scan = [h for fn in scanners.SCANNERS.values() for h in fn(family, enums)]
    exp = experience.load()
    probe_ids = [seed, *routes['F1'], *routes['F3']]
    result = {
        'seed_id': seed_id, 'desc': desc, 'family': family,
        'input': {'method': method, 'path': path_suffix, 'family_arg': family, 'before': before, 'after': after,
                  'src_root': os.path.relpath(SRC_ROOT, RUNS.parent) if not os.path.isabs(str(SRC_ROOT)) or str(SRC_ROOT).startswith(str(RUNS.parent)) else str(SRC_ROOT)},
        'graph_check': graph_check, 'fix_residue': fix,
        'seed': {**g.brief(seed), 'source': seed_src},
        'seed_field': field and {**field, 'users': [g.brief(u)['method'] for u in field['users']]},
        'field_peers': _field_peers(field) if field else None,
        'domain_refs': sorted(domain), 'domain_codes': domain_codes, 'clause_source': clause_source, 'section_added': sorted(section_added),
        'accessors': _accessors(g, seed),
        'probes': _probes(g, probe_ids, exp['patterns']),
        'text_callers': text_callers,
        'name_const_mismatch': _name_const_mismatch(g, [seed, *routes['F1'], *routes['F3']]),
        'quantifier_mismatch': _quantifier_mismatch(g, [seed, *g.by_path[g.code[seed]['path']], *routes['F1'], *routes['F3']]),
        'clauses': sorted(({'id': p, 'doc': g.prd[p]['doc'], 'line': g.prd[p]['line'], 'name': g.prd[p]['name'],
                            'text': g.prd[p]['text'][:200]} for p in clauses if p in g.prd), key=lambda x: (x['doc'], x['line'] or 0)),
        'routes': {k: list(v.values()) for k, v in routes.items()},
        'twin_diff': [{'a': g.brief(a), 'b': g.brief(b), 'diff': _diff(g, a, b)} for a, b in twin_pairs],
        'scan': scan,
        'experience': exp,
    }
    result['stats'] = {**{k: len(v) for k, v in result['routes'].items()},
                       'F4F5_in_domain': sum(x.get('in_domain', False) for r in ('F4', 'F5') for x in result['routes'][r]),
                       'clauses': len(result['clauses']), 'section_added': len(section_added), 'scan': len(scan),
                       'twin_pairs_with_diff': sum(bool(t['diff']) for t in result['twin_diff']),
                       'accessor_outliers': sum(x.get('shape_outlier', False) or x['name_mismatch'] for x in result['accessors']),
                       'probes': len(result['probes']), 'text_callers': len(text_callers),
                       'name_const_mismatch': len(result['name_const_mismatch']),
                       'quantifier_mismatch': len(result['quantifier_mismatch']),
                       'graph_drift': graph_check['drift'], 'graph_missing_file': graph_check['graph_missing_file'], 'src_only': graph_check['src_only'],
                       **({f'field_{k}': len(v) for k, v in result['field_peers'].items()} if field else {})}
    out = (out_root or RUNS) / seed_id
    out.mkdir(parents=True, exist_ok=True)
    (out / 'recall.json').write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding='utf-8')
    (out / 'recall.md').write_text(_digest(result), encoding='utf-8')
    if out_root is None:
        _log(out, received)
    return result


def _check_md(c):
    if not c:
        return []
    return ['## 图谱与源码一致性', '',
            f"- 源码根中的仓库：图谱方法 {c['graph_methods']} 个，源码解析方法 / 语句 {c['src_methods']} 个",
            f"- 图谱节点在源码中找不到文件：{c['graph_missing_file']}；行号漂移：{c['drift']}（{len(c['drift_files'])} 个文件）",
            f"- 源码有、图谱没有的方法 / 语句：{c['src_only']}（其中带 SQL 的 {c['src_only_sql']}）；这部分由 SRC 路线和 FX 反查兜底", '',
            *[f'  - 漂移文件：{p}' for p in c['drift_files'][:40]], '']


def _fix_md(f):
    if not f:
        return []
    return ['## 修复前写法反查（commit 种子）', '',
            f"- 被替换的写法：{'、'.join(f['weak_forms']) or '未识别'}；修复后写法：{'、'.join(f.get('strong_forms', []))}",
            f"- Java 层残留 {len(f['java'])} 处，SQL 条件残留 {len(f['sql'])} 处（只挡 null / 空串，调用链 3 跳内未按空白归一化）", '']


def _peers_md(fp):
    L = ['## 常量对照（种子是字段）', '']
    for key, title in (('same_name', '其他文件的同名字段'), ('same_shape', '同形态字面量（cron）'), ('config_keys', '配置键在配置文件中的出现')):
        L += [f'### {title}（{len(fp[key])}）', ''] + [f"- {x['path']}:{x['line']}  `{x['text']}`" for x in fp[key][:40]] + ['']
    return L


REGRESS = RUNS.parent / 'cache' / 'regress'


def regress():
    """在 runs/ 下全部已有种子上重跑召回，结果写到 cache/regress/<seed_id>/，返回与正式召回结果的统计差异。
    每个种子用它当初召回时的源码根（recall.json 的 input.src_root），源码根不同的种子在子进程里跑。"""
    import subprocess, sys
    rows, here = [], os.path.relpath(SRC_ROOT, RUNS.parent)
    for d in sorted(p for p in RUNS.iterdir() if (p / 'recall.json').exists()):
        old = json.loads((d / 'recall.json').read_text(encoding='utf-8'))
        inp = old.get('input') or {
            'method': (old.get('seed_field') or {}).get('name') or old['seed']['method'].split('.')[-1],
            'path': old['seed']['path'], 'family_arg': ''}
        root = inp.get('src_root') or here
        if os.path.normpath(root) == os.path.normpath(here):
            new = run(d.name, inp['method'], inp['path'], old.get('desc', ''), inp.get('family_arg', ''), out_root=REGRESS,
                      before=inp.get('before', ''), after=inp.get('after', ''))['stats']
        else:
            code = ('import json,sys;from seed_fission import recall as R;'
                    f'r=R.run({d.name!r},{inp["method"]!r},{inp["path"]!r},{old.get("desc", "")!r},{inp.get("family_arg", "")!r},'
                    f'out_root=R.REGRESS,before={inp.get("before", "")!r},after={inp.get("after", "")!r});print(json.dumps(r["stats"]))')
            out = subprocess.run([sys.executable, '-c', code], cwd=RUNS.parent, capture_output=True, text=True,
                                 env={**os.environ, 'SEED_SRC': root})
            new = json.loads(out.stdout.strip().splitlines()[-1]) if out.returncode == 0 else {'error': out.stderr[-300:]}
        keys = dict.fromkeys([*old['stats'], *new])
        rows.append({'seed_id': d.name, 'src_root': root, 'changed': {k: [old['stats'].get(k), new.get(k)] for k in keys
                                                                      if old['stats'].get(k) != new.get(k)}})
    return rows


def _log(out, received):
    """记录时间点供报告计算排查耗时：首次召回补一条收到种子的时间（默认取本次召回开始），之后每次召回追加一条。"""
    f = out / 'timeline.json'
    tl = json.loads(f.read_text(encoding='utf-8')) if f.exists() else []
    if not any(e['event'] == 'received' for e in tl):
        tl.insert(0, {'event': 'received', 'at': received})
    tl.append({'event': 'recall', 'at': time.time()})
    f.write_text(json.dumps(tl, ensure_ascii=False, indent=1), encoding='utf-8')


def _digest(r):
    """给判定步骤读的摘要：先看孪生差异和扫描命中，再看同域召回，最后看影响链。"""
    s, L = r['seed'], []
    L += [f"# 召回摘要：{r['seed_id']}", '', f"种子：{r['desc']}", f"位置：{s['repo']} {s['method']} {s['path']}:{s['lines'][0]}-{s['lines'][1]}（节点 {s['id']}）",
          f"枚举族：{r['family']}；同域引用 {len(r['domain_refs'])} 个：{'、'.join(r['domain_refs'][:12])}",
          *([f"种子字段：{r['seed_field']['name']}（{r['seed_field']['path']}:{r['seed_field']['line']}）`{r['seed_field']['decl']}`；图谱无字段节点，落到引用它的方法：{'、'.join(r['seed_field']['users'])}"] if r.get('seed_field') else []),
          f"同域编号：{'、'.join(map(str, r['domain_codes'][:30]))}", f"条款来源：{({'graph': '图谱定位边', 'text': '同域编号文本回找（种子无定位边）', 'neighbor': '兄弟 / 下游方法的定位条款 + 同文档关键词补齐（种子无定位边、无同域编号）'})[r['clause_source']]}{('；同节补齐 ' + str(len(r['section_added'])) + ' 条') if r.get('section_added') else ''}", '', '```java', *s['source'], '```', '',
          '## 统计', '', json.dumps(r['stats'], ensure_ascii=False), '',
          *_check_md(r.get('graph_check')), *_fix_md(r.get('fix_residue')),
          *(_peers_md(r['field_peers']) if r.get('field_peers') else []),
          '## 方法名与枚举常量不符', '', *([f"- {x['method']}（{x['repo']}）{x['path'].split('/')[-1]}:{x['line']}：名称点名 {'、'.join(x['named'])}，实际用 {x['used']}  `{x['text']}`" for x in r['name_const_mismatch']] or ['- 无']), '',
          '## 注释量词与代码不符', '', *([f"- {x['method']}（{x['repo']}）{x['path'].split('/')[-1]}:{x['line']}：{x['kind']}。注释「{x['doc']}」  `{x['text']}`" for x in r.get('quantifier_mismatch', [])] or ['- 无']), '', '## 孪生逐行对比（F2）', '']
    for t in r['twin_diff']:
        L.append(f"- {t['a']['method']}（{t['a']['repo']}）vs {t['b']['method']}（{t['b']['repo']}）：{len(t['diff'])} 行差异")
        L += [f'    {x[:200]}' for x in t['diff'][:30]]
    if r['accessors']:
        L += ['', '## 同族访问器对照（与种子字段同一初始化块装填的字段及其读取方法）', '']
        for x in r['accessors']:
            flags = [f for f, on in (('形态离群', x.get('shape_outlier')), ('方法名与字段不符', x['name_mismatch']), ('种子', x['seed'])) if on]
            L.append(f"- {x['method']} L{x['lines'][0]}：`{x['stmt'][:160]}`" + (f"  【{'、'.join(flags)}】" if flags else ''))
    L += ['', '## 文本补查（图谱缺 CALLS 边的调用点）', '']
    L += [f"- [{'强' if h['kind'] == 'strong' else '弱'}] {h['path'].split('/')[-1]}:{h['line']}（{h['method'] or '不在图谱方法内'}，{h['repo']}"
          f"{'，跨仓' + ('，pom 依赖已核实' if h['depends'] else '，无依赖，疑似副本') if h['cross_repo'] else ''}）`{h['text']}`" for h in r['text_callers']] or ['- 无']
    L += ['', '## 经验探针', '']
    L += [f"- [{h['pattern']}] {h['path'].split('/')[-1]}:{h['line']} `{h['text']}`" for h in r['probes']] or ['- 无命中']
    L += ['', '## 模式扫描', '']
    L += [f"- [{h['rule']}] {h['path']}:{h['line']} {h['detail']} {h.get('strength', '')}" for h in r['scan']] or ['- 无命中']
    for k in ('F1', 'F2', 'F3', 'F6', 'F4', 'F5', 'UP', 'SRC', 'FX'):
        items = r['routes'][k]
        if k in ('F4', 'F5'):
            items = sorted(items, key=lambda x: not x.get('in_domain'))
        L += ['', f"## {k} {ROUTE_DESC[k]}（{len(items)}）", '']
        for x in items:
            flag = '' if k not in ('F4', 'F5') else ('【同域】' if x['in_domain'] else '【域外】')
            where = f"L{x['line']}" if x.get('line') else f"L{x['lines'][0]}-{x['lines'][1]}"
            L.append(f"- {flag}{x['method']}（{x['repo']}，{x['path'].split('/')[-1]}，节点 {x['id'] if isinstance(x['id'], int) else '源码'}，{where}）：{x['why']}")
    L += ['', '## 关联 PRD 条款', '']
    L += [f"- {c['doc']}:{c['line']}（{c['id']}）{c['name']}" for c in r['clauses']]
    exp = r['experience']
    L += ['', '## 经验库', '']
    L += [f"- 模式「{e['name']}」：{e.get('signature', '')}；怎么找：{'；'.join(e.get('how_to_find', []))}" for e in exp['patterns']] or ['- 空']
    L += [f"- 误报「{e['name']}」：{e.get('reason', '')}" for e in exp['false_positives']]
    return '\n'.join(L) + '\n'
