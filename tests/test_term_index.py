from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from term_index.cabinet import Cabinet, adjudicate_graph
from term_index.core import (
    Ticket,
    apply_ticket,
    build_reachability_graph,
    confluence_report,
    enumerate_redexes,
    graph_fingerprint,
    render_words,
    words,
)
from term_index.delivery import DeliveryBundle, DeliveryTicket, effective_tickets
from term_index.demo import run_demo


def make_ticket(ticket_id: str, scope: str, rule: str, **kwargs) -> Ticket:
    old, new = rule.split("→")
    return Ticket(ticket_id, scope, words(old), words(new), **kwargs)


class CoreRuleTests(unittest.TestCase):
    def test_replacement_must_shorten(self) -> None:
        with self.assertRaises(ValueError):
            make_ticket("T1", "s", "a b→a b")
        with self.assertRaises(ValueError):
            make_ticket("T2", "s", "a→a b")

    def test_whole_word_match_and_repeatable_ticket(self) -> None:
        ticket = make_ticket("T1", "s", "a b→a")
        seq = words("a b a b")
        redexes = enumerate_redexes(seq, [ticket])
        self.assertEqual([(r.start, r.end) for r in redexes], [(0, 2), (2, 4)])
        once = apply_ticket(seq, ticket, redexes[0])
        self.assertEqual(render_words(once), "a a b")
        # 票可反复用：再缩剩余位置。
        redexes2 = enumerate_redexes(once, [ticket])
        self.assertEqual(len(redexes2), 1)
        twice = apply_ticket(once, ticket, redexes2[0])
        self.assertEqual(render_words(twice), "a a")

    def test_guqiaobei_two_finals(self) -> None:
        scope = "v1/L1"
        tickets = [
            make_ticket("T-GQ-01", scope, "古 桥→古"),
            make_ticket("T-GQ-02", scope, "桥 北→桥"),
        ]
        graph = build_reachability_graph(scope, words("古 桥 北"), tickets)
        self.assertEqual(sorted(render_words(f) for f in graph.finals), ["古", "古 北"])
        report = confluence_report(graph)
        self.assertFalse(report.locally_confluent)
        self.assertEqual(len(report.critical_pairs), 1)
        self.assertFalse(report.critical_pairs[0].disjoint)
        # 图是 DAG：边两端词数严格下降。
        for edge in graph.edges:
            self.assertGreater(len(edge.source), len(edge.target))

    def test_disjoint_redexes_commute_and_coalesce(self) -> None:
        scope = "s"
        tickets = [
            make_ticket("T1", scope, "a b→a"),
            make_ticket("T2", scope, "c d→c"),
        ]
        graph = build_reachability_graph(scope, words("a b c d"), tickets)
        self.assertEqual([render_words(f) for f in graph.finals], ["a c"])
        report = confluence_report(graph)
        self.assertTrue(report.locally_confluent)
        self.assertEqual(len(report.disjoint_commuting), 1)
        # 菱形的两个中间态各自保留，但共享同一汇合节点。
        node_texts = {render_words(n) for n in graph.nodes}
        self.assertEqual(node_texts, {"a b c d", "a c d", "a b c", "a c"})

    def test_overlapping_critical_pair_can_join(self) -> None:
        scope = "s"
        tickets = [
            make_ticket("T1", scope, "a b→a"),
            make_ticket("T2", scope, "b c→b"),
            make_ticket("T3", scope, "a c→a"),
        ]
        graph = build_reachability_graph(scope, words("a b c"), tickets)
        report = confluence_report(graph)
        self.assertEqual([render_words(f) for f in graph.finals], ["a"])
        self.assertTrue(report.locally_confluent)
        self.assertTrue(report.critical_pairs[0].joinable)

    def test_fingerprint_stable_across_rebuilds(self) -> None:
        scope = "s"
        tickets = [make_ticket("T1", scope, "a b→a"), make_ticket("T2", scope, "b c→b")]
        g1 = build_reachability_graph(scope, words("a b c"), tickets)
        g2 = build_reachability_graph(scope, words("a b c"), list(tickets))
        self.assertEqual(graph_fingerprint(g1), graph_fingerprint(g2))


class DeliveryTests(unittest.TestCase):
    def _bundle(self) -> DeliveryBundle:
        scope = "v1/L1"
        bundle = DeliveryBundle(
            bundle_id="b",
            edition="v1",
            anchor="L1",
            root_text="古 桥 北",
            sealed_manifest=["T1", "T2", "MISSING"],
        )
        old1, new1 = "古 桥→古".split("→")
        old2, new2 = "桥 北→桥".split("→")
        bundle.add_ticket(DeliveryTicket("T1", scope, words(old1), words(new1)))
        bundle.add_ticket(
            DeliveryTicket("T2", scope, words(old2), words(new2), visibility="internal")
        )
        old3, new3 = "古 桥→旧".split("→")
        bundle.add_ticket(
            DeliveryTicket("T3", scope, words(old3), words(new3), status="withdrawn")
        )
        return bundle

    def test_internal_and_withdrawn_excluded(self) -> None:
        bundle = self._bundle()
        self.assertEqual([t.ticket_id for t in effective_tickets(bundle)], ["T1"])
        notes = bundle.exclusion_notes()
        self.assertTrue(any("仅存内页" in n for n in notes))
        self.assertTrue(any("撤回" in n for n in notes))

    def test_sealed_missing_page_listed(self) -> None:
        bundle = self._bundle()
        self.assertEqual(bundle.missing_sealed_pages(), ["MISSING"])
        self.assertTrue(any("封存票 MISSING 缺页" in n for n in bundle.exclusion_notes()))


class CabinetTests(unittest.TestCase):
    def setUp(self) -> None:
        scope = "v1/L1"
        self.tickets = [
            make_ticket("T-GQ-01", scope, "古 桥→古"),
            make_ticket("T-GQ-02", scope, "桥 北→桥"),
        ]
        self.graph = build_reachability_graph(scope, words("古 桥 北"), self.tickets)

    def test_same_shelf_registers(self) -> None:
        cabinet = Cabinet("甲柜")
        cabinet.register(words("古 北"), "甲")
        cabinet.register(words("古"), "甲")
        verdict = adjudicate_graph(cabinet, self.graph)
        self.assertEqual(verdict["status"], "registered")
        self.assertEqual(verdict["registered_shelf"], "甲")

    def test_divergent_shelves_return_two_paths(self) -> None:
        cabinet = Cabinet("外柜")
        cabinet.register(words("古 北"), "乙")
        cabinet.register(words("古"), "甲")
        verdict = adjudicate_graph(cabinet, self.graph)
        self.assertEqual(verdict["status"], "shelf-conflict")
        self.assertEqual(len(verdict["divergent_paths"]), 2)
        for witness in verdict["divergent_paths"]:
            self.assertTrue(witness["path"])  # 每套都是从起稿到终词的实做步骤

    def test_unknown_final_sent_back_for_words(self) -> None:
        cabinet = Cabinet("甲柜")
        cabinet.register(words("古"), "甲")
        verdict = adjudicate_graph(cabinet, self.graph)
        self.assertEqual(verdict["status"], "unknown-final")
        self.assertEqual(verdict["unknown_finals"], ["古 北"])

    def test_known_catalog_conflict_is_declared(self) -> None:
        cabinet = Cabinet("冲突柜")
        cabinet.register(words("古 北"), "甲")
        cabinet.register(words("古 北"), "乙")
        cabinet.register(words("古"), "甲")
        verdict = adjudicate_graph(cabinet, self.graph)
        self.assertEqual(verdict["status"], "shelf-conflict")
        self.assertEqual(verdict["catalog_conflicts"][0]["shelf_ids"], ["甲", "乙"])

    def test_historical_shelf_recheck(self) -> None:
        cabinet = Cabinet("邻馆")
        cabinet.register(words("古"), "丙", as_of="2026-10-01")
        cabinet.retire(words("古"), "丙", as_of="2026-11-09")
        cabinet.register(words("古"), "甲", as_of="2026-11-10")
        self.assertEqual(cabinet.historical_shelf(words("古"), "2026-10-15"), ["丙"])
        self.assertEqual(
            cabinet.historical_shelf(words("古"), "2026-12-01"), ["丙", "甲"]
        )
        self.assertIsNone(cabinet.historical_shelf(words("不存在"), "2026-12-01"))
        # 撤下的旧号不在现行目录，不会被当成当前号码冲突。
        current = cabinet.lookup(words("古"))
        self.assertEqual(current.shelf_ids, ["甲"])

    def test_can_reach_query(self) -> None:
        cabinet = Cabinet("本柜")
        self.assertTrue(cabinet.can_reach(self.graph, words("古 北")))
        self.assertFalse(cabinet.can_reach(self.graph, words("北")))

    def test_cabinet_round_trip_keeps_retired_shelf_off_current_catalog(self) -> None:
        import json
        from pathlib import Path
        from tempfile import mkdtemp
        from term_index.cli import _load_cabinet

        cabinet = Cabinet("邻馆")
        cabinet.register(words("z"), "丙", as_of="2026-10-01", note="旧目录")
        cabinet.retire(words("z"), "丙", as_of="2026-11-09")
        cabinet.register(words("z"), "甲", as_of="2026-11-10")
        tmp = Path(mkdtemp())
        payload = {"邻馆": {"catalog": cabinet.catalog_to_dict(), "history": cabinet.history_to_dict()}}
        cabinet_file = tmp / "cabinets.json"
        cabinet_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

        rebuilt = _load_cabinet(cabinet_file, "邻馆")
        # 撤下的丙架不得因 JSON 往返重新出现在现行目录。
        self.assertEqual(rebuilt.lookup(words("z")).shelf_ids, ["甲"])
        self.assertEqual(rebuilt.historical_shelf(words("z"), "2026-10-15"), ["丙"])
        self.assertEqual(
            rebuilt.historical_shelf(words("z"), "2026-12-01"), ["丙", "甲"]
        )


class DemoTests(unittest.TestCase):
    def test_demo_all_checks_pass_and_artifacts_exist(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="term-test-"))
        try:
            summary = run_demo(root)
            self.assertTrue(summary["ok"])
            self.assertGreaterEqual(summary["check_count"], 20)
            self.assertTrue((root / "INDEX.md").exists())
            for sheet in summary["base_sheets"]:
                path = Path(sheet)
                self.assertTrue(path.exists())
                text = path.read_text(encoding="utf-8")
                self.assertIn("索引底单", text)
                self.assertIn("可达词列图", text)
            # JSON 产物可复验。
            data = json.loads((root / "case-1-guqiaobei" / "verdicts.json").read_text("utf-8"))
            self.assertEqual(data[0]["status"], "registered")
            self.assertEqual(data[1]["status"], "shelf-conflict")
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
