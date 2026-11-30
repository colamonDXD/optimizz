"""Runs OpTune on all 5 operators and writes results.csv + a markdown table.
Same inputs and machine for every method. Usage:  python benchmarks/run_benchmark.py [--mock]"""
import argparse
import csv
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
ap = argparse.ArgumentParser()
ap.add_argument("--mock", action="store_true")
ap.add_argument("--repeats", type=int, default=1)
args = ap.parse_args()
if args.mock:
    os.environ["OPTUNE_MOCK"] = "1"

from optune import config, pipeline  # noqa: E402
from optune.agnes import AgnesClient  # noqa: E402
from optune.mock import MockTransport  # noqa: E402
from optune.operators import OPERATORS  # noqa: E402

if config.is_dev() and not args.mock:
    print("WARNING:", config.dev_warning())
def row_of(r, op, rep):
    e, m = r.get("evidence", {}), r["metrics"]
    ss = e.get("single_shot", {}).get("speedup") if e else None
    cnt = (r["attempts"][-1]["gate"].get("counts") or {}) if r["attempts"] else {}
    fmt = lambda c: f"{c[0]}/{c[1]}" if c else ""
    return {
        "provider": r.get("provider", "agnes"), "model": r.get("model", ""),
        "operator": op, "repeat": rep + 1, "status": r["status"], "attempts": len(r["attempts"]),
        "gate_pass": bool(r["attempts"] and r["attempts"][-1]["gate"]["passed"]),
        "visible": fmt(cnt.get("visible")), "hidden": fmt(cnt.get("hidden")), "red_team": fmt(cnt.get("attack")),
        "single_shot_gate_pass": r.get("single_shot", {}).get("gate_passed"),
        "speedup_optune": round(e["speedup"], 2) if e else "", "speedup_single_shot": round(ss, 2) if ss else "",
        "speedup_domain_tool": round(e["domain_tool"]["speedup"], 2) if e and e.get("domain_tool") else "",
        "control_ratio": round(e["control_ratio"], 2) if e else "", "memory_ratio": round(e["memory_ratio"], 2) if e else "",
        "api_calls": m["calls"], "retries": m["retries"], "api_failures": m["api_failures"],
        "tokens_in": m["tokens_in"], "tokens_out": m["tokens_out"],
        "cost_usd": m["cost_usd_est"], "wall_s": m["wall_s"], "run_id": r["id"],
        "message": r.get("message", "")[:160]}


if args.mock:
    name = "results_mock.csv"
elif config.is_dev():
    name = f"results_dev_{config.PROVIDER}.csv"  # dev backends never write results.csv
else:
    name = "results.csv"
out = Path(__file__).resolve().parent / name


def write(rows):
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


rows = []
for op in OPERATORS:
    for rep in range(args.repeats):
        client = AgnesClient(transport=MockTransport(), api_key="mock") if args.mock else AgnesClient()
        r = pipeline.run(op, client=client)
        rows.append(row_of(r, op, rep))
        write(rows)  # written after every run, so a stopped benchmark keeps what it measured
        print(f"{op} #{rep + 1}: {r['status']} speedup={rows[-1]['speedup_optune']} calls={r['metrics']['calls']} "
              f"retries={r['metrics']['retries']} {r['metrics']['wall_s']}s", flush=True)
print("wrote", out)
passed = [r for r in rows if r["gate_pass"]]
for p in (1.0, 1.5, 2.0):
    fast = [r for r in passed if r["speedup_optune"] != "" and r["speedup_optune"] > p]
    print(f"fast_{p}: {len(fast)}/{len(rows)} runs ({len(OPERATORS)} operators x {args.repeats} repeats) correct AND faster than {p}x")
if config.is_dev() and not args.mock:
    print("WARNING:", config.dev_warning(), "- these numbers must not be reported.")
if args.mock:
    print("NOTE: mock run, not real Agnes. Do not quote these numbers as results.")
