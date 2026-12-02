"""术语索引整理票系统：可达词列图、目录柜裁定与可复验底单。

领域名词：

- 词列（word sequence）：一行解说拆成的整词元组，例如 ``("古", "桥", "北")``。
- 整理票（ticket）：在某一版的某一行上，把连续一串原词（pattern）整词匹配后
  换成一串较短词（replacement），换后总词数严格减少。
- 可达词列图（reachability graph）：从起稿词列出发，逐次套用有效整理票得到的
  有向无环图；没有出边的节点即终词。
- 目录柜（cabinet）：给完整词列登记货架号的单位；终稿之间可以共用一个号，
  未登记的词列不能盖章。
"""
from __future__ import annotations

from .core import (
    Redex,
    Ticket,
    apply_ticket,
    build_reachability_graph,
    enumerate_redexes,
    graph_fingerprint,
    analyze_pairs,
    confluence_report,
    words,
    render_words,
)
from .delivery import DeliveryBundle, DeliveryTicket, effective_tickets, missing_sealed
from .cabinet import Cabinet, CatalogEntry, adjudicate_graph, can_reach
from .demo import run_demo

__all__ = [
    "Redex",
    "Ticket",
    "DeliveryTicket",
    "DeliveryBundle",
    "Cabinet",
    "CatalogEntry",
    "apply_ticket",
    "build_reachability_graph",
    "enumerate_redexes",
    "graph_fingerprint",
    "analyze_pairs",
    "confluence_report",
    "effective_tickets",
    "missing_sealed",
    "adjudicate_graph",
    "can_reach",
    "words",
    "render_words",
    "run_demo",
]
