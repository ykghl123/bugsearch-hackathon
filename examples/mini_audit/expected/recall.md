# 召回摘要：mini_audit

种子：颜色标签列表首项缺失
位置：demo-app LabelRegistry.getColorLabels demo-app/src/main/java/com/example/demo/LabelRegistry.java:25-27（节点 1001）
枚举族：Color；同域引用 6 个：ConfigType.ALL_COLORS、ConfigType.Color、ConfigType.ConfigType、SubConfigType.Color_Blue、SubConfigType.Color_Green、SubConfigType.Color_Red
同域编号：100101、100102、100103
条款来源：图谱定位边

```java
    public List<SubConfigType> getColorLabels() {
        return normalizeColorLabels(colorLabels.subList(1, colorLabels.size()));
    }
```

## 统计

{"F1": 2, "F2": 1, "F3": 1, "F4": 1, "F5": 1, "F6": 0, "UP": 1, "SRC": 0, "FX": 0, "F4F5_in_domain": 0, "clauses": 1, "section_added": 0, "scan": 1, "twin_pairs_with_diff": 1, "accessor_outliers": 2, "probes": 1, "text_callers": 0, "name_const_mismatch": 0, "quantifier_mismatch": 0, "graph_drift": 0, "graph_missing_file": 0, "src_only": 6}

## 图谱与源码一致性

- 源码根中的仓库：图谱方法 8 个，源码解析方法 / 语句 14 个
- 图谱节点在源码中找不到文件：0；行号漂移：0（0 个文件）
- 源码有、图谱没有的方法 / 语句：6（其中带 SQL 的 0）；这部分由 SRC 路线和 FX 反查兜底


## 方法名与枚举常量不符

- 无

## 注释量词与代码不符

- 无

## 孪生逐行对比（F2）

- LabelRegistry.getColorLabels（demo-app）vs OtherLabelRegistry.getColorLabels（demo-app）：2 行差异
    -return normalizeColorLabels(colorLabels.subList(1, colorLabels.size()));
    +return colorLabels;

## 同族访问器对照（与种子字段同一初始化块装填的字段及其读取方法）

- LabelRegistry.getColorLabels L25：`return normalizeColorLabels(colorLabels.subList(1, colorLabels.size()));`  【形态离群、种子】
- LabelRegistry.getShapeLabels L29：`return shapeLabels;`
- LabelRegistry.getBorderLabels L33：`return borderLabels;`
- LabelRegistry.getColorSubTypes L37：`return shapeLabels;`  【方法名与字段不符】

## 文本补查（图谱缺 CALLS 边的调用点）

- 无

## 经验探针

- [collection-truncation] LabelRegistry.java:26 `return normalizeColorLabels(colorLabels.subList(1, colorLabels.size()));`

## 模式扫描

- [enum_set_incomplete] demo-app/src/main/java/com/example/demo/ColorGroup.java:7 重复：Color_Red；同父级未列入：Color_Blue 强

## F1 同一被调方法的其他调用入口（2）

- LabelRegistry.getShapeLabels（demo-app，LabelRegistry.java，节点 1002，L29-31）：与种子同被 getAllLabels 调用
- LabelRegistry.getBorderLabels（demo-app，LabelRegistry.java，节点 1003，L33-35）：与种子同被 getAllLabels 调用

## F2 同一契约的平行实现（1）

- OtherLabelRegistry.getColorLabels（demo-app，OtherLabelRegistry.java，节点 1020，L9-11）：种子孪生（同 AST 指纹或同名异文件）

## F3 下游函数（接口落到实现，最多 5 跳）（1）

- LabelRegistry.normalizeColorLabels（demo-app，LabelRegistry.java，节点 1005，L41-46）：种子直接调用（CALLS 种子→此方法）

## F6 验收场景（0）


## F4 同一条款的其他实现（1）

- 【域外】PolicyValidator.checkRequiredColors（demo-app，PolicyValidator.java，节点 1010，L11-13）：同条款 9002「颜色标签完整返回」 conf=0.9

## F5 关联条款（1）

- 【域外】LabelRegistry.getShapeLabels（demo-app，LabelRegistry.java，节点 1002，L29-31）：关联条款 DEPENDS_ON 9003「形状与边框标签完整返回」

## UP 调用方（影响链）（1）

- LabelFacade.getAllLabels（demo-app，LabelFacade.java，节点 1030，L10-16）：直接调用种子

## SRC 源码兜底（图谱缺失、行号漂移或缺边时，按源码调用图补的同入口 / 下游 / 调用方）（0）


## FX 修复前写法残留（commit 种子：被替换的写法在全部源码中的残留，含 SQL 条件与调用链归一化核对）（0）


## 关联 PRD 条款

- 10.md:4（9002）颜色标签完整返回

## 经验库

- 模式「枚举集合漏项或重复」：手写的配置子类型集合（List.of / Arrays.asList）和枚举里同父级的子项对不上：漏一项或某项写两次；怎么找：扫描规则 enum_set_incomplete（限定种子枚举族）；同一入口并列调用的兄弟集合方法（F1）
- 模式「集合被截断」：返回前 subList / stream().limit(n) 截掉了部分成员；怎么找：孪生逐行对比；检索 subList( / .limit(；经验探针：probe 正则在种子、同入口和下游方法所在文件中检索；经验探针也检索常数终点的 subList(0, n)，展开循环里出现时多半是调试残留
- 模式「孪生实现漂移」：同一契约在两个仓库或两个类里各有一份实现（同 AST 指纹或同名），其中一份改错、多一步或少一步；怎么找：图谱同 AST 指纹 / 同名异文件找孪生（F2）；种子及其被调方都与孪生逐行对比；差异行逐条按 PRD 判定
- 模式「标签挂错父级」：ConfigType 与 SubConfigType 搭配构建标签时，子项的父级不是所用的 ConfigType；怎么找：扫描规则 enum_parent_mismatch（限定种子枚举族）
- 模式「同族访问器离群」：同一初始化块装填的一族字段各配一组访问器（getXxxLabels / isXxxSubType），其中某个访问器形态与兄弟不同（多截断、多过滤），或读了别的字段（复制粘贴没改名）；怎么找：召回自动列出同族访问器，标记形态离群和方法名与字段不符；对照同族其余访问器；查有装填却没人读取的字段
- 模式「配置覆盖不生效」：读取外部配置（环境变量、配置项）后，校验通过的分支仍返回默认值，配置算出来没人用；怎么找：种子是常量时，召回落到读取它的方法，逐个核对每个 return 所在的分支条件；经验探针：probe 正则检索返回默认常量的语句
- 模式「定时周期与需求不符」：cron 常量或 @Scheduled 的周期与 PRD 写的频率不一致（每周写成每天等）；怎么找：种子是 cron 常量时，召回列出同形态 cron 字面量；PRD 原文检索 每周 / 每天 / 每日 / 每小时，与 cron 的星期位、日位逐一对照
- 模式「方法名与枚举常量不符」：方法名点名了枚举的某个常量，方法体用的却是同一枚举的另一个常量，多见于成对方法复制粘贴；怎么找：召回自动检查种子、同入口和下游方法：只比较各常量独有的词；查只被读取、从未被写入的枚举常量，对应的分支多半走不到
- 模式「上限判断差一」：「最多 N 个 / N 字符」写成 size() >= N 或 length() >= N，恰好等于上限被拒；同一个校验器里常常多处同时写错；怎么找：种子是一处上限判断时，逐个读同一校验器里所有个数、长度判断的比较符，和同类里写对的那几处对照；经验探针：probe 正则检索 size() / length() 与 max、limit 变量的 >= 比较；对照同仓同语义的另一个校验器
- 模式「列表插入位置错误」：按输入顺序构建列表时，某个分支用 add(0, x) 插到头部，另一个分支追加到尾部，输出顺序被打乱；怎么找：同一个循环里各分支的写入方式逐个比对（add / add(0, …) / addAll）；经验探针：probe 正则检索 add(0, …)，只看出现在循环内的
- 模式「空白输入被当作筛选条件」：查询筛选项用 isNotEmpty / != '' 判断后拼 LIKE 或 = 条件，只输入空格时结果被过滤为空；怎么找：从种子上游取 Criteria.createCriteria() 的全部调用者，逐个看字符串筛选项的判空写法；同一方法里有的字段已用 isNotBlank、有的没有，优先报；Mapper XML 中 <if test="x != null and x != ''"> 与 isNotEmpty 等价，沿调用链确认 service / controller 是否先 trim 或置空；校验层判空白为未填写但不回写参数，查询层仍会拼条件；commit 种子：从修复前后的代码取出被替换的写法，全源码反查残留（recall --before / --after）；SQL 条件只判 != null 比 != '' 更弱，连空串都会拼条件；isEmpty 后置 null 的归一化放不过空格
- 误报「先放父项再 addAll」：单元素起始列表随后 addAll 补齐，扫描会报漏项，实际缺项来自被 addAll 的集合
- 误报「构造参数重复引用常量」：同一行多次引用同一常量是构造参数，不是集合重复
- 误报「配置侧按设计读旧 type」：配置侧按兼容设计读旧编号、输出层再做新旧映射，配置侧出现旧编号不是缺陷
- 误报「按范围分流的孪生差异」：两侧按不同范围/条件取子集是设计差异，以 PRD 和验收测试为准
- 误报「分组有意取子集」：枚举分组只列部分同父级子项是设计，以验收测试和 PRD 为准
- 误报「短指纹碰撞孪生」：单行 return 等极短方法的 AST 指纹大量碰撞，不同名时不是孪生；召回已按 30 节点阈值过滤
- 误报「配置或库表加载的映射」：映射从配置或库表加载、代码里没有写死列表时，不存在代码侧漏项
- 误报「无需求约束的其他定时任务」：同形态 cron 字面量大多属于别的定时任务，PRD 没写频率时不判缺陷，只作对照
- 误报「放入前判断容量」：在加入新元素之前判断「已满」、或加入后达到上限即停止时，用 >= 是对的；只有校验一个已经完整的列表时才应该用 >
- 误报「有上限保护的截断」：外层先判断 size() > N 再 subList(0, N)，是有意的数量上限，不是丢成员
- 误报「有意置顶」：循环外单次 add(0, x) 把固定分组放在最前，是展示设计
- 误报「必填参数 isEmpty 校验」：isEmpty 后抛参数错误或提前返回，空格只影响错误码，不会过滤查询结果
- 误报「查询前已归一化」：控制层或 service 层已 trim / isBlank → null，XML 的 != '' 不会收到空白
- 误报「内部参数的空值判断」：参数来自常量、数据库或定时任务，不是用户输入，空格不会出现
