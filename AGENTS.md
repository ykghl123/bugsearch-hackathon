# Seed Fission Agent 入口

本仓库是一个可执行的缺陷种子裂变 Agent 工具包。**开始工作前先读 `SKILL.md` 和 `docs/DESIGN.md`**，按其中的流程执行。

## 先验证环境

```bash
python3 examples/mini_audit/run_demo.py
```

脚本会在临时目录完成 `cache → recall → 离线验证 → report`，并打印临时目录中的 `recall.md`、`report.html`、`report.md` 路径；不会污染仓库。`bash examples/mini_audit/run_demo.sh` 是等效入口。

## 工作流

1. 确认种子：`seed_id`、`method`、`path_suffix`、`--desc`，必要时加 `--family`、`--before`、`--after`。
2. 配置数据路径（不设置则使用内置 `examples/mini_audit`）：
   `SEED_GRAPH`、`SEED_SRC`、`SEED_PRD`，可选 `SEED_CACHE`、`SEED_RUNS`、`SEED_EXPERIENCE`、`SEED_ENUM_DIR`。
3. 执行 `python3 -m seed_fission cache`。
4. 执行 `python3 -m seed_fission recall ...`，阅读 `runs/<seed_id>/recall.md` 与候选源码/PRD。
5. 写 `runs/<seed_id>/findings.json` 和 `runs/<seed_id>/verify/` 离线验证脚本。
6. 执行 `python3 -m seed_fission report <seed_id>`。

## 约定

- 只读源码与图谱，不修改被分析仓库；输出只写 `runs/`、`cache/`、`experience/`。
- 结论必须有源码证据、断言和对照；不确定的标 `†`；影响链和同类缺陷分开。
- 不调用真实服务、不读凭证、不提交私有数据。
- 工具只用 Python 标准库；运行环境要求 Python 3.9+。
- 详细输入契约、findings 字段与禁止项见 `SKILL.md`；方法论与召回路线见 `docs/DESIGN.md`。
