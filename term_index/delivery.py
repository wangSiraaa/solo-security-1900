"""送稿席：内外稿交付、封存票页与有效签票的筛定。

信任规则（题面）：

- 仅存内页的批条不得作公开用词许可：visibility="internal" 的票一律不进有效集。
- 普通原文交稿照用：公开且未撤回的票正常生效。
- 原有撤回照用：已撤回的票维持撤回，不复活。
- 封存票缺页：封存目录点了名、交付里却没有票页的，逐条列明，不能凭目录补造。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from .core import Ticket, WordSeq, render_words, words


@dataclass(frozen=True)
class DeliveryTicket:
    """一张实际送达的整理票及其交付状态。"""

    ticket_id: str
    scope: str
    pattern: WordSeq
    replacement: WordSeq
    visibility: str = "public"  # public（可作公开用词许可）| internal（仅内页）
    status: str = "active"  # active | withdrawn（原有撤回照用，维持撤回）
    source: str = "original"  # original（普通原文交稿）| added（后补有限新票）

    def is_effective(self) -> bool:
        return self.visibility == "public" and self.status == "active"

    def rule_text(self) -> str:
        return f"{render_words(self.pattern)}→{render_words(self.replacement)}"

    def to_ticket(self) -> Ticket:
        return Ticket(
            ticket_id=self.ticket_id,
            scope=self.scope,
            pattern=self.pattern,
            replacement=self.replacement,
        )

    def to_dict(self) -> dict:
        return {
            "ticket_id": self.ticket_id,
            "scope": self.scope,
            "rule": f"{render_words(self.pattern)}→{render_words(self.replacement)}",
            "visibility": self.visibility,
            "status": self.status,
            "source": self.source,
            "effective": self.is_effective(),
        }


@dataclass
class DeliveryBundle:
    """一次真正送达的交付：固定版号、句锚、起稿词列与随附票页。"""

    bundle_id: str
    edition: str
    anchor: str
    root_text: str
    tickets: List[DeliveryTicket] = field(default_factory=list)
    sealed_manifest: List[str] = field(default_factory=list)
    remark: Optional[str] = None

    @property
    def scope(self) -> str:
        return f"{self.edition}/{self.anchor}"

    @property
    def root(self) -> WordSeq:
        return words(self.root_text)

    def add_ticket(self, ticket: DeliveryTicket) -> None:
        if ticket.scope != self.scope:
            raise ValueError(
                f"票 {ticket.ticket_id} 的 scope {ticket.scope} 与本交付 {self.scope} 不符"
            )
        self.tickets.append(ticket)

    def missing_sealed_pages(self) -> List[str]:
        """封存目录点名但票页未到的票号（封存票缺页）。"""
        present = {t.ticket_id for t in self.tickets}
        return [tid for tid in self.sealed_manifest if tid not in present]

    def exclusion_notes(self) -> List[str]:
        """逐条说明为什么某些送达票不能进有效集，保证可复验。"""
        notes: List[str] = []
        for ticket in self.tickets:
            if ticket.visibility == "internal":
                notes.append(
                    f"票 {ticket.ticket_id}（{ticket.rule_text()}）仅存内页，"
                    "不得作公开用词许可，剔除"
                )
            elif ticket.status == "withdrawn":
                notes.append(
                    f"票 {ticket.ticket_id}（{ticket.rule_text()}）原有撤回照用，维持撤回，剔除"
                )
        for missing in self.missing_sealed_pages():
            notes.append(f"封存票 {missing} 缺页：封存目录有名，交付无票页，不得凭目录补造")
        return notes

    def rule_text(self, ticket: DeliveryTicket) -> str:
        return f"{render_words(ticket.pattern)}→{render_words(ticket.replacement)}"

    def to_dict(self) -> dict:
        return {
            "bundle_id": self.bundle_id,
            "edition": self.edition,
            "anchor": self.anchor,
            "scope": self.scope,
            "root": self.root_text,
            "sealed_manifest": list(self.sealed_manifest),
            "tickets": [t.to_dict() for t in self.tickets],
            "missing_sealed_pages": self.missing_sealed_pages(),
            "exclusion_notes": self.exclusion_notes(),
            "remark": self.remark,
        }


def effective_tickets(bundle: DeliveryBundle) -> List[Ticket]:
    """筛出本行真正可签的有效票（公开且未撤回；封存缺页的本来就不在其中）。"""
    return [t.to_ticket() for t in bundle.tickets if t.is_effective()]


def missing_sealed(bundle: DeliveryBundle) -> List[str]:
    """对外暴露的封存缺页清单。"""
    return bundle.missing_sealed_pages()
