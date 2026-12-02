"""命令行入口：demo、build-graph、adjudicate、recheck。

JSON 送稿格式见 term-run/*/delivery.json；目录柜 JSON 格式见 cabinets.json。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List

from .cabinet import Cabinet, adjudicate_graph
from .core import build_reachability_graph, confluence_report, graph_fingerprint, render_words, words
from .delivery import DeliveryBundle, DeliveryTicket, effective_tickets
from .demo import run_demo
from .report import render_base_sheet


def _load_bundle(path: Path) -> DeliveryBundle:
    data = json.loads(path.read_text(encoding="utf-8"))
    bundle = DeliveryBundle(
        bundle_id=data["bundle_id"],
        edition=data["edition"],
        anchor=data["anchor"],
        root_text=data["root"],
        sealed_manifest=data.get("sealed_manifest", []),
        remark=data.get("remark"),
    )
    for item in data.get("tickets", []):
        pattern_text, replacement_text = item["rule"].split("→")
        bundle.add_ticket(
            DeliveryTicket(
                ticket_id=item["ticket_id"],
                scope=bundle.scope,
                pattern=words(pattern_text),
                replacement=words(replacement_text),
                visibility=item.get("visibility", "public"),
                status=item.get("status", "active"),
                source=item.get("source", "original"),
            )
        )
    return bundle


def _load_cabinet(path: Path, name: str) -> Cabinet:
    data = json.loads(path.read_text(encoding="utf-8"))
    section = data[name] if name in data else data
    history = section.get("history", [])
    if history:
        # 有历史留痕时按时间如实回放（含撤架），重建出的现行目录才与原柜一致。
        cabinet = Cabinet(name)
        for event in sorted(history, key=lambda e: (e["as_of"], 0 if e["kind"] == "register" else 1)):
            if event["kind"] == "retire":
                cabinet.retire(
                    words(event["word_seq"]),
                    event["shelf_id"],
                    as_of=event["as_of"],
                    note=event.get("note"),
                )
            else:
                cabinet.register(
                    words(event["word_seq"]),
                    event["shelf_id"],
                    as_of=event["as_of"],
                    note=event.get("note"),
                )
        return cabinet
    # 没有历史时退回静态现行目录。
    cabinet = Cabinet(name)
    for entry in section["catalog"]:
        for shelf in entry["shelf_ids"]:
            cabinet.register(words(entry["word_seq"]), shelf, note=entry.get("note"))
    return cabinet


def _cmd_demo(args: argparse.Namespace) -> int:
    summary = run_demo(Path(args.root))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["ok"] else 1


def _cmd_build_graph(args: argparse.Namespace) -> int:
    bundle = _load_bundle(Path(args.bundle))
    graph = build_reachability_graph(bundle.scope, bundle.root, effective_tickets(bundle))
    report = confluence_report(graph)
    payload = {
        "fingerprint": graph_fingerprint(graph),
        "exclusion_notes": bundle.exclusion_notes(),
        "graph": graph.to_dict(),
        "confluence": report.to_dict(),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _cmd_adjudicate(args: argparse.Namespace) -> int:
    bundle = _load_bundle(Path(args.bundle))
    graph = build_reachability_graph(bundle.scope, bundle.root, effective_tickets(bundle))
    cabinet = _load_cabinet(Path(args.cabinets), args.cabinet)
    verdict = adjudicate_graph(cabinet, graph)
    if args.sheet:
        report = confluence_report(graph)
        Path(args.sheet).write_text(
            render_base_sheet(bundle, graph, report, [verdict]), encoding="utf-8"
        )
    print(json.dumps(verdict, ensure_ascii=False, indent=2))
    return 0 if verdict["status"] == "registered" else 2


def _cmd_recheck(args: argparse.Namespace) -> int:
    cabinet = _load_cabinet(Path(args.cabinets), args.cabinet)
    shelves = cabinet.historical_shelf(words(args.word_seq), args.as_of)
    print(
        json.dumps(
            {
                "cabinet": args.cabinet,
                "word_seq": args.word_seq,
                "as_of": args.as_of,
                "historical_shelf": shelves,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if shelves is not None else 3


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="term_index", description="术语索引整理票与目录柜裁定")
    sub = parser.add_subparsers(dest="command", required=True)

    p_demo = sub.add_parser("demo", help="运行题面全部内置场景")
    p_demo.add_argument("--root", required=True)
    p_demo.set_defaults(func=_cmd_demo)

    p_graph = sub.add_parser("build-graph", help="按送稿 JSON 建可达词列图与合流报告")
    p_graph.add_argument("--bundle", required=True)
    p_graph.set_defaults(func=_cmd_build_graph)

    p_adj = sub.add_parser("adjudicate", help="目录柜逐案受理一行已签稿")
    p_adj.add_argument("--bundle", required=True)
    p_adj.add_argument("--cabinets", required=True)
    p_adj.add_argument("--cabinet", required=True)
    p_adj.add_argument("--sheet", help="可选：同时写出 Markdown 底单")
    p_adj.set_defaults(func=_cmd_adjudicate)

    p_re = sub.add_parser("recheck", help="按旧目录复核某词列截至某日的货架号")
    p_re.add_argument("--cabinets", required=True)
    p_re.add_argument("--cabinet", required=True)
    p_re.add_argument("--word-seq", required=True)
    p_re.add_argument("--as-of", required=True)
    p_re.set_defaults(func=_cmd_recheck)

    args = parser.parse_args(argv)
    return args.func(args)
