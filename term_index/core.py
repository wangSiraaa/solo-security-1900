"""核心重写机制：整词匹配、可达词列图、临界对与合流分析。

整理票是一条长度严格递减的重写规则，因此从固定起稿出发，任何套用序列
都必然终止（总词数单调下降），可达节点有限，可达图是有向无环图。
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

# 词列统一用不可变元组，便于做字典键和集合元素。
WordSeq = Tuple[str, ...]


def words(text: str) -> WordSeq:
    """把空格分隔的一行拆成整词元组。"""
    return tuple(text.split())


def render_words(seq: Sequence[str]) -> str:
    """词列还原成送稿格式：词与词之间一个空格。"""
    return " ".join(seq)


@dataclass(frozen=True)
class Ticket:
    """一条获准的整理票。

    scope 是票的适用范围（版号/行锚），只在同一 scope 的行上生效。
    pattern 与 replacement 两侧都按整词匹配，且 replacement 必须严格更短。
    """

    ticket_id: str
    scope: str
    pattern: WordSeq
    replacement: WordSeq

    def __post_init__(self) -> None:
        if not self.pattern:
            raise ValueError(f"票 {self.ticket_id} 的原词串不能为空")
        if len(self.replacement) >= len(self.pattern):
            raise ValueError(
                f"票 {self.ticket_id} 换后总词数未严格减少："
                f"{len(self.pattern)} -> {len(self.replacement)}"
            )

    @property
    def rule_text(self) -> str:
        return f"{render_words(self.pattern)}→{render_words(self.replacement)}"


@dataclass(frozen=True)
class Redex:
    """一个现有位置上的可套用机会（可重合的位置分别保留）。"""

    ticket_id: str
    start: int  # pattern 在当前词列中的起始词位
    end: int  # 排他词位，end - start == len(pattern)


def enumerate_redexes(seq: WordSeq, tickets: Iterable[Ticket]) -> List[Redex]:
    """列出 seq 上所有整词匹配的现有位置；同一票可在多个位置分别成立。"""
    redexes: List[Redex] = []
    for ticket in tickets:
        plen = len(ticket.pattern)
        for start in range(0, len(seq) - plen + 1):
            if seq[start : start + plen] == ticket.pattern:
                redexes.append(Redex(ticket.ticket_id, start, start + plen))
    redexes.sort(key=lambda r: (r.start, r.ticket_id))
    return redexes


def apply_ticket(seq: WordSeq, ticket: Ticket, redex: Redex) -> WordSeq:
    """在 redex 指定的位置替换一次；位置与票必须对得上。"""
    if redex.ticket_id != ticket.ticket_id:
        raise ValueError("redex 与票号不一致")
    if seq[redex.start : redex.end] != ticket.pattern:
        raise ValueError("redex 位置上的词与票的原词串不匹配")
    return seq[: redex.start] + ticket.replacement + seq[redex.end :]


@dataclass
class GraphEdge:
    """一条实做步骤：从 source 在 position 处用 ticket 一步换到 target。"""

    source: WordSeq
    target: WordSeq
    ticket_id: str
    rule_text: str
    position: int

    def to_dict(self) -> Dict[str, object]:
        return {
            "source": render_words(self.source),
            "target": render_words(self.target),
            "ticket_id": self.ticket_id,
            "rule": self.rule_text,
            "position": self.position,
        }


@dataclass
class ReachabilityGraph:
    """从同一起稿长出的可达词列图。

    nodes：全部可达词列（含起稿）。
    edges：每个现有位置一条边；有重叠的替换即使目标相同也分别列出。
    finals：没有出边的终词。
    witness_path：每个可达词列保留的一条从起稿而来的合法路径。
    """

    scope: str
    root: WordSeq
    nodes: List[WordSeq]
    edges: List[GraphEdge]
    finals: List[WordSeq]
    witness_path: Dict[WordSeq, List[GraphEdge]]
    tickets_by_id: Dict[str, Ticket] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, object]:
        return {
            "scope": self.scope,
            "root": render_words(self.root),
            "nodes": [render_words(n) for n in self.nodes],
            "edges": [e.to_dict() for e in self.edges],
            "finals": [render_words(n) for n in self.finals],
            "witness_paths": {
                render_words(node): [e.to_dict() for e in path]
                for node, path in self.witness_path.items()
            },
        }


def build_reachability_graph(
    scope: str, root: WordSeq, tickets: Sequence[Ticket]
) -> ReachabilityGraph:
    """广度展开全部合法整理先后，构造可达词列图。

    广度展开天然合并可交换的重复次序：同一目标词列只登记一次，
    但每条来源边（包括有重叠的替换）分别保留，符合“有重叠的替换仍要分别追”。
    """
    by_id: Dict[str, Ticket] = {}
    for ticket in tickets:
        if ticket.scope != scope:
            raise ValueError(f"票 {ticket.ticket_id} 不属于 {scope}，不能在本行使用")
        if ticket.ticket_id in by_id:
            raise ValueError(f"票号重复：{ticket.ticket_id}")
        by_id[ticket.ticket_id] = ticket

    nodes: List[WordSeq] = [root]
    seen = {root}
    edges: List[GraphEdge] = []
    witness: Dict[WordSeq, List[GraphEdge]] = {root: []}

    queue = [root]
    head = 0
    while head < len(queue):
        current = queue[head]
        head += 1
        for redex in enumerate_redexes(current, tickets):
            ticket = by_id[redex.ticket_id]
            nxt = apply_ticket(current, ticket, redex)
            edge = GraphEdge(
                source=current,
                target=nxt,
                ticket_id=ticket.ticket_id,
                rule_text=ticket.rule_text,
                position=redex.start,
            )
            edges.append(edge)
            if nxt not in seen:
                seen.add(nxt)
                nodes.append(nxt)
                queue.append(nxt)
                # 首次到达的边就是保留的一条合法路径。
                witness[nxt] = witness[current] + [edge]

    finals = [n for n in nodes if not any(e.source == n for e in edges)]
    finals.sort(key=render_words)
    return ReachabilityGraph(
        scope=scope,
        root=root,
        nodes=nodes,
        edges=edges,
        finals=finals,
        witness_path=witness,
        tickets_by_id=by_id,
    )


def graph_fingerprint(graph: ReachabilityGraph) -> str:
    """图指纹：同一送稿（起稿＋签票）在任何目录柜重算都应得到同一值。"""
    payload = [
        f"scope={graph.scope}",
        f"root={render_words(graph.root)}",
        "tickets="
        + ",".join(
            f"{tid}:{t.rule_text}"
            for tid, t in sorted(graph.tickets_by_id.items())
        ),
        "nodes=" + ",".join(render_words(n) for n in graph.nodes),
        "edges="
        + ",".join(
            f"{render_words(e.source)}|{e.ticket_id}@{e.position}|{render_words(e.target)}"
            for e in sorted(
                graph.edges,
                key=lambda e: (render_words(e.source), e.position, e.ticket_id),
            )
        ),
    ]
    return hashlib.sha256("\n".join(payload).encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------
# 临界对分析：同一词列上两个现有位置先选哪一个的分歧。
# ---------------------------------------------------------------------------


@dataclass
class PairAnalysis:
    """一对可套用位置的局部汇合情况。"""

    node: WordSeq
    first: Redex
    second: Redex
    disjoint: bool
    target_a: WordSeq
    target_b: WordSeq
    joinable: bool  # 两侧能否再缩到同一个词列（局部汇合）
    join_word: Optional[WordSeq]
    note: str

    def to_dict(self) -> Dict[str, object]:
        return {
            "node": render_words(self.node),
            "first_ticket": self.first.ticket_id,
            "first_position": self.first.start,
            "second_ticket": self.second.ticket_id,
            "second_position": self.second.start,
            "disjoint": self.disjoint,
            "target_a": render_words(self.target_a),
            "target_b": render_words(self.target_b),
            "joinable": self.joinable,
            "join_word": None if self.join_word is None else render_words(self.join_word),
            "note": self.note,
        }


def _shift_redex(redex: Redex, applied: Redex, ticket: Ticket) -> Optional[Redex]:
    """把 applied 位置先换掉后，推算 redex 在新词列上的位置。

    两个位置互不相交时才能平移；有重叠时另一票的匹配一般已被破坏，
    调用方应直接按重叠临界对处理，不做平移。
    """
    if redex.end <= applied.start:
        # redex 完全在被换片段左侧，位置不变。
        return redex
    if redex.start >= applied.end:
        # 完全在右侧，按长度差左移。
        delta = len(ticket.replacement) - (applied.end - applied.start)
        return Redex(redex.ticket_id, redex.start + delta, redex.end + delta)
    return None


def _find_join(
    graph: ReachabilityGraph, target_a: WordSeq, target_b: WordSeq
) -> Tuple[bool, Optional[WordSeq]]:
    """在已建好的可达图里找 target_a、target_b 的共同后代（含自身）。"""
    descendants: Dict[WordSeq, bool] = {}

    def collect(node: WordSeq) -> None:
        if node in descendants:
            return
        descendants[node] = True
        for edge in graph.edges:
            if edge.source == node:
                collect(edge.target)

    collect(target_a)
    if target_b in descendants:
        return True, target_b
    for edge in graph.edges:
        if edge.source == target_b and edge.target in descendants:
            return True, edge.target
    # 完整扫一遍 target_b 的后代，避免漏掉多步汇合。
    b_desc: Dict[WordSeq, bool] = {}

    def collect_b(node: WordSeq) -> None:
        if node in b_desc:
            return
        b_desc[node] = True
        for edge in graph.edges:
            if edge.source == node:
                collect_b(edge.target)

    collect_b(target_b)
    common = descendants.keys() & b_desc.keys()
    if common:
        return True, sorted(common, key=render_words)[0]
    return False, None


def analyze_pairs(graph: ReachabilityGraph) -> List[PairAnalysis]:
    """逐节点检查两个现有位置的先后分歧，标出可合并次序与重叠临界对。

    - 互不相交且两侧可汇合：交换两步不会漏掉终词，重复次序可合并。
    - 互不相交但不能汇合：仍然是实质分歧（本规则集长度递减时通常意味着
      后续还有重叠票在分叉后起作用），不能合并。
    - 有重叠：临界对，两条一步边分别追，是否汇合以图上实查为准。
    """
    results: List[PairAnalysis] = []
    for node in graph.nodes:
        redexes = enumerate_redexes(node, list(graph.tickets_by_id.values()))
        for i in range(len(redexes)):
            for j in range(i + 1, len(redexes)):
                first, second = redexes[i], redexes[j]
                disjoint = first.end <= second.start or second.end <= first.start
                ticket_a = graph.tickets_by_id[first.ticket_id]
                ticket_b = graph.tickets_by_id[second.ticket_id]
                target_a = apply_ticket(node, ticket_a, first)
                target_b = apply_ticket(node, ticket_b, second)

                if disjoint:
                    shifted = _shift_redex(second, first, ticket_a)
                    if shifted is not None:
                        # 先 a 后 b 应与先 b 后 a 落到同一词列。
                        joined_ab = apply_ticket(target_a, ticket_b, shifted)
                        shifted_b = _shift_redex(first, second, ticket_b)
                        joined_ba = apply_ticket(target_b, ticket_a, shifted_b)
                        joinable = joined_ab == joined_ba
                        join_word = joined_ab if joinable else None
                        note = (
                            "互不相交，交换次序不漏终词，重复次序合并"
                            if joinable
                            else "互不相交但后续分歧，次序不得合并"
                        )
                    else:  # 理论上不会进入：disjoint 时平移必成功
                        joinable, join_word = _find_join(graph, target_a, target_b)
                        note = "互不相交，按共同后代实查"
                else:
                    joinable, join_word = _find_join(graph, target_a, target_b)
                    note = (
                        "重叠临界对，两条替换分别追；两侧可汇合"
                        if joinable
                        else "重叠临界对，两条替换分别追；两侧不可汇合，可通向异号终稿"
                    )
                results.append(
                    PairAnalysis(
                        node=node,
                        first=first,
                        second=second,
                        disjoint=disjoint,
                        target_a=target_a,
                        target_b=target_b,
                        joinable=joinable,
                        join_word=join_word,
                        note=note,
                    )
                )
    results.sort(
        key=lambda p: (
            render_words(p.node),
            p.first.start,
            p.second.start,
            p.first.ticket_id,
        )
    )
    return results


@dataclass
class ConfluenceReport:
    """一行已签稿的合流结论（与具体目录柜无关，只看送稿本身）。"""

    scope: str
    root: WordSeq
    final_count: int
    finals: List[WordSeq]
    locally_confluent: bool
    critical_pairs: List[PairAnalysis]
    disjoint_commuting: List[PairAnalysis]

    def to_dict(self) -> Dict[str, object]:
        return {
            "scope": self.scope,
            "root": render_words(self.root),
            "final_count": self.final_count,
            "finals": [render_words(f) for f in self.finals],
            "locally_confluent": self.locally_confluent,
            "critical_pairs": [p.to_dict() for p in self.critical_pairs],
            "disjoint_commuting": [p.to_dict() for p in self.disjoint_commuting],
        }


def confluence_report(graph: ReachabilityGraph) -> ConfluenceReport:
    """合流报告。

    规则长度严格递减 => 重写必然终止。按 Newman 引理，终止系统上局部合流
    （所有临界对都能汇合）即全局合流，所有合法先后落到唯一终词。
    互不相交的位置天然可交换，不算需要裁定的临界对。
    """
    pairs = analyze_pairs(graph)
    critical = [p for p in pairs if not p.disjoint]
    commuting = [p for p in pairs if p.disjoint and p.joinable]
    locally_confluent = all(p.joinable for p in critical)
    # 终词唯一是全局合流的直接实查证据，与引理结论互相印证。
    if locally_confluent and len(graph.finals) != 1:
        locally_confluent = False
    return ConfluenceReport(
        scope=graph.scope,
        root=graph.root,
        final_count=len(graph.finals),
        finals=list(graph.finals),
        locally_confluent=locally_confluent,
        critical_pairs=critical,
        disjoint_commuting=commuting,
    )
