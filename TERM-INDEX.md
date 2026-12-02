# 术语索引整理票与目录柜裁定（term_index）

无第三方依赖的标准库实现，把“同一行被两种获准的简称缩短、馆方不能规定谁先动笔”
建成一个**长度递减字符串重写系统**，并产出可复验的索引底单。

## 判定模型

1. **整理票 = 重写规则**。票指明版号/句锚（scope）、连续原词串 `pattern` 与较短
   替换串 `replacement`；两侧整词匹配，`len(replacement) < len(pattern)`，构造时强校验。
2. 每次替换总词数严格减少，所以从固定起稿出发任何套用序列都必然终止、可达节点有限，
   可达图是有向无环图（DAG）。
3. **可达词列图**广度展开全部合法整理先后：同一目标词列只登记一次（可交换的重复次序
   自然合并），但每个现有位置保留一条边——有重叠的替换分别追。每个终词保留一条
   从起稿到终词的实做路径（witness）。
4. **合流分析**：同一节点上两个位置互不相交时按词位平移验证可交换性；位置重叠时是
   临界对，两条一步边都保留，并在图上实查是否有共同后代。规则终止时按 Newman 引理，
   所有临界对可汇合 ⇔ 全局合流（终词唯一），代码同时用“终词数=1”直接印证。
5. **目录柜裁定**只依赖同一张图逐一对号：
   - 所有终词都已登记且同号 → `registered`，盖该号；
   - 终词指向两个及以上号，或目录本身有同词列多号 → `shelf-conflict`，附两套实做步骤；
   - 有未登记终词 → `unknown-final`，退库补词并附未知终词路径；未知词列绝不盖章。
6. 图带 SHA-256 指纹：同一送稿（起稿＋有效签票）在任何柜重算指纹一致，证明“底单
   完全相同、结论可因目录不同而不同”。

## 信任边界（题面规则的落地）

- `visibility="internal"` 的内页批条**不进有效集**，底单逐条注明“仅存内页，不得作
  公开用词许可”。
- `status="withdrawn"` 的原有撤回照用、维持撤回，不复活。
- 封存目录点名但交付缺页的票号列入 `missing_sealed_pages`，不得凭目录补造规则。
- 历史改号用 `retire()` 把旧号撤出现行目录、只留历史留痕；现行目录的同词列多号才算
  “明知号码冲突”，单独说明，不得任选一个盖下。
- `recheck` 按 `as_of` 复算截至某日的货架号，支持邻馆用旧凭条复核。

## 一键验证

```bash
bash ./term-demo.sh
```

运行 15 个单元测试、26 项内置场景断言，并在 `term-run/` 产出每案的
`delivery.json / graph.json / confluence.json / cabinets.json / verdicts.json / BASE-SHEET.md`
与总目 `INDEX.md`。

## 五个内置场景与题面的对应

| 案例 | 起稿 | 验证点 |
| --- | --- | --- |
| case-1-guqiaobei | 古 桥 北 | 主线：先左得“古 北”、先右得“古”；两柜同底单，都查甲架则签甲，古北在乙架则号歧退两套路径；内页票/撤回/封存缺页同捆演示剔除 |
| case-2-amended-gubei | 古 桥 北 | 送件加“古 北→北”：北未立目→退库补词；北在乙架→甲乙号歧，不能登记 |
| case-3-disjoint | 甲 乙 丙 丁 | 两票互不相交，交换次序不漏终词，菱形在图上合并为唯一终词 |
| case-4-overlap-joinable | a b c | 显眼的重叠临界对可汇合，Newman 引理下唯一终词，正常登记 |
| case-5-neighbor-history | x y z | 邻馆有限新票、明知号码冲突单独说明、旧凭条按 as_of 复核、图指纹重算一致 |

## CLI

```bash
# 只建可达图与合流报告（送稿席可复用产物，各柜不必重画）
python3 -m term_index build-graph --bundle term-run/case-1-guqiaobei/delivery.json

# 某座目录柜逐案受理；退出码 0=登记，2=号歧/退库补词
python3 -m term_index adjudicate --bundle <delivery.json> \
  --cabinets <cabinets.json> --cabinet 本馆甲柜 [--sheet 底单.md]

# 按旧目录复核当时货架号；退出码 0=查到，3=当时未立目
python3 -m term_index recheck --cabinets <cabinets.json> \
  --cabinet 邻馆柜 --word-seq "z" --as-of 2026-10-15
```

## 模块

- `term_index/core.py`：票与整词匹配、可达词列图、临界对/可交换分析、Newman 合流报告、图指纹。
- `term_index/delivery.py`：内外稿交付、封存缺页、有效签票筛定。
- `term_index/cabinet.py`：目录柜登记/撤架、逐案裁定、逐案可达查询、历史复查。
- `term_index/report.py`：可复验 Markdown 底单渲染。
- `term_index/demo.py`：题面五场景的可执行断言。
- `term_index/cli.py` / `__main__.py`：命令行入口。
