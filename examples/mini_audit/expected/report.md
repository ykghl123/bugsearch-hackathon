# 合成示例：颜色标签列表漏首项 · 缺陷种子裂变报告

种子：颜色标签列表首项缺失｜位置：LabelRegistry.getColorLabels｜2026-12-26

| 同类缺陷 | 影响链 | 断言复现 | 已排除 | 经验条目 |
|---|---|---|---|---|
| 1 | 1 | 2/2 | 4 | 1 |

## 结论

**种子确认：getColorLabels 用 subList(1, size) 返回了后两个颜色标签，漏掉第一个；同一 PRD 条款下还有一处同类的 subList(0, 2) 截断。**

- **种子**：LabelRegistry.getColorLabels 第 26 行 colorLabels.subList(1, colorLabels.size()) 丢掉首项 Color_Red，只返回 Color_Green、Color_Blue。
- **D1 同条款截断（P1）**：PolicyValidator.checkRequiredColors 第 12 行 requiredColors.subList(0, 2) 只返回前两个颜色，漏掉 Color_Blue。
- **影响面**：LabelFacade.getAllLabels 调用 getColorLabels，页面聚合结果会缺少 Color_Red；建议回归颜色标签列表与聚合标签接口。
- **验证**：离线模型断言：缺陷写法返回 2/3 项并缺少预期成员，参考写法返回 3/3 项；2/2 条复现。

## 种子

### 种子 · 合成示例：颜色标签列表漏首项

- 位置：demo-app · LabelRegistry.java:26（LabelRegistry.getColorLabels，图谱节点 1001）
- 问题：colorLabels.subList(1, colorLabels.size()) 从下标 1 开始截取，丢掉第一个颜色标签 Color_Red
- 断言：getColorLabels 返回全部 3 个颜色标签（Color_Red、Color_Green、Color_Blue）
- 对照：getShapeLabels 直接返回完整 shapeLabels；normalizeColorLabels 原样返回入参
- 证据：PRD 10.1：颜色标签列表必须完整返回全部颜色子项，不得截断或漏项
- 证据：同名实现 OtherLabelRegistry.getColorLabels 直接返回完整 colorLabels，逐行对比有 2 行差异
- 证据：经验模式 collection-truncation 的 probe 正则命中第 26 行 subList(1, ...)
- 需求：10.md:4 颜色标签完整返回

```java
    25|     public List<SubConfigType> getColorLabels() {
>   26|         return normalizeColorLabels(colorLabels.subList(1, colorLabels.size()));
    27|     }
```

## 同类缺陷（1）

### D1 [P1] 同一条款下的必选颜色列表被截断为前两项

- 位置：demo-app · PolicyValidator.java:12（PolicyValidator.checkRequiredColors，图谱节点 1010）
- 问题：requiredColors.subList(0, 2) 只返回前两个颜色，漏掉 Color_Blue
- 断言：checkRequiredColors 返回全部 3 个必选颜色（Color_Red、Color_Green、Color_Blue）
- 对照：requiredColors 列表定义本身包含 3 个颜色；同条款的种子修复后也应返回完整列表
- 关系：F4 同条款实现：同 PRD 条款 9002 的其他实现（图谱 IMPLEMENTED_BY 9002 → 1010）
- 验证：离线模型：requiredColors[:2] 返回 2/3 项，缺少 Color_Blue；参考写法返回 3/3 项。
- 证据：PRD 10.1：颜色标签列表必须完整返回全部颜色子项
- 证据：requiredColors 在第 8-9 行完整声明了 3 个颜色，第 12 行却截断为 2 个
- 需求：10.md:4 颜色标签完整返回

```java
    11|     public List<SubConfigType> checkRequiredColors() {
>   12|         return requiredColors.subList(0, 2);
    13|     }
```

## 附带发现（1）

### X1 getColorSubTypes 读取了 shapeLabels

- 位置：demo-app · LabelRegistry.java:37（LabelRegistry.getColorSubTypes，图谱节点 1004）
- 问题：方法名是 getColorSubTypes，但方法体返回 shapeLabels，疑似复制粘贴未改名
- 断言：getColorSubTypes 应返回颜色标签集合 colorLabels
- 对照：getShapeLabels 返回 shapeLabels，方法名与字段一致
- 关系：F8 同族访问器：同族访问器对照：形态正常但方法名与所读字段不符
- 证据：第 38 行 return shapeLabels 与字段名 colorLabels 不一致

## 影响面（1 条链）

### [P1] 聚合标签接口返回缺少 Color_Red

LabelFacade.getAllLabels 调用种子方法，聚合出的标签列表会少第一个颜色标签；页面颜色筛选或展示缺项。

链路：调用方 LabelFacade.getAllLabels → 调用 LabelRegistry.getColorLabels → 调用 LabelRegistry.normalizeColorLabels

建议回归：
- 聚合接口返回的颜色标签包含 Color_Red、Color_Green、Color_Blue
- 只含一个颜色标签时，getColorLabels 仍返回该标签，不得为空

## 验证结果

离线验证：读取合成源码确认 subList 写法，用 Python 内存模型重放截断断言；缺陷写法缺成员、参考写法返回完整列表。

| 对象 | 断言 | 缺陷代码 | 参照实现 |
|---|---|---|---|
| 种子 LabelRegistry.getColorLabels | 返回全部 3 个颜色标签 | 返回 2 项，缺少 Color_Red | 返回 3 项完整列表 |
| D1 PolicyValidator.checkRequiredColors | 返回全部 3 个必选颜色 | 返回 2 项，缺少 Color_Blue | 返回 3 项完整列表 |

脚本：examples/mini_audit/verify/verify_demo.py。只读合成源码，不调用任何真实服务；Java 单测未运行。

## 查过、已排除（4）

| 对象 | 排除原因 |
|---|---|
| LabelRegistry.getShapeLabels | 直接返回完整 shapeLabels，无截断，作为对照组 |
| LabelRegistry.getBorderLabels | 直接返回完整 borderLabels，无截断，作为对照组 |
| OtherLabelRegistry.getColorLabels | 同名异文件实现直接返回完整 colorLabels，是正确的孪生对照 |
| LabelRegistry.normalizeColorLabels | 仅做空值兜底并原样返回入参，不改变成员数量 |

## 运行过程

1. 定位：图谱节点 1001 LabelRegistry.getColorLabels
2. 召回：F1=2、F2=1、F3=1、F4=1、F5=1、UP=1；F8 访问器离群 2 个；模式扫描命中 1 条；经验探针命中 1 条
3. 研判：确认种子与 D1 同类缺陷，排除 4 个对照/无关候选
4. 验证：2/2 条断言在缺陷写法上复现，参考写法成立
5. 报告：生成 report.html 与 report.md

图谱：examples/mini_audit/graph/merged_graph.json｜源码：examples/mini_audit/source｜需求：10.md｜判定模型：合成示例（预写 findings，无需模型）

## 经验变更

- 复用：集合被截断（collection-truncation）

## 排查耗时（参考）：0 分钟

| 阶段 | 时间 | 耗时 | 说明 |
|---|---|---|---|
| 召回 | 14:21–14:21 | 0 分钟 |  |
| 研判、补查与离线验证 | 14:21–14:21 | 0 分钟 |  |
| 结论与报告 | 14:21–14:21 | 0 分钟 |  |

2026-12-26，北京时间。由运行时自动记录的时间点推算，精确到分钟。

## 口径与限制

- 本示例为完全合成的演示数据，不代表任何真实业务系统。
- 离线验证是简化模型重放，不等同于真实 Java 单测。
- 报告只展示示例流程，实际项目需要提供自己的融合图谱、源码快照和 PRD。
