# 缺陷种子裂变 Agent（Seed Fission Agent）

从一个已知缺陷种子（现象 + 方法位置）出发，在代码与需求融合图谱上按关系类型召回同类候选和影响面，由 Agent 逐条研判、写断言与离线验证，输出报告，并把缺陷模式与误报类型沉淀到经验库。

> 前置实现：BugGraph 建图 skill 见 [buggraph](https://github.com/ykghl123/buggraph)。

## 它能做什么

- **横向找同类**：F1 同入口兄弟、F2 平行/孪生实现、F3 下游函数、F4 同 PRD 条款、F5 邻近条款、F6 验收测试、F7 跨仓副本、F8 同族访问器、模式扫描、经验探针。
- **纵向看影响**：UP 调用方归并为影响链，只作为影响面，不算同类缺陷。
- **研判与验证**：Agent 阅读候选源码和 PRD，产出同类/附带/排除结论；每条缺陷必须有证据、断言、对照，并用离线模型重放。
- **经验沉淀**：缺陷模式和误报类型跨种子累计，下次召回自动调出。

## 快速开始（内置合成示例）

环境要求：Python 3.9+，只使用标准库。

```bash
# 推荐：在临时目录运行，不会在仓库里留 cache/runs/ 文件
python3 examples/mini_audit/run_demo.py
```

运行结束后输出报告路径和临时工作目录，直接 `open` 路径即可查看 `report.html`。

也可以用 shell 脚本（同样调用 `run_demo.py`，效果相同）：

```bash
bash examples/mini_audit/run_demo.sh
```

## 接入自己的项目

通过环境变量指定自己的融合图谱、源码快照和 PRD 目录：

```bash
export SEED_GRAPH=/path/to/merged_graph.json
export SEED_SRC=/path/to/source
export SEED_PRD=/path/to/prd
# 可选：
export SEED_CACHE=/path/to/cache/graph.pkl
export SEED_RUNS=/path/to/runs
export SEED_EXPERIENCE=/path/to/experience
export SEED_ENUM_DIR=/path/to/enums   # 可选，不设置时会在源码根内按文件名查找
```

然后：

```bash
python3 -m seed_fission cache
python3 -m seed_fission recall <seed_id> <方法名> <路径后缀> --desc "现象描述" [--family 枚举族]
# Agent 阅读 runs/<seed_id>/recall.md 后写 runs/<seed_id>/findings.json 和 verify/ 脚本
python3 -m seed_fission report <seed_id>
```

图谱结构可参考 `examples/mini_audit/graph/merged_graph.json` 与 `docs/DESIGN.md`。工具默认面向 Java/Spring 仓库的图谱格式；其他语言可复用关系召回思路，但模式扫描与源码解析需要自行适配。

## 作为 Agent / Skill 使用

- `AGENTS.md`：通用 coding agent 入口，适合支持 AGENTS.md 的环境。
- `SKILL.md`：Skill 形态入口，含完整工作流、输入契约、findings 约定与禁止项。
- `docs/DESIGN.md`：完整方法说明与设计细节。

## 目录

| 路径 | 内容 |
|---|---|
| `seed_fission/` | 确定性工具包：图谱缓存、分路召回、模式扫描、报告、经验库 |
| `experience/` | 通用缺陷模式与误报类型 |
| `examples/mini_audit/` | 合成示例：源码、PRD、迷你图谱、示例 findings、离线验证与运行脚本 |
| `docs/` | 脱敏后的方案文档 |
| `runs/`、`cache/` | 运行产物（已在 `.gitignore` 中忽略） |

## 边界与安全

- 全流程离线：只读源码与图谱，不调用真实服务，不读取或输出凭证。
- 当前不做自动修复，只给出缺陷位置、证据、断言、影响面和参考写法。
- 召回质量依赖输入图谱与源码快照；图谱缺边时可用源码文本补查、接口实现解析和 PRD 原文查找兜底，但报告会保留局限说明。
- 离线验证是简化模型重放，不等同于真实单测；有 JDK/构建环境时应再跑真实测试。
