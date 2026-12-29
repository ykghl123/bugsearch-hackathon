# 经验库视图

由 experience/*.json 自动生成，改经验请改 JSON。

## 缺陷模式

### 集合被截断（collection-truncation）

- 长什么样：返回前 subList / stream().limit(n) 截掉了部分成员
- 怎么找：孪生逐行对比；检索 subList( / .limit(；经验探针：probe 正则在种子、同入口和下游方法所在文件中检索；经验探针也检索常数终点的 subList(0, n)，展开循环里出现时多半是调试残留
- 断言写法：返回的成员数等于源集合；对照未截断的一侧
- 探针：`\.subList\(\s*[1-9]|\.subList\(\s*0\s*,\s*\d+\s*\)|\.subList\(.*-\s*\d+\s*\)|\.limit\(\s*\d+\s*\)`
- 命中 5 次，来源：case-1、case-6、case-5、case-3、mini_audit

### 枚举集合漏项或重复（enum-set-incomplete）

- 长什么样：手写的配置子类型集合（List.of / Arrays.asList）和枚举里同父级的子项对不上：漏一项或某项写两次
- 怎么找：扫描规则 enum_set_incomplete（限定种子枚举族）；同一入口并列调用的兄弟集合方法（F1）
- 断言写法：集合等于枚举中同父级的全部子项，每项一次；对照首项在集合中
- 命中 1 次，来源：case-1

### 孪生实现漂移（twin-drift）

- 长什么样：同一契约在两个仓库或两个类里各有一份实现（同 AST 指纹或同名），其中一份改错、多一步或少一步
- 怎么找：图谱同 AST 指纹 / 同名异文件找孪生（F2）；种子及其被调方都与孪生逐行对比；差异行逐条按 PRD 判定
- 断言写法：同一输入下两份实现输出一致；对照两侧本来就相同的分支
- 命中 1 次，来源：case-6

### 标签挂错父级（enum-parent-mismatch）

- 长什么样：ConfigType 与 SubConfigType 搭配构建标签时，子项的父级不是所用的 ConfigType
- 怎么找：扫描规则 enum_parent_mismatch（限定种子枚举族）
- 断言写法：子项 type 等于其父级 ConfigType 的 type；对照同树其他子项
- 命中 1 次，来源：case-6

### 同族访问器离群（accessor-family-drift）

- 长什么样：同一初始化块装填的一族字段各配一组访问器（getXxxLabels / isXxxSubType），其中某个访问器形态与兄弟不同（多截断、多过滤），或读了别的字段（复制粘贴没改名）
- 怎么找：召回自动列出同族访问器，标记形态离群和方法名与字段不符；对照同族其余访问器；查有装填却没人读取的字段
- 断言写法：访问器返回值等于它对应字段的完整内容；对照同族形态一致的访问器
- 命中 1 次，来源：case-5

### 配置覆盖不生效（config-override-ignored）

- 长什么样：读取外部配置（环境变量、配置项）后，校验通过的分支仍返回默认值，配置算出来没人用
- 怎么找：种子是常量时，召回落到读取它的方法，逐个核对每个 return 所在的分支条件；经验探针：probe 正则检索返回默认常量的语句
- 断言写法：配置为合法值时按配置执行；对照为空、非法时回落默认
- 探针：`return\s+DEFAULT_[A-Z_]+\s*;`
- 命中 1 次，来源：case-4

### 定时周期与需求不符（schedule-period-mismatch）

- 长什么样：cron 常量或 @Scheduled 的周期与 PRD 写的频率不一致（每周写成每天等）
- 怎么找：种子是 cron 常量时，召回列出同形态 cron 字面量；PRD 原文检索 每周 / 每天 / 每日 / 每小时，与 cron 的星期位、日位逐一对照
- 断言写法：N 天内的触发次数等于 PRD 规定的频率；对照表达式合法、时刻在低峰
- 命中 1 次，来源：case-4

### 方法名与枚举常量不符（name-constant-mismatch）

- 长什么样：方法名点名了枚举的某个常量，方法体用的却是同一枚举的另一个常量，多见于成对方法复制粘贴
- 怎么找：召回自动检查种子、同入口和下游方法：只比较各常量独有的词；查只被读取、从未被写入的枚举常量，对应的分支多半走不到
- 断言写法：按方法名对应的那一侧写入或判断；对照成对的另一个方法
- 命中 1 次，来源：case-4

### 上限判断差一（upper-bound-off-by-one）

- 长什么样：「最多 N 个 / N 字符」写成 size() >= N 或 length() >= N，恰好等于上限被拒；同一个校验器里常常多处同时写错
- 怎么找：种子是一处上限判断时，逐个读同一校验器里所有个数、长度判断的比较符，和同类里写对的那几处对照；经验探针：probe 正则检索 size() / length() 与 max、limit 变量的 >= 比较；对照同仓同语义的另一个校验器
- 断言写法：恰好等于上限放行、超出 1 个拒绝
- 探针：`\.(size|length)\(\)\s*>=\s*\w*(max|Max|MAX|limit|Limit|LIMIT)\w*`
- 命中 1 次，来源：case-7

### 列表插入位置错误（list-insert-position）

- 长什么样：按输入顺序构建列表时，某个分支用 add(0, x) 插到头部，另一个分支追加到尾部，输出顺序被打乱
- 怎么找：同一个循环里各分支的写入方式逐个比对（add / add(0, …) / addAll）；经验探针：probe 正则检索 add(0, …)，只看出现在循环内的
- 断言写法：输出顺序与输入顺序一致；对照只有一个元素时顺序不变
- 探针：`\.add\(\s*0\s*,`
- 命中 1 次，来源：case-3

### 空白输入被当作筛选条件（blank-as-filter）

- 长什么样：查询筛选项用 isNotEmpty / != '' 判断后拼 LIKE 或 = 条件，只输入空格时结果被过滤为空
- 怎么找：从种子上游取 Criteria.createCriteria() 的全部调用者，逐个看字符串筛选项的判空写法；同一方法里有的字段已用 isNotBlank、有的没有，优先报；Mapper XML 中 <if test="x != null and x != ''"> 与 isNotEmpty 等价，沿调用链确认 service / controller 是否先 trim 或置空；校验层判空白为未填写但不回写参数，查询层仍会拼条件；commit 种子：从修复前后的代码取出被替换的写法，全源码反查残留（recall --before / --after）；SQL 条件只判 != null 比 != '' 更弱，连空串都会拼条件；isEmpty 后置 null 的归一化放不过空格
- 断言写法：筛选字段只输入空格时结果与未填写一致；对照正常值、已 isNotBlank 的同级字段
- 探针：`StringUtils\.isNotEmpty\(\s*\w+\.get\w+\(\)\s*\)|test=["'][^"']*!=\s*null["']`
- 命中 1 次，来源：case-2

## 误报类型

- **先放父项再 addAll**（head-then-addall）：单元素起始列表随后 addAll 补齐，扫描会报漏项，实际缺项来自被 addAll 的集合。命中 1 次，来源：case-1
- **构造参数重复引用常量**（same-const-in-ctor）：同一行多次引用同一常量是构造参数，不是集合重复。命中 1 次，来源：case-1
- **配置侧按设计读旧 type**（config-reads-legacy-type）：配置侧按兼容设计读旧编号、输出层再做新旧映射，配置侧出现旧编号不是缺陷。命中 1 次，来源：case-6
- **按范围分流的孪生差异**（design-divergent-twins）：两侧按不同范围/条件取子集是设计差异，以 PRD 和验收测试为准。命中 1 次，来源：case-6
- **分组有意取子集**（group-intentional-subset）：枚举分组只列部分同父级子项是设计，以验收测试和 PRD 为准。命中 1 次，来源：case-6
- **短指纹碰撞孪生**（trivial-fingerprint-twin）：单行 return 等极短方法的 AST 指纹大量碰撞，不同名时不是孪生；召回已按 30 节点阈值过滤。命中 1 次，来源：case-5
- **配置或库表加载的映射**（db-loaded-label-map）：映射从配置或库表加载、代码里没有写死列表时，不存在代码侧漏项。命中 1 次，来源：case-5
- **无需求约束的其他定时任务**（unconstrained-job-cron）：同形态 cron 字面量大多属于别的定时任务，PRD 没写频率时不判缺陷，只作对照。命中 1 次，来源：case-4
- **放入前判断容量**（capacity-check-before-insert）：在加入新元素之前判断「已满」、或加入后达到上限即停止时，用 >= 是对的；只有校验一个已经完整的列表时才应该用 >。命中 1 次，来源：case-7
- **有上限保护的截断**（guarded-cap-truncation）：外层先判断 size() > N 再 subList(0, N)，是有意的数量上限，不是丢成员。命中 1 次，来源：case-3
- **有意置顶**（intentional-pin-to-top）：循环外单次 add(0, x) 把固定分组放在最前，是展示设计。命中 1 次，来源：case-3
- **必填参数 isEmpty 校验**（required-param-isEmpty）：isEmpty 后抛参数错误或提前返回，空格只影响错误码，不会过滤查询结果。命中 1 次，来源：case-2
- **查询前已归一化**（normalized-before-query）：控制层或 service 层已 trim / isBlank → null，XML 的 != '' 不会收到空白。命中 1 次，来源：case-2
- **内部参数的空值判断**（internal-param-filter）：参数来自常量、数据库或定时任务，不是用户输入，空格不会出现。命中 1 次，来源：case-2
