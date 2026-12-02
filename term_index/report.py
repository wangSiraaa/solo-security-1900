"""把送稿、可达图、合流报告与各柜裁定渲染成可复验的 Markdown 底单。"""
from __future__ import annotations

from typing import List, Sequence

from .cabinet import Cabinet
from .core import ConfluenceReport, ReachabilityGraph, graph_fingerprint, render_words
from .delivery import DeliveryBundle, effective_tickets


def _path_lines(graph: ReachabilityGraph, final) -> List[str]:
    edges = graph.witness_path[final]
    lines = [f"1. 起稿 `{render_words(graph.root)}`"]
    current = graph.root
    for step, edge in enumerate(edges, start=2):
        lines.append(
            f"{step}. 位置 {edge.position} 用票 {edge.ticket_id}"
            f"（{edge.rule_text}）：`{render_words(edge.source)}` → "
            f"`{render_words(edge.target)}`"
        )
        current = edge.target
    if not edges:
        lines.append("　（起稿即终词，无步骤）")
    return lines


def render_base_sheet(
    bundle: DeliveryBundle,
    graph: ReachabilityGraph,
    report: ConfluenceReport,
    verdicts: Sequence[dict],
) -> str:
    out: List[str] = []
    out.append(f"# 索引底单 {bundle.bundle_id}")
    out.append("")
    out.append(f"- 真正送达版本：`{bundle.edition}`")
    out.append(f"- 句锚：`{bundle.anchor}`（scope `{bundle.scope}`）")
    out.append(f"- 起稿词列：`{bundle.root_text}`")
    out.append(f"- 可达图指纹：`{graph_fingerprint(graph)}`")
    if bundle.remark:
        out.append(f"- 备注：{bundle.remark}")
    out.append("")

    out.append("## 签票甄别")
    out.append("")
    out.append("| 票号 | 规则 | 来源 | 能见度 | 状态 | 是否有效 |")
    out.append("| --- | --- | --- | --- | --- | --- |")
    for ticket in bundle.tickets:
        out.append(
            f"| {ticket.ticket_id} | {bundle.rule_text(ticket)} | {ticket.source} | "
            f"{ticket.visibility} | {ticket.status} | "
            f"{'有效' if ticket.is_effective() else '剔除'} |"
        )
    out.append("")
    effective = effective_tickets(bundle)
    out.append(f"本行有效签票 {len(effective)} 张：" + "、".join(t.ticket_id for t in effective))
    out.append("")
    notes = bundle.exclusion_notes()
    if notes:
        out.append("### 剔除与缺页说明")
        out.append("")
        for note in notes:
            out.append(f"- {note}")
        out.append("")

    out.append("## 可达词列图")
    out.append("")
    out.append(f"- 节点 {len(graph.nodes)} 个，边 {len(graph.edges)} 条，终词 {len(graph.finals)} 个。")
    out.append("- 每个现有位置一条边；有重叠的替换分别列出，可交换的重复次序只留同一目标节点。")
    out.append("")
    out.append("| 源词列 | 位置 | 票号 | 规则 | 目标词列 |")
    out.append("| --- | --- | --- | --- | --- |")
    for edge in sorted(
        graph.edges, key=lambda e: (render_words(e.source), e.position, e.ticket_id)
    ):
        out.append(
            f"| `{render_words(edge.source)}` | {edge.position} | {edge.ticket_id} | "
            f"{edge.rule_text} | `{render_words(edge.target)}` |"
        )
    out.append("")

    out.append("## 终词与实做路径（每个终词保留一条合法路径）")
    out.append("")
    for final in graph.finals:
        out.append(f"### 终词 `{render_words(final)}`")
        out.append("")
        out.extend(_path_lines(graph, final))
        out.append("")

    out.append("## 合流分析（与目录柜无关，只看送稿）")
    out.append("")
    out.append(
        f"- 终词数：{report.final_count}；局部合流：{'是' if report.locally_confluent else '否'}。"
    )
    out.append(
        "- 规则长度严格递减，重写必然终止；按 Newman 引理，终止系统上所有临界对可汇合即全局合流。"
    )
    out.append("")
    if report.disjoint_commuting:
        out.append("### 互不相交、可交换的次序（重复次序合并）")
        out.append("")
        for pair in report.disjoint_commuting:
            out.append(
                f"- 节点 `{render_words(pair.node)}`：票 {pair.first.ticket_id}@位{pair.first.start}"
                f" 与票 {pair.second.ticket_id}@位{pair.second.start} 互不相交，"
                f"两侧均到 `{render_words(pair.join_word)}`，{pair.note}。"
            )
        out.append("")
    if report.critical_pairs:
        out.append("### 重叠临界对（两条替换分别追）")
        out.append("")
        for pair in report.critical_pairs:
            join = "可汇合到 `{}`".format(render_words(pair.join_word)) if pair.joinable else "不可汇合"
            out.append(
                f"- 节点 `{render_words(pair.node)}`：票 {pair.first.ticket_id}@位{pair.first.start}"
                f"→`{render_words(pair.target_a)}`，票 {pair.second.ticket_id}@位{pair.second.start}"
                f"→`{render_words(pair.target_b)}`，{join}。{pair.note}。"
            )
        out.append("")

    out.append("## 各目录柜裁定（同一底单逐一对号）")
    out.append("")
    out.append("| 目录柜 | 结论 | 货架号 | 未知终词 | 号码冲突 |")
    out.append("| --- | --- | --- | --- | --- |")
    for verdict in verdicts:
        out.append(
            f"| {verdict['cabinet']} | {verdict['status']} | "
            f"{verdict.get('registered_shelf') or '／'} | "
            f"{','.join(verdict['unknown_finals']) or '无'} | "
            f"{'有' if verdict['catalog_conflicts'] else '无'} |"
        )
    out.append("")
    for verdict in verdicts:
        out.append(f"### 柜 {verdict['cabinet']}：{verdict['status']}")
        out.append("")
        if verdict["status"] == "registered":
            out.append(f"所有合法整理先后的终词同查货架号 **{verdict['registered_shelf']}**，正式登记。")
            out.append("")
        if verdict["status"] == "shelf-conflict":
            out.append("歧义导致两个号码，退回两套从同一起稿到终词的实做步骤：")
            out.append("")
            for index, witness in enumerate(verdict["divergent_paths"], start=1):
                out.append(f"#### 路径 {index}：终词 `{witness['final']}`")
                out.append("")
                for step, edge in enumerate(witness["path"], start=1):
                    out.append(
                        f"{step}. 位置 {edge['position']} 用票 {edge['ticket_id']}"
                        f"（{edge['rule']}）：`{edge['source']}` → `{edge['target']}`"
                    )
                out.append("")
            for conflict in verdict["catalog_conflicts"]:
                out.append(
                    f"- 明知号码冲突：词列 `{conflict['word_seq']}` 同挂 "
                    f"{ '、'.join(conflict['shelf_ids']) }，须单独说明，不得任选盖章。"
                )
            if verdict["catalog_conflicts"]:
                out.append("")
        if verdict["status"] == "unknown-final":
            out.append("存在未登记终词，退库补词；未知终词的到达路径：")
            out.append("")
            for view in verdict["finals"]:
                if view["status"] == "unregistered":
                    out.append(f"- 终词 `{view['final']}`：")
                    for step, edge in enumerate(view["witness"]["path"], start=1):
                        out.append(
                    f"  {step}. 位置 {edge['position']} 用票 {edge['ticket_id']}"
                    f"（{edge['rule']}）：`{edge['source']}` → `{edge['target']}`"
                        )
            out.append("")
    return "\n".join(out)
