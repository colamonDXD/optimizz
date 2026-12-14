import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from server import agnes
from server.ops import get
from server.gate import Gate
op = get(sys.argv[1] if len(sys.argv) > 1 else "layer_norm")
g = Gate(op, seed=7); g.prepare(); g.run_reference(lambda e: None)
fb = None; prev = None
for attempt, strat in enumerate(["vectorize", "fuse"], 1):
    p = agnes.propose(op.reference, op.signature, op.summary, strat, feedback=fb, previous_code=prev)
    print(f"--- attempt {attempt} [{strat}] {p['latency_ms']}ms tokens {p['tokens_in']}/{p['tokens_out']}: {p['approach']}")
    print(p["code"])
    r = g.run_candidate(p["code"], lambda e: None)
    fails = [c for c in r["checks"] if c["status"] == "fail"]
    print("passed:", r["passed"], "timing:", (r["timing"] or {}).get("speedup"), "err:", r["error"])
    for c in fails: print("   x", c["label"], "-", c["detail"])
    fb = "\n".join(f"- {c['label']}: {c['detail']}" for c in fails) or None; prev = p["code"]
g.close()
