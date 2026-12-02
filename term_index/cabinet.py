"""目录柜：货架号登记、逐案受理与按旧目录复查。

受理规则（题面）：

- 目录柜只给完整词列登记号；几种终稿可以共用同一个号；未知词列不能盖章。
- 一行已签稿，每种合法整理先后的终词都在柜里且查到同一个货架号，才正式登记。
- 若歧义导致两个号码，退回两套从同一起稿到终词的实做步骤。
- 有未登记的终词就退库补词。
- 明知存在号码冲突（同一词列被登记成两个号）须单独说明，不得任选一个盖下。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from .core import (
    ReachabilityGraph,
    WordSeq,
    graph_fingerprint,
    render_words,
)


@dataclass
class CatalogEntry:
    """一个完整词列在本柜的登记。同一词列允许历史上出现多个号（冲突要报出）。"""

    word_seq: WordSeq
    shelf_ids: List[str] = field(default_factory=list)
    note: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "word_seq": render_words(self.word_seq),
            "shelf_ids": list(self.shelf_ids),
            "note": self.note,
        }


class Cabinet:
    """一座目录柜；历史快照让邻馆能用旧凭条复核当时的货架号。

    现行目录（_catalog）与历史留痕（_history）分开：改号时旧号进历史、
    不留在现行目录里，避免把“曾经立过的号”误判成当前号码冲突。
    """

    def __init__(self, name: str) -> None:
        self.name = name
        self._catalog: Dict[WordSeq, CatalogEntry] = {}
        # 每次登记/改号都留痕：(kind, as_of, 词列, 号, 说明)，kind 为 register/retire。
        self._history: List[tuple] = []

    # -- 登记 -------------------------------------------------------------

    def register(
        self, word_seq: WordSeq, shelf_id: str, *, as_of: str = "now", note: Optional[str] = None
    ) -> None:
        """在现行目录登记货架号，并留一道历史痕。"""
        entry = self._catalog.setdefault(word_seq, CatalogEntry(word_seq))
        if shelf_id not in entry.shelf_ids:
            entry.shelf_ids.append(shelf_id)
        if note is not None:
            entry.note = note
        self._history.append(("register", as_of, render_words(word_seq), shelf_id, note))

    def retire(
        self, word_seq: WordSeq, shelf_id: str, *, as_of: str, note: Optional[str] = None
    ) -> None:
        """改号：把旧号从现行目录撤下，只在历史留痕中保留，供旧凭条复核。"""
        entry = self._catalog.get(word_seq)
        if entry is not None and shelf_id in entry.shelf_ids:
            entry.shelf_ids.remove(shelf_id)
            if not entry.shelf_ids:
                del self._catalog[word_seq]
        self._history.append(
            ("retire", as_of, render_words(word_seq), shelf_id, note or "改号撤架")
        )

    def known_conflicts(self) -> List[CatalogEntry]:
        """明知存在的号码冲突：同一词列挂了两个及以上货架号。"""
        return [entry for entry in self._catalog.values() if len(entry.shelf_ids) > 1]

    def lookup(self, word_seq: WordSeq) -> Optional[CatalogEntry]:
        return self._catalog.get(word_seq)

    def has_word_seq(self, word_seq: WordSeq) -> bool:
        return word_seq in self._catalog

    # -- 逐案受理 ----------------------------------------------------------

    def can_reach(self, graph: ReachabilityGraph, target: WordSeq) -> bool:
        """本柜直接查这次送稿能否到达指定词列（不依赖别的柜的结论）。"""
        return target in graph.witness_path

    def historical_shelf(
        self, word_seq: WordSeq, as_of: str
    ) -> Optional[List[str]]:
        """按旧目录复查：截至 as_of 时该词列立过（register）的货架号。

        撤架事件不抹掉更早的留痕——旧凭条问的是“当时挂过哪个号”。
        """
        key = render_words(word_seq)
        shelves = [
            shelf
            for kind, stamp, seq_key, shelf, _ in self._history
            if kind == "register" and stamp <= as_of and seq_key == key
        ]
        # 去重保序。
        seen: Dict[str, None] = {}
        for shelf in shelves:
            seen.setdefault(shelf, None)
        return list(seen.keys()) or None

    def history_to_dict(self) -> List[dict]:
        return [
            {"kind": kind, "as_of": stamp, "word_seq": seq_key, "shelf_id": shelf, "note": note}
            for kind, stamp, seq_key, shelf, note in self._history
        ]

    def catalog_to_dict(self) -> List[dict]:
        return [entry.to_dict() for entry in sorted(self._catalog.values(), key=lambda e: render_words(e.word_seq))]


def can_reach(cabinet: Cabinet, graph: ReachabilityGraph, target: WordSeq) -> bool:
    """模块级便捷封装：送稿席问柜“这次可否到达该词列”。"""
    return cabinet.can_reach(graph, target)


def _witness(graph: ReachabilityGraph, final: WordSeq) -> dict:
    """为一个终词取一套从同一起稿到终词的实做步骤。"""
    return {
        "final": render_words(final),
        "path": [edge.to_dict() for edge in graph.witness_path[final]],
    }


def adjudicate_graph(cabinet: Cabinet, graph: ReachabilityGraph) -> dict:
    """按本柜目录裁定一行已签稿，产出可复验的受理结论。

    结论状态：
    - registered：所有终词同号，正式登记该货架号。
    - shelf-conflict：终词（或目录本身）指向两个及以上号码，附两套实做步骤。
    - unknown-final：存在未登记终词，退库补词，附每个未知终词的路径。
    """
    finals = graph.finals
    final_views: List[dict] = []
    shelves_seen: Dict[str, None] = {}
    unknown_finals: List[WordSeq] = []
    conflict_finals: List[WordSeq] = []

    for final in finals:
        entry = cabinet.lookup(final)
        view: dict = {"final": render_words(final), "witness": _witness(graph, final)}
        if entry is None:
            view["status"] = "unregistered"
            unknown_finals.append(final)
        else:
            view["status"] = "registered"
            view["shelf_ids"] = list(entry.shelf_ids)
            for shelf in entry.shelf_ids:
                shelves_seen.setdefault(shelf, None)
            if len(entry.shelf_ids) > 1:
                conflict_finals.append(final)
        final_views.append(view)

    # 目录柜自身明知的号码冲突也要单独说明，即使冲突词列这次不是终词。
    catalog_conflicts = [
        entry.to_dict() for entry in cabinet.known_conflicts()
    ]

    if unknown_finals:
        status = "unknown-final"
    elif conflict_finals or len(shelves_seen) > 1:
        status = "shelf-conflict"
    else:
        status = "registered"

    # 歧义导致两个号码：带回两套从同一起稿到终词的实做步骤。
    divergent_paths: List[dict] = []
    if status == "shelf-conflict":
        for view in final_views:
            if view["status"] == "registered":
                divergent_paths.append(view["witness"])

    return {
        "cabinet": cabinet.name,
        "scope": graph.scope,
        "fingerprint": graph_fingerprint(graph),
        "status": status,
        "registered_shelf": next(iter(shelves_seen), None) if status == "registered" else None,
        "shelf_ids_seen": list(shelves_seen.keys()),
        "finals": final_views,
        "unknown_finals": [render_words(f) for f in unknown_finals],
        "divergent_paths": divergent_paths,
        "catalog_conflicts": catalog_conflicts,
    }
