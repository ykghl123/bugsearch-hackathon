"""融合图谱：流式读取 merged_graph.json、压缩成缓存、提供召回用的查询。"""
import collections
import json
import pickle
import re

from .config import CACHE, GRAPH_JSON, SRC_ROOT

CODE_LABELS = {'Method', 'Function', 'Class', 'Interface', 'Enum', 'UnverifiedSymbol', 'Type'}
CODE_EDGES = {'CALLS', 'OVERRIDES', 'IMPLEMENTS', 'INHERITS', 'DEFINES_METHOD', 'REFERENCES', 'DEFINES'}
_IMPLEMENTS = re.compile(r'\bclass\s+\w+[^{]*?\bimplements\s+([\w\s,<>.]+?)\s*\{')
MIN_TWIN_NODES = 30  # 指纹节点太少的方法（如单行 return）结构碰撞很常见，不同名时不算孪生
LOCATE_EDGES = {'IMPLEMENTED_BY', 'EXERCISES'}
PRD_EDGES = {'HAS_CHILD', 'HAS_BEHAVIOR', 'APPLIES_TO', 'DEPENDS_ON', 'AFFECTS', 'SAME_CONCEPT', 'USES_FIELD'}

_CHUNK = 1 << 20
_decoder = json.JSONDecoder()


def iter_array(path, key):
    """逐个产出顶层数组 key 的元素，不把整个文件读进内存。"""
    marker = f'"{key}"'
    with open(path, encoding='utf-8') as f:
        buf = ''
        while True:
            idx = buf.find(marker)
            if idx >= 0:
                buf = buf[idx + len(marker):]
                break
            chunk = f.read(_CHUNK)
            if not chunk:
                return
            buf = buf[-len(marker):] + chunk
        while '[' not in buf:
            buf += f.read(_CHUNK)
        buf = buf[buf.index('[') + 1:]
        eof = False
        while True:
            buf = buf.lstrip(' \n\r\t,')
            if not buf:
                if eof:
                    return
                chunk = f.read(_CHUNK)
                eof = not chunk
                buf += chunk
                continue
            if buf[0] == ']':
                return
            try:
                obj, end = _decoder.raw_decode(buf)
            except json.JSONDecodeError:
                chunk = f.read(_CHUNK)
                if not chunk:
                    raise
                buf += chunk
                continue
            yield obj
            buf = buf[end:]


def read_metadata(path):
    with open(path, 'rb') as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 200000))
        tail = f.read().decode('utf-8', errors='ignore')
    idx = tail.rfind('"metadata"')
    if idx < 0:
        return None
    return _decoder.raw_decode(tail[idx + len('"metadata"'):].lstrip(' :\n'))[0]


def build_cache(src=GRAPH_JSON, dst=CACHE):
    meta = read_metadata(src)
    prd_ids = set(meta['document_node_ids'])
    code, prd = {}, {}
    for n in iter_array(src, 'nodes'):
        nid, labels, p = n['node_id'], n['labels'], n.get('properties', {})
        if nid in prd_ids:
            prd[nid] = {'label': labels[0], 'name': p.get('name', ''), 'doc': p.get('path', ''),
                        'text': p.get('source_text', ''), 'line': p.get('start_line'),
                        'applies_to': p.get('applies_to', '')}
        elif labels[0] in CODE_LABELS and p.get('path'):
            code[nid] = {'label': labels[0], 'name': p.get('name'), 'qn': p.get('qualified_name'),
                         'path': p['path'], 'repo': p.get('source_project') or p['path'].split('/')[0],
                         'start': p.get('start_line'), 'end': p.get('end_line'),
                         'fp': p.get('ast_fingerprint'), 'fp_nodes': p.get('ast_fingerprint_nodes'),
                         'branch_fp': tuple(p.get('ast_branch_fingerprints') or ()),
                         'doc': (p.get('docstring') or '')[:200]}
    out, inn = collections.defaultdict(list), collections.defaultdict(list)
    locate, prd_edges = [], []
    for r in iter_array(src, 'relationships'):
        t, a, b, p = r['type'], r['from_id'], r['to_id'], r.get('properties', {})
        if t in CODE_EDGES and a in code and b in code:
            out[a].append((t, b))
            inn[b].append((t, a))
        elif t in LOCATE_EDGES:
            ev = p.get('evidence') or {}
            locate.append({'type': t, 'prd': a, 'code': b, 'conf': p.get('confidence'),
                           'strategy': p.get('match_strategy'), 'role': p.get('role'),
                           'reason': ev.get('reason'), 'line': ev.get('line')})
        elif t in PRD_EDGES:
            prd_edges.append((t, a, b))
    g = {'code': code, 'prd': prd, 'out': dict(out), 'in': dict(inn), 'locate': locate,
         'prd_edges': prd_edges, 'unmatched': list(meta.get('unmatched', []))}
    dst.parent.mkdir(parents=True, exist_ok=True)
    pickle.dump(g, open(dst, 'wb'))
    return {'code': len(code), 'prd': len(prd), 'code_edges': sum(map(len, out.values())),
            'locate': len(locate), 'prd_edges': len(prd_edges)}


def read_lines(path):
    try:
        return (SRC_ROOT / path).read_text(encoding='utf-8', errors='ignore').split('\n')
    except OSError:
        return []


class Graph:
    def __init__(self, cache=CACHE):
        g = pickle.load(open(cache, 'rb'))
        self.code, self.prd, self.out, self.inn = g['code'], g['prd'], g['out'], g['in']
        self.locate, self.prd_edges = g['locate'], g['prd_edges']
        self.loc_by_code = collections.defaultdict(list)
        self.loc_by_prd = collections.defaultdict(list)
        for l in self.locate:
            self.loc_by_code[l['code']].append(l)
            self.loc_by_prd[l['prd']].append(l)
        self.prd_nb = collections.defaultdict(set)
        self.prd_children = collections.defaultdict(set)
        self.prd_parent = collections.defaultdict(set)
        for t, a, b in self.prd_edges:
            self.prd_nb[a].add((t, b))
            self.prd_nb[b].add((t, a))
            if t in ('HAS_CHILD', 'HAS_BEHAVIOR'):
                self.prd_children[a].add(b)
                self.prd_parent[b].add(a)
        self.by_fp = collections.defaultdict(list)
        self.by_name = collections.defaultdict(list)
        self.by_path = collections.defaultdict(list)
        for i, n in self.code.items():
            if n['label'] == 'Method':
                self.by_path[n['path']].append(i)
                if n['fp']:
                    self.by_fp[n['fp']].append(i)
                self.by_name[n['name']].append(i)

    def enclosing(self, path, line):
        """文件第 line 行所在的最内层方法节点；文件不在图谱里或不在任何方法内返回 None。"""
        inside = [i for i in self.by_path.get(path, []) if self.code[i]['start'] and self.code[i]['start'] <= line <= self.code[i]['end']]
        return min(inside, key=lambda i: self.code[i]['end'] - self.code[i]['start']) if inside else None

    def find_method(self, name, path_suffix):
        for i in self.by_name.get(name, []):
            if self.code[i]['path'].endswith(path_suffix):
                return i
        raise KeyError(f'图谱里找不到 {name} @ {path_suffix}')

    def calls_out(self, i):
        return [x for t, x in self.out.get(i, []) if t == 'CALLS' and x in self.code]

    def impls(self, i):
        """接口方法的实现方法。优先用图谱 OVERRIDES / IMPLEMENTS 边；图谱缺边时按源码 `class X implements I` 解析。"""
        found = [x for t, x in self.inn.get(i, []) if t in ('OVERRIDES', 'IMPLEMENTS') and x in self.code]
        if found:
            return found
        n = self.code[i]
        iface = n['path'].rsplit('/', 1)[-1][:-5] if n['path'].endswith('.java') else None
        if not iface:
            return []
        if not hasattr(self, '_impl_paths'):
            self._impl_paths = collections.defaultdict(list)
            for p in self.by_path:
                if p.endswith('.java'):
                    m = _IMPLEMENTS.search('\n'.join(read_lines(p)))
                    for name in (m.group(1).split(',') if m else []):
                        self._impl_paths[name.strip().split('<')[0]].append(p)
        return [j for p in self._impl_paths.get(iface, []) for j in self.by_path[p] if self.code[j]['name'] == n['name']]

    def calls_out_resolved(self, i):
        """被调方，接口方法同时落到实现方法。"""
        out = self.calls_out(i)
        return list(dict.fromkeys(out + [j for x in out for j in self.impls(x)]))

    def calls_in(self, i):
        return [x for t, x in self.inn.get(i, []) if t == 'CALLS' and x in self.code]

    def twins(self, i):
        """同 AST 指纹或同名异文件的方法，视为同一契约的平行实现候选。"""
        n = self.code[i]
        same_fp = self.by_fp.get(n['fp'], []) if n['fp'] else []
        same_fp = [j for j in same_fp if (n['fp_nodes'] or 0) >= MIN_TWIN_NODES or self.code[j]['name'] == n['name']]
        same_name = [j for j in self.by_name.get(n['name'], []) if self.code[j]['path'] != n['path']]
        return [j for j in dict.fromkeys(same_fp + same_name) if j != i]

    def source(self, i):
        n = self.code[i]
        return read_lines(n['path'])[n['start'] - 1:n['end']]

    def brief(self, i):
        n = self.code[i]
        qn = n['qn'].split('.', 1)[-1]
        cls_method = '.'.join(re.sub(r'\(.*\)$', '', qn).split('.')[-2:])
        return {'id': i, 'repo': n['repo'], 'method': cls_method, 'path': n['path'], 'lines': [n['start'], n['end']]}
