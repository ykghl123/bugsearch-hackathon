---
name: seed-fission
description: 给定一个缺陷种子（现象 + 方法位置），在代码与需求融合图谱上按关系类型召回同类候选和影响面，由 Agent 研判、离线验证并输出报告，同时沉淀经验。用户提到缺陷种子裂变、修一个清一类、同类缺陷排查、影响面分析时使用。
---

# Seed Fission Agent

## 适用场景

用户给出一个已知缺陷的现象和方法位置（类名.方法名 + 文件路径后缀），希望：

1. 找出仓库中同一类错误的其他位置；
2. 判断这个缺陷会影响哪些入口，给出回归范围；
3. 输出有证据、有断言、可复现的排查报告；
4. 把缺陷模式和误报类型沉淀到经验库。

## 输入

- `seed_id`：本次运行的短标识（英文/数字/连字符，用于输出目录）
- `method`：方法名；若种子是字段/常量，则传字段/常量名
- `path_suffix`：源码路径后缀，用于在图谱中唯一定位
- `--desc`：现象描述（尽量写清错误表现）
- 可选：`--family`（枚举族前缀）、`--before` / `--after`（commit 型种子的修复前后代码或 `@文件` 路径）

## 数据配置

默认读取仓库内 `examples/mini_audit/` 的合成示例，无需任何配置。接入真实项目时设置：

```bash
export SEED_GRAPH=/path/to/merged_graph.json
export SEED_SRC=/path/to/source
export SEED_PRD=/path/to/prd
# 可选：
export SEED_CACHE=/path/to/cache/graph.pkl
export SEED_RUNS=/path/to/runs
export SEED_EXPERIENCE=/path/to/experience
export SEED_ENUM_DIR=/path/to/enums
```

## 标准步骤

在仓库根目录执行：

```bash
# 0. 图谱更新或首次运行：构建缓存
python3 -m seed_fission cache

# 1. 召回：产出 runs/<seed_id>/recall.md 与 recall.json
python3 -m seed_fission recall <seed_id> <method> <path_suffix> \
  --desc "现象描述" [--family 枚举族] [--received HH:MM]

# 2. Agent 研判：阅读 recall.md、候选源码、PRD，写 Findings
#    输出 runs/<seed_id>/findings.json
#    输出 runs/<seed_id>/verify/*.py（离线验证脚本）

# 3. 运行离线验证脚本，确认断言在缺陷代码上失败、参考写法上成立

# 4. 渲染报告并更新经验库
python3 -m seed_fission report <seed_id>
```

## Agent 研判要求

- 先读 `recall.md`，再逐个打开候选方法源码和相关 PRD 条款；不要只看方法名判断。
- 每个候选给出以下结论之一：
  - **同类缺陷**：与种子同一需求/同一契约维度上的错误，有证据、断言、对照，且离线复现；
  - **附带发现**：排查中顺带发现的其他问题，和种子不同类或需要额外确认；
  - **排除**：读源码后确认不是缺陷，写明理由；可复用的写入 `false_positives`。
- 调用方（UP）只写进 `impact` 影响链，不要算成同类缺陷。
- 结论必须有源码位置和证据；不确定、依赖版本或依赖接入关系的结论标 `†`（`dagger: true`），不计入正式结论。
- 每条缺陷写清：
  - `defect`：问题是什么；
  - `assertion`：修正后应该成立的事实；
  - `control`：同一处代码里本来就正确的一侧；
  - `evidence`：源码/PRD/测试证据；
  - `priority`、`relation`（F1–F8/UP 等）和源码片段位置。
- 不要编造行号；行号必须来自实际源码。正则/脚本发现只是候选，必须人工/Agent 读源码确认。

## `findings.json` 关键结构

```json
{
  "seed_id": "...",
  "title": "...",
  "input": {"desc": "...", "location": "Class.method"},
  "run": {"date": "YYYY-MM-DD", "llm": "Agent", "graph": "...", "source": "...", "prd": ["..."]},
  "summary": {"headline": "一句话总述", "points": [{"label": "...", "text": "..."}]},
  "seed": {"repo": "...", "method": "...", "path": "...", "lines": [1, 2], "node": 1, "defect": "...", "assertion": "...", "control": "...", "evidence": ["..."], "prd": ["..."], "code": {"path": "...", "from": 1, "to": 2, "mark": [1]}},
  "defects": [],
  "incidental": [],
  "impact": [{"level": "P1", "title": "...", "effect": "...", "chain": [{"rel": "...", "method": "..."}], "regression": ["..."]}],
  "verification": {"method": "...", "method_short": "...", "script": "...", "rows": [{"target": "...", "assertion": "...", "buggy": "...", "reference": "...", "reproduced": true}], "note": "..."},
  "excluded": [{"target": "...", "reason": "..."}],
  "pipeline": [{"step": "...", "result": "..."}],
  "limits": ["..."],
  "experience": {"patterns": [], "false_positives": []}
}
```

完整示例见 `examples/mini_audit/findings.json`；字段说明与报告渲染逻辑见 `seed_fission/report.py`。

## 经验沉淀

- 在 `findings.json` 的 `experience` 中写本次的 `patterns`（缺陷模式、怎么找、断言、可选 probe 正则）和 `false_positives`（误报类型）。
- `report` 会按键合并进 `experience/patterns.json`、`false_positives.json`，同键 `hits+1` 并记录来源。
- 改召回逻辑后执行 `python3 -m seed_fission regress`，在 `runs/` 下全部已有种子上重跑，确保旧候选没有丢。

## 禁止项

- 不修改被分析的源码仓库；所有结果只写到 `runs/<seed_id>/`、`cache/`、`experience/`。
- 不调用真实服务、不提交真实数据、不读取或输出凭证。
- 不把“相似”直接当“同类”，不把影响当缺陷，不伪造验证结果。
- 不把内部数据/私有源码粘贴到公开仓库或外部服务。
