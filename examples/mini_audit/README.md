# mini_audit 合成示例

这是一个完全合成的迷你项目，用来演示 `seed_fission` 的完整流程。所有类名、枚举和业务均为虚构，不包含任何真实数据。

## 场景

- `LabelRegistry.getColorLabels()` 使用 `colorLabels.subList(1, colorLabels.size())`，漏掉第一个颜色标签（种子）。
- `OtherLabelRegistry.getColorLabels()` 是正确实现，作为 F2 同名孪生对照。
- `LabelFacade.getAllLabels()` 同时调用种子和兄弟访问器，作为 F1/UP 影响链。
- `PolicyValidator.checkRequiredColors()` 与种子挂同一 PRD 条款，作为 F4 同条款候选。
- `ColorGroup.GROUP` 重复 `Color_Red` 且漏 `Color_Blue`，触发 `enum_set_incomplete` 模式扫描。
- 经验库里的 `collection-truncation` 探针会命中种子文件的 `subList(1, ...)`。

## 一条命令跑通

在仓库根目录执行：

```bash
python3 examples/mini_audit/run_demo.py
```

运行完成后输出报告路径（临时目录），直接 `open <path>` 查看 `report.html`。  
仓库内不会产生任何 `cache/`、`runs/` 文件；`run_demo.sh` 是等效的 shell 入口，内部同样调用 `run_demo.py`。

## 文件

| 路径 | 内容 |
|---|---|
| `graph/merged_graph.json` | 合成融合图谱（8 个方法节点、3 个 PRD 节点、调用/定位/PRD 边） |
| `source/` | 合成 Java 源码 |
| `prd/10.md` | 合成 PRD |
| `verify/verify_demo.py` | 离线验证脚本 |
| `run_demo.py` | 在临时目录端到端运行（推荐，不污染仓库） |
| `run_demo.sh` | shell 入口，内部调用 `run_demo.py` |
| `expected/` | 参考召回结果与报告 |
