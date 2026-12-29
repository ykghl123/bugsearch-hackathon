"""把判定结果 findings.json 渲染成对外报告：report.html（单文件）和 report.md。"""
import html
import datetime
import json

from . import experience
from .config import RUNS
from .graph import read_lines

REL = {'F1': '同入口调用', 'F2': '平行实现', 'F3': '下游函数', 'F4': '同条款实现', 'F5': '关联条款', 'F6': '验收场景', 'F7': '跨仓属性', 'F8': '同族访问器', 'SRC': '源码兜底', 'FX': '修复前写法残留'}
PRI_COLOR = {'P0': '#cf222e', 'P1': '#bc4c00', 'P2': '#9a6700', 'P3': '#6e7781'}
CSS = """
:root{color-scheme:light}
body{font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;margin:0;padding:32px;background:#f6f8fa;color:#1f2328;line-height:1.6}
.wrap{max-width:1080px;margin:0 auto}
h1{font-size:26px;margin:0 0 6px}
.sub{color:#59636e;margin:0 0 24px}
.panel{background:#fff;border:1px solid #d1d9e0;border-radius:10px;padding:20px;margin-bottom:20px}
h2{font-size:17px;margin:0 0 14px;padding-bottom:8px;border-bottom:1px solid #d1d9e0}
.metrics{display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin-bottom:20px}
.metric{background:#fff;border:1px solid #d1d9e0;border-radius:10px;padding:14px}
.metric-value{font-size:22px;font-weight:600}
.metric-label{font-size:13px;color:#59636e}
.metric-note{font-size:12px;color:#8b949e;margin-top:4px}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{border-bottom:1px solid #eaeef2;padding:8px 10px;text-align:left;vertical-align:top}
th{color:#59636e;font-weight:600;background:#f6f8fa}
.headline{font-size:16px;font-weight:600;margin:0 0 10px}
.points{margin:0;padding-left:20px}
.points li{margin:6px 0}
.points b{color:#1f2328}
.cand{border:1px solid #d1d9e0;border-radius:10px;padding:14px;margin-bottom:14px}
.cand-head{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.tag{color:#fff;border-radius:6px;padding:1px 8px;font-size:12px}
.rel-tag{display:inline-block;background:#ddf4ff;color:#0969da;border-radius:4px;padding:0 6px;font-size:12px}
.dagger{display:inline-block;background:#fff8c5;color:#9a6700;border-radius:4px;padding:0 6px;font-size:12px}
.where{margin-left:auto;color:#59636e;font-size:12px;font-family:ui-monospace,monospace}
.kv{display:grid;grid-template-columns:72px 1fr;gap:4px 10px;margin:10px 0;font-size:14px}
.kv b{color:#59636e;font-weight:600}
.evidence{margin:6px 0;padding-left:20px;color:#3d444d;font-size:13px}
.code{background:#0d1117;color:#e6edf3;padding:12px;border-radius:8px;overflow-x:auto;font-size:12px;line-height:1.5;font-family:ui-monospace,SFMono-Regular,monospace;white-space:pre}
.code .hl{background:#5a1e02;display:inline-block;width:100%}
.impact{border-left:3px solid #d1d9e0;padding:6px 0 6px 14px;margin-bottom:16px}
.impact-head{display:flex;gap:8px;align-items:center}
.chain{margin:6px 0;font-size:13px}
.chain span.node{display:inline-block;background:#eef2f6;border-radius:6px;padding:1px 8px;margin:2px 0;font-family:ui-monospace,monospace;font-size:12px}
.chain span.rel{color:#59636e;font-size:12px;margin-right:4px}
.ok{color:#1a7f37;font-weight:600}.bad{color:#cf222e;font-weight:600}
.note{color:#59636e;font-size:13px}
.stage{display:inline-block;background:#eef2f6;border-radius:6px;padding:2px 8px;margin:2px 6px 2px 0;font-size:12px;color:#59636e}
ul{margin:6px 0;padding-left:20px}
"""


def _e(s):
    return html.escape(str(s))


def _snippet(code):
    lines = read_lines(code['path'])
    mark = set(code.get('mark', []))
    rows = []
    for no in range(code['from'], min(code['to'], len(lines)) + 1):
        text = f'{no:>5}| {lines[no - 1]}'
        rows.append(f"<span class='hl'>{_e(text)}</span>" if no in mark else _e(text))
    return "<div class='code'>" + '\n'.join(rows) + '</div>'


def _snippet_md(code):
    lines = read_lines(code['path'])
    mark = set(code.get('mark', []))
    body = [f"{'>' if no in mark else ' '}{no:>5}| {lines[no - 1]}" for no in range(code['from'], min(code['to'], len(lines)) + 1)]
    return ['```java', *body, '```']


def _where(d):
    line = (d.get('code') or {}).get('mark') or d['lines']
    return f"{d['repo']} · {d['path'].split('/')[-1]}:{line[0]}"


def _rels(d):
    return ''.join(f"<span class='rel-tag'>{_e(r['type'])} {_e(REL.get(r['type'], ''))}</span> " for r in d.get('relation', []))


def _card(d, seed=False):
    pri = d.get('priority', 'P1')
    head = (f"<div class='cand-head'><span class='tag' style='background:{PRI_COLOR.get(pri, '#6e7781')}'>{_e(pri)}</span>"
            f"<b>{_e(d.get('id', '种子'))}</b> {_rels(d)}{'<span class=dagger>† 待确认</span>' if d.get('dagger') else ''}"
            f"<span class='where'>{_e(_where(d))}</span></div>")
    kv = [('方法', f"<code>{_e(d['method'])}</code>"), ('问题', _e(d['defect'])),
          ('断言', _e(d['assertion'])), ('对照', _e(d['control']))]
    if d.get('relation'):
        kv.append(('关系', '；'.join(f"{_e(r['type'])}：{_e(r['detail'])}" for r in d['relation'])))
    if d.get('verify'):
        kv.append(('验证', _e(d['verify'])))
    body = "<div class='kv'>" + ''.join(f'<b>{k}</b><div>{v}</div>' for k, v in kv) + '</div>'
    ev = ''.join(f'<li>{_e(x)}</li>' for x in d.get('evidence', []) + [f'需求：{p}' for p in d.get('prd', [])])
    return (f"<div class='cand'>{head}<div style='margin:6px 0;font-weight:600'>{_e(d['title'])}</div>{body}"
            f"<ul class='evidence'>{ev}</ul>{_snippet(d['code']) if d.get('code') else ''}</div>")


def _impact(i):
    chain = ' → '.join(f"<span class='rel'>{_e(n['rel'])}</span><span class='node'>{_e(n['method'])}</span>" for n in i['chain'])
    reg = ''.join(f'<li>{_e(x)}</li>' for x in i.get('regression', []))
    return (f"<div class='impact'><div class='impact-head'><span class='tag' style='background:{PRI_COLOR.get(i['level'], '#6e7781')}'>{_e(i['level'])}</span>"
            f"<b>{_e(i['title'])}</b></div><div class='note'>{_e(i['effect'])}</div><div class='chain'>{chain}</div>"
            f"<div class='note'>建议回归：</div><ul class='evidence'>{reg}</ul></div>")


def _metrics(f, change):
    v = f.get('verification', {})
    rows = v.get('rows', [])
    reproduced = sum(1 for r in rows if r.get('reproduced'))
    reg = sum(len(i.get('regression', [])) for i in f['impact'])
    return [(str(len(f['defects'])), '同类缺陷', f"另有附带发现 {len(f.get('incidental', []))} 个"),
            (str(len(f['impact'])), '影响链', f'回归点 {reg} 个'),
            (f'{reproduced}/{len(rows)}', '断言复现', v.get('method_short', '')),
            (str(len(f.get('excluded', []))), '已排除', '查过且判定不是缺陷'),
            (str(len(change['new']) + len(change['reused'])), '经验条目', f"新增 {len(change['new'])}、复用 {len(change['reused'])}")]


def _summary(f):
    """summary 可以是一段文字，也可以是 {headline, points: [{label, text}]}。"""
    sm = f['summary']
    return (sm, []) if isinstance(sm, str) else (sm['headline'], [(p['label'], p['text']) for p in sm.get('points', [])])


def _minutes(date, a, b):
    fmt = '%Y-%m-%d %H:%M'
    return round((datetime.datetime.strptime(f'{date} {b}', fmt) - datetime.datetime.strptime(f'{date} {a}', fmt)).total_seconds() / 60)


def _hm(ts):
    return datetime.datetime.fromtimestamp(ts).strftime('%H:%M')


def _auto_timing(out, f):
    """由 timeline.json（recall / report 自动记录）和 verify、findings 的文件时间推出各阶段耗时。"""
    tl_file = out / 'timeline.json'
    if not tl_file.exists():
        return None
    ev = json.loads(tl_file.read_text(encoding='utf-8'))
    recalls = [e['at'] for e in ev if e['event'] == 'recall']
    received = next((e['at'] for e in ev if e['event'] == 'received'), recalls[0] if recalls else None)
    if not received or not recalls:
        return None
    verify = [p.stat().st_mtime for p in (out / 'verify').glob('*')] if (out / 'verify').exists() else []
    findings = out / 'findings.json'
    report_at = next((e['at'] for e in ev if e['event'] == 'report'), datetime.datetime.now().timestamp())
    marks = [('召回', received, recalls[0])]
    if recalls[-1] - recalls[0] >= 60:
        marks.append(('研判与召回重跑', recalls[0], recalls[-1]))
    judged = max(verify) if verify else getattr(findings.stat(), 'st_birthtime', findings.stat().st_mtime)
    marks.append(('研判、补查与离线验证', recalls[-1], judged))
    marks.append(('结论与报告', judged, report_at))
    date = datetime.datetime.fromtimestamp(received).strftime('%Y-%m-%d')
    return {'date': date, 'stages': [{'step': n, 'from': _hm(a), 'to': _hm(b), 'note': ''} for n, a, b in marks],
            'note': '由运行时自动记录的时间点推算，精确到分钟。'}


def _timing(out, f):
    t = f.get('timing') or _auto_timing(out, f)
    if not t:
        return None
    for st in t['stages']:
        st['minutes'] = max(_minutes(t['date'], st['from'], st['to']), 0)
    t['total'] = _minutes(t['date'], t['stages'][0]['from'], t['stages'][-1]['to'])
    return t


GUIDE = """<div class="panel"><h2>怎么读这份报告</h2>
<table><thead><tr><th>板块</th><th>回答的问题</th><th>方向</th><th>你拿它做什么</th></tr></thead><tbody>
<tr><td><b>同类缺陷</b></td><td>同样的错，别处还有没有？</td><td>横向：从种子扩散到全库</td><td>逐条建 Bug 卡，按断言修</td></tr>
<tr><td><b>影响面</b></td><td>种子和同类缺陷会让哪些功能表现不对，修完要测什么？</td><td>纵向：沿调用链和数据链往上、往下走</td><td>组回归清单</td></tr>
</tbody></table>
<p class="note">每条缺陷都写成「断言 + 对照」：断言是修好之后应当成立的事实，对照是同一处不受影响的取值，用来排除"整段都坏了"的情况。
关系标签说明它和种子怎么连上的：F1 同一被调方法的其他调用入口；F2 同一契约的平行实现；F3 种子的下游函数；F4 同一需求条款的其他实现；F5 关联条款；F6 验收场景；F7 跨仓属性；F8 与种子字段同一初始化块装填的兄弟访问器。
F1–F3 的调用方向都在图谱上核实过；<span class="dagger">† 待确认</span> 表示工程推论或版本相关，需要额外确认。</p></div>"""


def render(seed_id, refresh_experience=False):
    out = RUNS / seed_id
    f = json.loads((out / 'findings.json').read_text(encoding='utf-8'))
    tl_file = out / 'timeline.json'
    tl = json.loads(tl_file.read_text(encoding='utf-8')) if tl_file.exists() else []
    if not any(e['event'] == 'report' for e in tl):
        tl.append({'event': 'report', 'at': datetime.datetime.now().timestamp()})
        tl_file.write_text(json.dumps(tl, ensure_ascii=False, indent=1), encoding='utf-8')
    f['_timing'] = _timing(out, f)
    change_file = out / 'experience-change.json'
    if refresh_experience or not change_file.exists():
        change = experience.update(seed_id, f.get('experience', {}))
        change_file.write_text(json.dumps(change, ensure_ascii=False, indent=1), encoding='utf-8')
    else:
        change = json.loads(change_file.read_text(encoding='utf-8'))
    (out / 'report.html').write_text(_html(f, change), encoding='utf-8')
    (out / 'report.md').write_text(_md(f, change), encoding='utf-8')
    return out / 'report.html'


def _html(f, change):
    s, run, v = f['seed'], f['run'], f.get('verification', {})
    P = [f"<!doctype html><html lang='zh'><head><meta charset='utf-8'><title>{_e(f['title'])} · 缺陷种子裂变报告</title><style>{CSS}</style></head>",
         "<body><div class='wrap'>", f"<h1>{_e(f['title'])} · 缺陷种子裂变报告</h1>",
         f"<p class='sub'>种子：{_e(f['input']['desc'])}｜位置：{_e(f['input']['location'])}｜{_e(run['date'])}</p>",
         "<div class='metrics'>" + ''.join(f"<div class='metric'><div class='metric-value'>{_e(a)}</div><div class='metric-label'>{_e(b)}</div><div class='metric-note'>{_e(c)}</div></div>" for a, b, c in _metrics(f, change)) + '</div>',
         _summary_html(f),
         GUIDE,
         f"<div class='panel'><h2>种子</h2>{_card({**s, 'id': '种子', 'title': f['title']}, seed=True)}</div>",
         f"<div class='panel'><h2>同类缺陷（{len(f['defects'])}）</h2>" + ''.join(_card(d) for d in f['defects']) + '</div>']
    if f.get('incidental'):
        P.append(f"<div class='panel'><h2>附带发现（{len(f['incidental'])}）</h2><p class='note'>和种子不是同一类，但扫描时顺带发现的可疑写法。</p>" + ''.join(_card(d) for d in f['incidental']) + '</div>')
    P.append(f"<div class='panel'><h2>影响面（{len(f['impact'])} 条链）</h2>" + ''.join(_impact(i) for i in f['impact']) + '</div>')
    if v:
        rows = ''.join(f"<tr><td>{_e(r['target'])}</td><td>{_e(r['assertion'])}</td><td class='{'bad' if r.get('reproduced') else 'ok'}'>{_e(r['buggy'])}</td><td class='ok'>{_e(r['reference'])}</td></tr>" for r in v['rows'])
        P.append(f"<div class='panel'><h2>验证结果</h2><p class='note'>{_e(v['method'])}</p><table><thead><tr><th>对象</th><th>断言</th><th>缺陷代码</th><th>参照实现</th></tr></thead><tbody>{rows}</tbody></table>"
                 f"<p class='note'>脚本：{_e(v.get('script', ''))}。{_e(v.get('note', ''))}</p></div>")
    if f.get('excluded'):
        rows = ''.join(f"<tr><td>{_e(x['target'])}</td><td>{_e(x['reason'])}</td></tr>" for x in f['excluded'])
        P.append(f"<div class='panel'><h2>查过、已排除（{len(f['excluded'])}）</h2><table><thead><tr><th>对象</th><th>排除原因</th></tr></thead><tbody>{rows}</tbody></table></div>")
    P.append("<div class='panel'><h2>运行过程</h2>" + ''.join(f"<div class='stage'>{_e(p['step'])}</div> <span class='note'>{_e(p['result'])}</span><br>" for p in f['pipeline'])
             + f"<p class='note'>图谱：{_e(run['graph'])}｜源码：{_e(run['source'])}｜需求：{_e('、'.join(run['prd']))}｜判定模型：{_e(run['llm'])}</p></div>")
    exp_rows = ''.join(f"<li>{'新增' if c in change['new'] else '复用'} · {_e(c['name'])}（{_e(c['key'])}）</li>" for c in change['new'] + change['reused'])
    P.append(f"<div class='panel'><h2>经验变更</h2><ul>{exp_rows or '<li>无</li>'}</ul><p class='note'>经验库视图：experience/view.md</p></div>")
    P.append(_timing_html(f.get('_timing')))
    P.append("<div class='panel'><h2>口径与限制</h2><ul>" + ''.join(f'<li>{_e(x)}</li>' for x in f.get('limits', [])) + '</ul></div>')
    P.append('</div></body></html>')
    return '\n'.join(P)


def _summary_html(f):
    head, points = _summary(f)
    li = ''.join(f"<li><b>{_e(a)}</b>：{_e(b)}</li>" for a, b in points)
    return f"<div class='panel'><h2>结论</h2><p class='headline'>{_e(head)}</p>" + (f"<ul class='points'>{li}</ul>" if li else '') + '</div>'


def _timing_html(t):
    if not t:
        return ''
    rows = ''.join(f"<tr><td>{_e(st['step'])}</td><td>{st['from']}–{st['to']}</td><td>{st['minutes']} 分钟</td><td>{_e(st.get('note', ''))}</td></tr>" for st in t['stages'])
    return (f"<div class='panel'><h2>排查耗时（参考）：{t['total']} 分钟</h2><table><thead><tr><th>阶段</th><th>时间</th><th>耗时</th><th>说明</th></tr></thead>"
            f"<tbody>{rows}</tbody></table><p class='note'>{_e(t['date'])}，北京时间。{_e(t.get('note', ''))}</p></div>")


def _timing_md(t):
    if not t:
        return []
    L = [f"## 排查耗时（参考）：{t['total']} 分钟", '', '| 阶段 | 时间 | 耗时 | 说明 |', '|---|---|---|---|']
    L += [f"| {st['step']} | {st['from']}–{st['to']} | {st['minutes']} 分钟 | {st.get('note', '')} |" for st in t['stages']]
    return L + ['', f"{t['date']}，北京时间。{t.get('note', '')}", '']


def _md_item(d, head):
    L = [f"### {head}", '', f"- 位置：{_where(d)}（{d['method']}，图谱节点 {d.get('node', '-')}）",
         f"- 问题：{d['defect']}", f"- 断言：{d['assertion']}", f"- 对照：{d['control']}"]
    if d.get('relation'):
        L.append('- 关系：' + '；'.join(f"{r['type']} {REL.get(r['type'], '')}：{r['detail']}" for r in d['relation']))
    if d.get('verify'):
        L.append(f"- 验证：{d['verify']}")
    L += [f'- 证据：{x}' for x in d.get('evidence', [])] + [f'- 需求：{p}' for p in d.get('prd', [])]
    if d.get('code'):
        L += [''] + _snippet_md(d['code'])
    return L + ['']


def _md(f, change):
    s, v = f['seed'], f.get('verification', {})
    L = [f"# {f['title']} · 缺陷种子裂变报告", '', f"种子：{f['input']['desc']}｜位置：{f['input']['location']}｜{f['run']['date']}", '',
         '| ' + ' | '.join(b for _, b, _ in _metrics(f, change)) + ' |', '|' + '---|' * len(_metrics(f, change)),
         '| ' + ' | '.join(a for a, _, _ in _metrics(f, change)) + ' |', '']
    head, points = _summary(f)
    L += ['## 结论', '', f'**{head}**', ''] + [f'- **{a}**：{b}' for a, b in points] + ['']
    L += ['## 种子', '']
    L += _md_item({**s}, f"种子 · {f['title']}")
    L += [f"## 同类缺陷（{len(f['defects'])}）", '']
    for d in f['defects']:
        L += _md_item(d, f"{d['id']} [{d.get('priority', '')}] {d['title']}{' †' if d.get('dagger') else ''}")
    if f.get('incidental'):
        L += [f"## 附带发现（{len(f['incidental'])}）", '']
        for d in f['incidental']:
            L += _md_item(d, f"{d['id']} {d['title']}")
    L += [f"## 影响面（{len(f['impact'])} 条链）", '']
    for i in f['impact']:
        L += [f"### [{i['level']}] {i['title']}", '', i['effect'], '', '链路：' + ' → '.join(f"{n['rel']} {n['method']}" for n in i['chain']), '', '建议回归：']
        L += [f'- {x}' for x in i.get('regression', [])] + ['']
    if v:
        L += ['## 验证结果', '', v['method'], '', '| 对象 | 断言 | 缺陷代码 | 参照实现 |', '|---|---|---|---|']
        L += [f"| {r['target']} | {r['assertion']} | {r['buggy']} | {r['reference']} |" for r in v['rows']]
        L += ['', f"脚本：{v.get('script', '')}。{v.get('note', '')}", '']
    if f.get('excluded'):
        L += [f"## 查过、已排除（{len(f['excluded'])}）", '', '| 对象 | 排除原因 |', '|---|---|']
        L += [f"| {x['target']} | {x['reason']} |" for x in f['excluded']] + ['']
    L += ['## 运行过程', ''] + [f"{n}. {p['step']}：{p['result']}" for n, p in enumerate(f['pipeline'], 1)]
    r = f['run']
    L += ['', f"图谱：{r['graph']}｜源码：{r['source']}｜需求：{'、'.join(r['prd'])}｜判定模型：{r['llm']}", '', '## 经验变更', '']
    L += [f"- {'新增' if c in change['new'] else '复用'}：{c['name']}（{c['key']}）" for c in change['new'] + change['reused']] or ['- 无']
    L += [''] + _timing_md(f.get('_timing')) + ['## 口径与限制', ''] + [f'- {x}' for x in f.get('limits', [])]
    return '\n'.join(L) + '\n'
