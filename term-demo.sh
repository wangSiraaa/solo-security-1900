#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "== term_index 单元测试 =="
python3 -m unittest tests.test_term_index

echo
echo "== 内置五场景端到端断言与底单产出 =="
python3 -m term_index demo --root /workspace/term-run >/workspace/term-run-cli.json
python3 - <<'PY'
import json
r = json.load(open('/workspace/term-run-cli.json'))
print(f"term_index demo ok={r['ok']} checks={r['check_count']}")
if not r['ok']:
    raise SystemExit(1)
PY

echo
echo "== 独立进程 CLI：逐案受理与旧目录复查 =="
python3 -m term_index adjudicate \
  --bundle /workspace/term-run/case-1-guqiaobei/delivery.json \
  --cabinets /workspace/term-run/case-1-guqiaobei/cabinets.json \
  --cabinet 本馆甲柜 --sheet /workspace/term-run/cli-sheet.md
python3 -m term_index recheck \
  --cabinets /workspace/term-run/case-5-neighbor-history/cabinets.json \
  --cabinet 邻馆柜 --word-seq "z" --as-of 2026-10-15

echo
echo "全部通过。底单见 /workspace/term-run/*/BASE-SHEET.md 与 /workspace/term-run/INDEX.md"
