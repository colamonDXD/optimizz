"""Gate every built-in candidate. Flawed ones (index 0) must fail; the rest must pass."""
import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from server.ops import ALL
from server.gate import Gate

only = sys.argv[1:]
bad = 0
for op in ALL:
    if only and op.id not in only: continue
    t0 = time.time()
    g = Gate(op, seed=1234)
    g.prepare()
    g.run_reference(lambda e: None)
    skipped = [i for i, ok in g.ref_ok.items() if not ok]
    line = f"{op.id:20s} ref {time.time()-t0:5.1f}s checks={len(g.checks)} ref_undefined={skipped}"
    print(line, flush=True)
    for k, c in enumerate(op.candidates):
        r = g.run_candidate(c.code, lambda e: None)
        fails = [f"{x['label']}: {x['detail']}" for x in r["checks"] if x["status"] == "fail"]
        t = r["timing"] or {}
        expect = (k != 0)
        mark = "OK " if r["passed"] == expect else "BAD"
        if mark == "BAD": bad += 1
        print(f"   {mark} cand{k+1} passed={r['passed']} speedup={t.get('speedup')} control={t.get('control_ratio')} err={r['error']}", flush=True)
        for f in fails[:3]: print("        x", f)
    g.close()
print("PROBLEMS:", bad)
