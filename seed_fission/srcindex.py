"""源码索引：图谱缺失或与源码不一致时的兜底。直接解析源码根下的 Java 方法（含 Mapper 接口上的注解 SQL）
和 Mapper XML 语句，按字段 / 局部变量的声明类型解析调用，得到一张只依赖源码的调用图。"""
import collections
import os
import re
from pathlib import Path

from .config import SRC_ROOT


def walk(root):
    for d, _, files in os.walk(root, followlinks=True):
        for f in files:
            yield Path(d) / f

_SKIP = {'node_modules', 'target', '.git'}
_DECL = re.compile(r'^\s*(?:(?:public|protected|private|static|final|abstract|synchronized|default|native)\s+)*'
                   r'(?:<[^>]+>\s*)?([\w.$]+(?:<[^;{}()]*>)?(?:\[\])*)\s+(\w+)\s*\(')
_TYPE_DECL = re.compile(r'\b(class|interface|enum)\s+(\w+)([^{]*)\{')
_FIELD = re.compile(r'^\s*(?:@\w+(?:\([^)]*\))?\s*)*(?:(?:private|protected|public|static|final)\s+)+([\w.]+)(?:<[^;=]*>)?\s+(\w+)\s*(?:=|;)')
_LOCAL = re.compile(r'\b([A-Z]\w*)(?:<[^;=()]*>)?\s+(\w+)\s*=')
_PARAM = re.compile(r'([A-Z]\w*)(?:<[^,()]*>)?\s+(\w+)\s*(?:,|\))')
_CALL = re.compile(r'(?:\b(\w+)\s*\.\s*)?\b(\w+)\s*\(')
_KEYWORDS = {'if', 'for', 'while', 'switch', 'catch', 'return', 'new', 'throw', 'else', 'synchronized', 'super', 'this', 'try', 'do'}
_STMT = re.compile(r'<(select|update|delete|insert)\s+id="(\w+)"')


def read_text(path):
    b = path.read_bytes()
    for enc in ('utf-8', 'gbk'):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            pass
    return b.decode('utf-8', 'ignore')


def _code_only(line):
    """去掉字符串、字符字面量和行注释，用于数括号。"""
    line = re.sub(r'"(?:\\.|[^"\\])*"', '""', line)
    line = re.sub(r"'(?:\\.|[^'\\])'", "''", line)
    return line.split('//', 1)[0]


class SrcIndex:
    def __init__(self, root=SRC_ROOT):
        self.root = root
        self.nodes = {}                       # id -> {kind, cls, name, path, start, end, repo}
        self.by_cls = collections.defaultdict(list)
        self.by_path = collections.defaultdict(list)
        self.supers = collections.defaultdict(set)   # 类 -> 父类 / 接口
        self.subs = collections.defaultdict(set)
        self.fields = collections.defaultdict(dict)  # 文件 -> 字段名 -> 类型
        self.text = {}
        for p in walk(root):
            if _SKIP & set(p.parts):
                continue
            rel = str(p.relative_to(root))
            if p.suffix == '.java':
                self._java(rel, read_text(p))
            elif p.suffix == '.xml' and '<mapper' in (t := read_text(p)):
                self._xml(rel, t)
        for c, ss in list(self.supers.items()):
            for s in ss:
                self.subs[s].add(c)
        self.out, self.inn = collections.defaultdict(set), collections.defaultdict(set)
        for i, n in self.nodes.items():
            if n['kind'] == 'java':
                for j in self._resolve_calls(i):
                    if j != i:
                        self.out[i].add(j)
                        self.inn[j].add(i)

    # ---------- 解析 ----------
    def _add(self, kind, cls, name, path, start, end):
        i = f'src:{path}:{start}'
        self.nodes[i] = {'kind': kind, 'cls': cls, 'name': name, 'path': path, 'start': start, 'end': end,
                         'repo': path.split('/')[0]}
        self.by_cls[cls].append(i)
        self.by_path[path].append(i)
        return i

    def _java(self, rel, text):
        self.text[rel] = text
        lines = text.split('\n')
        m = _TYPE_DECL.search(text)
        if not m:
            return
        cls = m.group(2)
        for sup in re.findall(r'\b(?:extends|implements)\s+([\w\s,.<>]+)', m.group(3)):
            for s in re.split(r'[\s,]+', re.sub(r'<[^>]*>', '', sup)):
                if s and s not in ('extends', 'implements'):
                    self.supers[cls].add(s.split('.')[-1])
        depth, k, member_start = 0, 0, None
        while k < len(lines):
            code = _code_only(lines[k])
            if depth == 1:
                fm = _FIELD.match(lines[k])
                if fm and '(' not in code.split('=')[0]:
                    self.fields[rel][fm.group(2)] = fm.group(1).split('.')[-1]
                if member_start is None and code.strip().startswith('@'):
                    member_start = k
                dm = _DECL.match(code)
                if dm and dm.group(2) not in _KEYWORDS and dm.group(1) not in _KEYWORDS | {'else'}:
                    start = member_start if member_start is not None else k
                    end, d, j = None, 0, k
                    while j < len(lines):
                        c = _code_only(lines[j])
                        if d == 0 and ';' in c and '{' not in c.split(';')[0]:
                            end = j
                            break
                        d += c.count('{') - c.count('}')
                        if d <= 0 and '{' in ''.join(_code_only(x) for x in lines[k:j + 1]):
                            end = j
                            break
                        j += 1
                    end = end if end is not None else k
                    self._add('java', cls, dm.group(2), rel, start + 1, end + 1)
                    member_start = None
                    k = end + 1
                    continue
                if code.strip() and not code.strip().startswith('@') and not code.strip().startswith('*') \
                        and not code.strip().startswith('/*') and member_start is not None and not lines[member_start].strip().startswith('@'):
                    member_start = None
                if code.strip().endswith(';') or code.strip() == '}':
                    member_start = None
            depth += code.count('{') - code.count('}')
            k += 1

    def _xml(self, rel, text):
        self.text[rel] = text
        ns = re.search(r'<mapper\s+namespace="([\w.]+)"', text)
        if not ns:
            return
        cls = ns.group(1).split('.')[-1]
        lines = text.split('\n')
        for k, l in enumerate(lines):
            m = _STMT.search(l)
            if m:
                end = next((j for j in range(k, len(lines)) if f'</{m.group(1)}>' in lines[j]), k)
                self._add('xml', cls, m.group(2), rel, k + 1, end + 1)

    # ---------- 查询 ----------
    def source(self, i):
        n = self.nodes[i]
        return self.text[n['path']].split('\n')[n['start'] - 1:n['end']]

    def sql(self, i):
        """语句的 SQL 文本：XML 语句体（展开 <include>），或 Mapper 接口方法上的注解字符串。"""
        n, body = self.nodes[i], '\n'.join(self.source(i))
        if n['kind'] == 'xml':
            frags = dict(re.findall(r'<sql\s+id="(\w+)"\s*>(.*?)</sql>', self.text[n['path']], re.S))
            return re.sub(r'<include\s+refid="(\w+)"\s*/>', lambda m: frags.get(m.group(1), ''), body)
        return body if re.search(r'@(Select|Update|Delete|Insert)(Provider)?\s*\(', body) else ''

    def methods_of(self, cls, name):
        """类及其父类 / 接口 / 实现类里叫 name 的方法（含同名 XML 语句）。"""
        seen, todo, out = set(), [cls], []
        while todo:
            c = todo.pop()
            if c in seen:
                continue
            seen.add(c)
            out += [i for i in self.by_cls.get(c, []) if self.nodes[i]['name'] == name]
            todo += list(self.supers.get(c, ())) + list(self.subs.get(c, ()))
        return out

    def _resolve_calls(self, i):
        n = self.nodes[i]
        body = self.source(i)
        sig = ' '.join(body[:3])
        local = dict((v, t) for t, v in _PARAM.findall(sig.split('{')[0]))
        for l in body:
            local.update((v, t) for t, v in _LOCAL.findall(_code_only(l)))
        types = {**self.fields.get(n['path'], {}), **local}
        out = []
        for l in body[1:] if len(body) > 1 else body:
            for recv, name in _CALL.findall(_code_only(l)):
                if name in _KEYWORDS:
                    continue
                if not recv or recv == 'this':
                    out += self.methods_of(n['cls'], name)
                elif recv in types:
                    out += self.methods_of(types[recv], name)
                elif recv[:1].isupper():
                    out += self.methods_of(recv, name)
        return out

    def enclosing(self, path, line):
        inside = [i for i in self.by_path.get(path, []) if self.nodes[i]['start'] <= line <= self.nodes[i]['end']]
        return min(inside, key=lambda i: self.nodes[i]['end'] - self.nodes[i]['start']) if inside else None

    def find(self, name, path_suffix):
        for i, n in self.nodes.items():
            if n['name'] == name and n['path'].endswith(path_suffix):
                return i
        return None

    def brief(self, i):
        n = self.nodes[i]
        return {'id': i, 'repo': n['repo'], 'method': f"{n['cls']}.{n['name']}", 'path': n['path'],
                'lines': [n['start'], n['end']], 'kind': n['kind']}
