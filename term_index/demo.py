"""题面场景的可执行断言与底单产出。

运行：python3 -m term_index demo --root ./term-run
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Dict, List

from .cabinet import Cabinet, adjudicate_graph
from .core import (
    build_reachability_graph,
    confluence_report,
    graph_fingerprint,
    render_words,
    words,
)
from .delivery import DeliveryBundle, DeliveryTicket, effective_tickets
from .report import render_base_sheet


def _ticket(
    ticket_id: str,
    scope: str,
    rule: str,
    *,
    visibility: str = "public",
    status: str = "active",
    source: str = "original",
) -> DeliveryTicket:
    pattern_text, replacement_text = rule.split("→")
    return DeliveryTicket(
        ticket_id=ticket_id,
        scope=scope,
        pattern=words(pattern_text),
        replacement=words(replacement_text),
        visibility=visibility,
        status=status,
        source=source,
    )


def run_demo(root: Path) -> Dict[str, Any]:
    root = Path(root)
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True)
    checks: List[Dict[str, Any]] = []

    def check(name: str, ok: bool, detail: Any = None) -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        if not ok:
            raise AssertionError(name if detail is None else f"{name}: {detail}")

    produced: List[str] = []

    def write_case(
        bundle: DeliveryBundle,
        graph,
        report,
        cabinets: List[Cabinet],
        verdicts: List[dict],
    ) -> None:
        case_dir = root / bundle.bundle_id
        case_dir.mkdir()
        (case_dir / "delivery.json").write_text(
            json.dumps(bundle.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (case_dir / "graph.json").write_text(
            json.dumps(graph.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (case_dir / "confluence.json").write_text(
            json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        cabinet_dump = {
            cabinet.name: {
                "catalog": cabinet.catalog_to_dict(),
                "history": cabinet.history_to_dict(),
            }
            for cabinet in cabinets
        }
        (case_dir / "cabinets.json").write_text(
            json.dumps(cabinet_dump, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (case_dir / "verdicts.json").write_text(
            json.dumps(verdicts, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        sheet = render_base_sheet(bundle, graph, report, verdicts)
        (case_dir / "BASE-SHEET.md").write_text(sheet, encoding="utf-8")
        produced.append(str(case_dir / "BASE-SHEET.md"))

    # ------------------------------------------------------------------
    # 场景一：题面主线。“古 桥 北”两票，先左得“古 北”，先右得“古”。
    # 本馆两词列都查甲架 => 仍签甲；另一座柜把“古 北”编入乙架 => 号歧。
    # 同捆再放内页批条、原有撤回与封存缺页，验证它们都不进有效集。
    # ------------------------------------------------------------------
    scope1 = "v1/L1"
    bundle1 = DeliveryBundle(
        bundle_id="case-1-guqiaobei",
        edition="v1",
        anchor="L1",
        root_text="古 桥 北",
        sealed_manifest=["T-GQ-01", "T-GQ-02", "T-SEALED-MISSING"],
        remark="题面主线：同一行被两种获准的简称缩短",
    )
    bundle1.add_ticket(_ticket("T-GQ-01", scope1, "古 桥→古"))
    bundle1.add_ticket(_ticket("T-GQ-02", scope1, "桥 北→桥"))
    # 仅存内页的批条：不得作公开用词许可（仍须是合法的缩短票，只是不生效）。
    bundle1.add_ticket(
        _ticket("T-INTERNAL-01", scope1, "古 桥 北→北 注", visibility="internal")
    )
    # 原有撤回照用：维持撤回。
    bundle1.add_ticket(_ticket("T-WITHDRAWN-01", scope1, "古 桥 北→古 旧", status="withdrawn"))

    eff1 = effective_tickets(bundle1)
    check("场景一 有效票只有两张公开在签票", [t.ticket_id for t in eff1] == ["T-GQ-01", "T-GQ-02"])
    check(
        "场景一 内页批条与撤回票均被剔除",
        len(bundle1.exclusion_notes()) == 3
        and any("仅存内页" in n for n in bundle1.exclusion_notes())
        and any("撤回" in n for n in bundle1.exclusion_notes()),
    )
    check("场景一 封存票缺页逐条列明", bundle1.missing_sealed_pages() == ["T-SEALED-MISSING"])

    graph1 = build_reachability_graph(scope1, bundle1.root, eff1)
    report1 = confluence_report(graph1)
    check(
        "场景一 终词恰为“古 北”与“古”",
        [render_words(f) for f in graph1.finals] == ["古", "古 北"],
    )
    check("场景一 系统不合流（重叠临界对不可汇合）", report1.locally_confluent is False)
    critical1 = report1.critical_pairs
    check(
        "场景一 临界对在起稿节点、两张票位置重叠且不可汇合",
        len(critical1) == 1
        and critical1[0].disjoint is False
        and critical1[0].joinable is False
        and render_words(critical1[0].target_a) == "古 北"
        and render_words(critical1[0].target_b) == "古 桥",
    )

    # 本柜：两个终词都在甲架。
    cabinet_jia = Cabinet("本馆甲柜")
    cabinet_jia.register(words("古 北"), "甲", as_of="2026-11-01", note="题面指定")
    cabinet_jia.register(words("古"), "甲", as_of="2026-11-01", note="题面指定")
    verdict_jia = adjudicate_graph(cabinet_jia, graph1)
    check("场景一 两终词同甲架，正式登记甲", verdict_jia["status"] == "registered")
    check("场景一 登记号为甲", verdict_jia["registered_shelf"] == "甲")

    # 另一座柜：“古 北”在乙架，“古”在甲架。
    cabinet_other = Cabinet("外地目录柜")
    cabinet_other.register(words("古 北"), "乙", as_of="2026-11-02")
    cabinet_other.register(words("古"), "甲", as_of="2026-11-02")
    verdict_other = adjudicate_graph(cabinet_other, graph1)
    check(
        "场景一 同底单在另一柜出现甲乙两号，不能登记",
        verdict_other["status"] == "shelf-conflict"
        and set(verdict_other["shelf_ids_seen"]) == {"乙", "甲"},
    )
    check(
        "场景一 号歧时带回两套实做步骤",
        len(verdict_other["divergent_paths"]) == 2
        and {w["final"] for w in verdict_other["divergent_paths"]} == {"古", "古 北"},
    )
    fp1 = graph_fingerprint(graph1)
    check(
        "场景一 底单完全相同（同指纹）却有两种结论",
        verdict_jia["fingerprint"] == verdict_other["fingerprint"] == fp1,
    )
    write_case(bundle1, graph1, report1, [cabinet_jia, cabinet_other], [verdict_jia, verdict_other])

    # ------------------------------------------------------------------
    # 场景二：只在送件的有效整理票中加“古 北→北”，而“北”在本柜是乙架。
    # 此时同一座本馆柜对修订交付不能登记（未知终词退库补词）。
    # ------------------------------------------------------------------
    bundle2 = DeliveryBundle(
        bundle_id="case-2-amended-gubei",
        edition="v1.1",
        anchor="L1",
        root_text="古 桥 北",
        remark="送件追加有效票“古 北→北”",
    )
    bundle2.add_ticket(_ticket("T-GQ-01", "v1.1/L1", "古 桥→古"))
    bundle2.add_ticket(_ticket("T-GQ-02", "v1.1/L1", "桥 北→桥"))
    bundle2.add_ticket(
        _ticket("T-NEW-03", "v1.1/L1", "古 北→北", source="added")
    )
    eff2 = effective_tickets(bundle2)
    graph2 = build_reachability_graph("v1.1/L1", bundle2.root, eff2)
    report2 = confluence_report(graph2)
    check(
        "场景二 两个终词：北、古（古 北 已被新票继续缩短，不再是终词）",
        [render_words(f) for f in graph2.finals] == ["北", "古"],
    )
    check("场景二 仍不合流", report2.locally_confluent is False)

    # 本柜沿用场景一的登记：古北=甲、古=甲，没有“北”。
    cabinet_home = Cabinet("本馆甲柜")
    cabinet_home.register(words("古 北"), "甲", as_of="2026-11-01")
    cabinet_home.register(words("古"), "甲", as_of="2026-11-01")
    cabinet_home.register(words("北"), "乙", as_of="2026-11-20", note="题面：北在本柜是乙架")
    verdict2 = adjudicate_graph(cabinet_home, graph2)
    # 题面这句的两种读法都覆盖：若“北”未登记 => 退库补词；若已在乙架 => 号歧。
    # 这里先建一座没有“北”的柜验证退库补词，再用 cabinet_home 验证号歧。
    cabinet_no_b = Cabinet("本馆甲柜-北未立目")
    cabinet_no_b.register(words("古 北"), "甲", as_of="2026-11-01")
    cabinet_no_b.register(words("古"), "甲", as_of="2026-11-01")
    verdict2_unknown = adjudicate_graph(cabinet_no_b, graph2)
    check(
        "场景二 北未立目时退库补词并附到达路径",
        verdict2_unknown["status"] == "unknown-final"
        and verdict2_unknown["unknown_finals"] == ["北"]
        and len(verdict2_unknown["finals"][0]["witness"]["path"]) >= 1,
    )
    check(
        "场景二 北在乙架时同柜出现甲乙号歧，不能登记",
        verdict2["status"] == "shelf-conflict"
        and set(verdict2["shelf_ids_seen"]) == {"甲", "乙"},
    )
    write_case(bundle2, graph2, report2, [cabinet_no_b, cabinet_home], [verdict2_unknown, verdict2])

    # ------------------------------------------------------------------
    # 场景三：很多票互不相交。可交换次序在图上合并为同一节点，终词唯一。
    # ------------------------------------------------------------------
    scope3 = "v2/L7"
    bundle3 = DeliveryBundle(
        bundle_id="case-3-disjoint",
        edition="v2",
        anchor="L7",
        root_text="甲 乙 丙 丁",
        remark="互不相交的两票，交换次序不漏终词",
    )
    bundle3.add_ticket(_ticket("T-D-01", scope3, "甲 乙→甲"))
    bundle3.add_ticket(_ticket("T-D-02", scope3, "丙 丁→丙"))
    graph3 = build_reachability_graph(scope3, bundle3.root, effective_tickets(bundle3))
    report3 = confluence_report(graph3)
    check(
        "场景三 唯一终词“甲 丙”，合流",
        [render_words(f) for f in graph3.finals] == ["甲 丙"]
        and report3.locally_confluent is True,
    )
    check("场景三 无重叠临界对", report3.critical_pairs == [])
    check(
        "场景三 识别出一对可交换次序并合并",
        len(report3.disjoint_commuting) == 1
        and render_words(report3.disjoint_commuting[0].join_word) == "甲 丙",
    )
    cabinet3 = Cabinet("本馆甲柜")
    cabinet3.register(words("甲 丙"), "甲", as_of="2026-11-05")
    verdict3 = adjudicate_graph(cabinet3, graph3)
    check("场景三 合流且已登记 => 签甲", verdict3["status"] == "registered")
    write_case(bundle3, graph3, report3, [cabinet3], [verdict3])

    # ------------------------------------------------------------------
    # 场景四：显眼的重叠处确实通向异号，但临界对本身可汇合（局部合流），
    # 逐案查可以少走重复次序，直接沿保留路径退件。
    # ------------------------------------------------------------------
    scope4 = "v3/L2"
    bundle4 = DeliveryBundle(
        bundle_id="case-4-overlap-joinable",
        edition="v3",
        anchor="L2",
        root_text="a b c",
        remark="重叠临界对可汇合，Newman 引理保证唯一终词",
    )
    bundle4.add_ticket(_ticket("T-O-01", scope4, "a b→a"))
    bundle4.add_ticket(_ticket("T-O-02", scope4, "b c→b"))
    bundle4.add_ticket(_ticket("T-O-03", scope4, "a c→a"))
    graph4 = build_reachability_graph(scope4, bundle4.root, effective_tickets(bundle4))
    report4 = confluence_report(graph4)
    check(
        "场景四 唯一终词 a，重叠临界对可汇合",
        [render_words(f) for f in graph4.finals] == ["a"]
        and report4.locally_confluent is True
        and len(report4.critical_pairs) == 1
        and report4.critical_pairs[0].joinable is True,
    )
    cabinet4 = Cabinet("本馆甲柜")
    cabinet4.register(words("a"), "甲", as_of="2026-11-06")
    verdict4 = adjudicate_graph(cabinet4, graph4)
    check("场景四 合流登记甲", verdict4["status"] == "registered")
    write_case(bundle4, graph4, report4, [cabinet4], [verdict4])

    # ------------------------------------------------------------------
    # 场景五：明知存在号码冲突须各自说明；邻馆带有限新票与外地目录办一例，
    # 既能追到当前正文，也能用旧凭条复核当时的货架号。
    # ------------------------------------------------------------------
    scope5 = "v4/L3"
    bundle5 = DeliveryBundle(
        bundle_id="case-5-neighbor-history",
        edition="v4",
        anchor="L3",
        root_text="x y z",
        remark="邻馆自带有限新票；目录含历史改号与明知冲突",
    )
    bundle5.add_ticket(_ticket("T-N-01", scope5, "x y→x"))
    bundle5.add_ticket(_ticket("T-N-02", scope5, "y z→y"))
    bundle5.add_ticket(
        _ticket("T-N-03", scope5, "x z→z", source="added")
    )
    graph5 = build_reachability_graph(scope5, bundle5.root, effective_tickets(bundle5))
    check(
        "场景五 终词为 x 与 z，邻馆新票把 x z 继续追到当前正文 z",
        sorted(render_words(f) for f in graph5.finals) == ["x", "z"],
    )

    cabinet5 = Cabinet("邻馆柜")
    # 旧凭条留痕：z 在十月立在丙架，十一月改号甲架，丙架从现行目录撤下只存历史。
    cabinet5.register(words("z"), "丙", as_of="2026-10-01", note="旧目录")
    cabinet5.retire(words("z"), "丙", as_of="2026-11-09", note="改号撤架")
    cabinet5.register(words("z"), "甲", as_of="2026-11-10", note="现行架位")
    # 另一终词 x 现行在丁架。
    cabinet5.register(words("x"), "丁", as_of="2026-10-01", note="现行架位")
    # 明知冲突：同一词列 w 被两个号登记。
    cabinet5.register(words("w"), "戊", as_of="2026-11-11")
    cabinet5.register(words("w"), "己", as_of="2026-11-12", note="重复立目，冲突")
    verdict5 = adjudicate_graph(cabinet5, graph5)
    check(
        "场景五 终词异号不能登记（z 在甲架，x 在丁架）",
        verdict5["status"] == "shelf-conflict"
        and set(verdict5["shelf_ids_seen"]) == {"甲", "丁"},
    )
    check(
        "场景五 明知号码冲突单独说明",
        len(verdict5["catalog_conflicts"]) == 1
        and verdict5["catalog_conflicts"][0]["word_seq"] == "w"
        and verdict5["catalog_conflicts"][0]["shelf_ids"] == ["戊", "己"],
    )
    old_z = cabinet5.historical_shelf(words("z"), "2026-10-15")
    now_z = cabinet5.historical_shelf(words("z"), "2026-12-01")
    check(
        "场景五 旧凭条复核：十月只见丙架，年底可见丙甲两次留痕",
        old_z == ["丙"] and now_z == ["丙", "甲"],
    )
    report5 = confluence_report(graph5)
    write_case(bundle5, graph5, report5, [cabinet5], [verdict5])

    # 可达图复用：邻馆按同一起稿与签票重算，指纹必须一致，底单可跨柜复用。
    rebuilt = build_reachability_graph(scope5, bundle5.root, effective_tickets(bundle5))
    check("场景五 送稿席图可复用：重算指纹一致", graph_fingerprint(rebuilt) == graph_fingerprint(graph5))

    summary = {
        "ok": all(item["ok"] for item in checks),
        "check_count": len(checks),
        "checks": checks,
        "base_sheets": produced,
    }
    (root / "DEMO-SUMMARY.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    index_lines = [
        "# 术语索引底单总目",
        "",
        "| 案例 | 版号/句锚 | 起稿 | 终词数 | 局部合流 | 底单 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for bundle, graph, report in [
        (bundle1, graph1, report1),
        (bundle2, graph2, report2),
        (bundle3, graph3, report3),
        (bundle4, graph4, report4),
        (bundle5, graph5, report5),
    ]:
        index_lines.append(
            f"| {bundle.bundle_id} | {bundle.scope} | `{bundle.root_text}` | "
            f"{len(graph.finals)} | {'是' if report.locally_confluent else '否'} | "
            f"{bundle.bundle_id}/BASE-SHEET.md |"
        )
    (root / "INDEX.md").write_text("\n".join(index_lines), encoding="utf-8")
    return summary
