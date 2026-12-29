"""commit 形式的种子：从修复前后的代码里取出「被替换的写法」，在全部源码里反查残留。
Java 层找同一判断的弱写法；SQL 层（Mapper XML / 注解 SQL）找只挡 null 或空串的条件，
再沿调用链核对调用方有没有先按修复后的强度归一化参数。"""
import re

_IDENT = re.compile(r'\b[A-Za-z_]\w*\b')
# 判空强度：弱写法 → 修复后应有的写法。commit 把左边换成右边时，左边整族都是残留候选。
STRENGTH = {'isNotEmpty': 'isNotBlank', 'isEmpty': 'isBlank', 'isNullOrEmpty': 'isBlank', 'hasLength': 'hasText'}
_NEG = {'isNotEmpty': 'isEmpty', 'isEmpty': 'isNotEmpty', 'isNotBlank': 'isBlank', 'isBlank': 'isNotBlank'}
_IF = re.compile(r'''<if\s+test\s*=\s*(\\?["'])(.*?)\1\s*>(.*?)</if>''', re.S)
_GUARD_ATOM = re.compile(r"([\w.]+)\s*!=\s*(null|''|\\\"\\\")")
_SINK = re.compile(r'\band\w+(Like|EqualTo|In|NotEqualTo)\s*\(|\bselect\w*\(|\bcount\w*\(|\bquery\w*\(|\bsearch\w*\(')


def tokens(code):
    return set(_IDENT.findall(code))


def replaced(before, after):
    """修复前有、修复后没有的标识符中，属于已知强度族的那些，以及它们的否定形式。"""
    gone = tokens(before) - tokens(after)
    weak = {t for t in gone if t in STRENGTH}
    return weak | {_NEG[t] for t in weak if t in _NEG}


def _java_residue(ix, weak):
    pat = re.compile(r'\b(?:StringUtils|Strings|StrUtil)\.(' + '|'.join(sorted(weak)) + r')\(\s*([^()]*(?:\([^()]*\))?)\s*\)')
    hits = []
    for i, n in ix.nodes.items():
        if n['kind'] != 'java' or '/test/' in n['path']:
            continue
        body = ix.source(i)
        for k, l in enumerate(body):
            for m in pat.finditer(l):
                nxt = ' '.join(body[k:k + 4])
                arg = m.group(2).strip()
                getter = re.search(r'\.(get\w+)\(\)', arg)
                if re.search(r'set\w+\(\s*null\s*\)', nxt) and m.group(1) in ('isEmpty', 'isNullOrEmpty'):
                    role = '弱判空后置 null，再交给查询（空格仍保留）'
                elif _SINK.search(nxt) and m.group(1).startswith('isNot'):
                    role = '弱判空后直接拼查询条件'
                else:
                    continue
                hits.append({**ix.brief(i), 'line': n['start'] + k, 'text': l.strip()[:200], 'form': m.group(1),
                             'arg': arg, 'role': role})
    return hits


def _param_types(ix, stmt):
    """语句参数名 → Java 类型：取同名 Mapper 接口方法的 @Param 声明；param.x 形式再查参数类的字段。"""
    n = ix.nodes[stmt]
    iface = [j for j in ix.by_cls.get(n['cls'], []) if ix.nodes[j]['kind'] == 'java' and ix.nodes[j]['name'] == n['name']]
    types = {}
    for j in iface or ([stmt] if n['kind'] == 'java' else []):
        sig = ' '.join(ix.source(j))
        sig = sig[sig.rfind(n['name'] + '('):] if n['name'] + '(' in sig else sig
        for name, t in re.findall(r'@Param\(\s*"(\w+)"\s*\)\s*([\w.]+)', sig):
            types[name] = t.split('.')[-1]
        single = re.findall(r'\(\s*([A-Z]\w*)\s+\w+\s*\)', sig)
        if not types and single:
            types['_single'] = single[0]
    return types


def _field_type(ix, cls, field):
    for path, fs in ix.fields.items():
        if path.endswith('/' + cls + '.java') and field in fs:
            return fs[field]
    return None


def _sql_residue(ix, after_forms):
    """SQL 条件只挡 null / 空串的字符串参数；调用链 2 跳内没有按修复后写法（或 trim）处理该字段的，记残留。"""
    hits = []
    for i, n in ix.nodes.items():
        if '/test/' in n['path']:
            continue
        sql = ix.sql(i)
        head_line = ix.source(i)[0] if n['kind'] == 'xml' else sql
        if not sql or not re.search(r'<select\b|@Select(Provider)?\s*\(', head_line):
            continue
        types = _param_types(ix, i)
        used = set()
        for m in _IF.finditer(sql):
            test, inner = m.group(2), m.group(3)
            atoms = _GUARD_ATOM.findall(test)
            if not atoms or re.search(r'\.(size|trim|length)\(|==|isNotBlank|hasText', test):
                continue
            var = atoms[0][0]
            if not all(a == var for a, _ in atoms) or not re.search(r'#\{\s*' + re.escape(var) + r'\b', inner) \
                    or not re.match(r'''\s*(?:["'+\s]*)(and|or)\b''', inner, re.I):
                continue
            head, _, leaf = var.rpartition('.')
            t = types.get(var) or (head and _field_type(ix, types.get(head) or types.get('_single') or '', leaf)) \
                or (not head and types.get('_single') and _field_type(ix, types['_single'], var))
            if t != 'String':
                continue
            getter = 'get' + leaf[:1].upper() + leaf[1:]
            chain, frontier = set(), set(ix.inn.get(i, ()))
            for _ in range(3):
                chain |= frontier
                frontier = {c for f in frontier for c in ix.inn.get(f, ())} - chain
            norm = re.compile(r'\b(?:' + '|'.join(after_forms | {'isBlank', 'isNotBlank', 'trimToNull', 'trimToEmpty'}) + r')\(\s*[^)]*\b(?:' + getter + r'|' + leaf + r')\b|\b(?:' + getter + r'\(\)|' + leaf + r')\.trim\(\)')
            callers = [c for c in chain if ix.nodes[c]['kind'] == 'java' and ix.nodes[c]['cls'] != n['cls']]
            normalized = [c for c in callers if norm.search('\n'.join(ix.source(c)))]
            if callers and not normalized:
                line = _file_line(ix, i, m.group(0), used)
                hits.append({**ix.brief(i), 'line': line, 'text': re.sub(r'\s+', ' ', m.group(0))[:200], 'param': var,
                             'guard': test.strip(), 'callers': sorted(ix.brief(c)['method'] for c in callers)[:6],
                             'role': 'SQL 只挡 null / 空串，调用链未按空白归一化'})
    return hits


def _file_line(ix, i, frag, used):
    """条件在原文件里的行号：先在语句范围内按顺序找，找不到（来自 <include> 片段）再全文件找。"""
    n, key = ix.nodes[i], re.sub(r'\s+', ' ', frag.split('>')[0])
    lines = ix.text[n['path']].split('\n')
    rng = list(range(n['start'] - 1, n['end'])) + list(range(len(lines)))
    for k in rng:
        if k not in used and key in re.sub(r'\s+', ' ', lines[k]):
            used.add(k)
            return k + 1
    return n['start']


def residue(ix, before, after):
    weak = replaced(before, after)
    if not weak:
        return {'weak_forms': [], 'java': [], 'sql': []}
    after_forms = {STRENGTH[w] for w in weak if w in STRENGTH} | {_NEG.get(STRENGTH[w], '') for w in weak if w in STRENGTH} - {''}
    return {'weak_forms': sorted(weak), 'strong_forms': sorted(after_forms),
            'java': _java_residue(ix, weak), 'sql': _sql_residue(ix, after_forms)}
