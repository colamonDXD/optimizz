"""The OpTune pipeline.

  1. Profile     time the original and find where its time goes
  2. Propose     Agnes writes a candidate under a named strategy (or: offline replay / user code)
  3. Screen      static check for unsafe or cheating code
  4. Gate        visible + hidden shapes + attacks, streamed check by check
  5. Time        alternating, rotating-input race with a control run
  6. Repair      failing checks go back to Agnes for the next attempt
  7. Decide      fastest candidate that passed everything wins; a human approves

Runs execute one at a time on a single worker thread, so one run's timing is
never disturbed by another run.
"""
import queue
import secrets
import threading
import time
import traceback
from datetime import datetime, timezone

from . import agnes, config, store
from .gate import Gate
from .ops import REGISTRY, STRATEGIES, Operator
from .screen import screen

STATUS_DONE = {"awaiting_review", "no_winner", "failed", "approved", "rejected", "revision_requested"}


def now():
    return datetime.now(timezone.utc).isoformat()


def new_id():
    return secrets.token_hex(5)


# ------------------------------------------------------------------ event bus
class Bus:
    """In-memory event log per run, plus a condition so SSE readers can wait."""

    def __init__(self):
        self._events = {}
        self._cond = threading.Condition()

    def emit(self, run_id, event):
        with self._cond:
            log = self._events.setdefault(run_id, [])
            event = dict(event, seq=len(log), t=round(time.time(), 3))
            log.append(event)
            self._cond.notify_all()
        return event

    def since(self, run_id, seq, timeout=15.0):
        with self._cond:
            if len(self._events.get(run_id, [])) <= seq:
                self._cond.wait(timeout)
            return list(self._events.get(run_id, [])[seq:])

    def all(self, run_id):
        with self._cond:
            return list(self._events.get(run_id, []))


BUS = Bus()
_jobs = queue.Queue()
_live = {}               # run_id -> current doc while it is running


def _worker():
    while True:
        fn, args = _jobs.get()
        try:
            fn(*args)
        except Exception:
            traceback.print_exc()
        finally:
            _jobs.task_done()


threading.Thread(target=_worker, daemon=True, name="optune-runner").start()


def current(run_id):
    return _live.get(run_id) or store.get(run_id)


def queue_size():
    return _jobs.qsize()


# ------------------------------------------------------------------ helpers
def _template(op_id):
    op = REGISTRY.get(op_id)
    if not op:
        raise ValueError(f"unknown operator '{op_id}'")
    return op


def custom_operator(name, code, template_id):
    """A user's own function, tested with a built-in operator's input recipe."""
    t = _template(template_id)
    return Operator(id=f"custom:{template_id}", name=name or "My function", domain=t.domain,
                    summary=f"Your function, tested with {t.name} inputs.", used_in=t.used_in,
                    signature=t.signature, reference=code, make=t.make, visible=t.visible,
                    hidden_pool=t.hidden_pool, timing=t.timing, free_d=t.free_d, fixed_d=t.fixed_d,
                    tall=t.tall, wide=t.wide, huge=t.huge, offset=t.offset, candidates=[])


def _counts(checks):
    out = {}
    for c in checks:
        g = out.setdefault(c["group"], {"passed": 0, "total": 0})
        if c["status"] == "skip":
            continue
        g["total"] += 1
        g["passed"] += c["status"] == "pass"
    return out


def _feedback(attempt):
    if attempt.get("screen"):
        return "\n".join(f"- static screen: {v}" for v in attempt["screen"])
    if attempt.get("error") and not attempt.get("checks"):
        return f"- the code could not run: {attempt['error']}"
    lines = [f"- {c['label']}: {c['detail']}" for c in attempt.get("checks", []) if c["status"] == "fail"]
    if attempt.get("error"):
        lines.append(f"- {attempt['error']}")
    return "\n".join(lines[:10])


def _hotspot(profile):
    top = (profile or {}).get("top") or []
    if not top:
        return "No profile available."
    t = top[0]
    share = int(round(t["share"] * 100))
    loops = t["calls"] > 1000
    tail = " It is called once per element inside Python loops, which is exactly what vectorising removes." if loops else ""
    return f"{share}% of the original's time is spent in {t['where']} ({t['calls']:,} calls).{tail}"


def _explain(doc):
    """Plain-language, code-written explanation of the verdict. Never AI-written."""
    att = doc["attempts"]
    w = doc.get("winner")
    passed = [a for a in att if a["passed"]]
    if w is None:
        if not att:
            return "No candidate was produced, so nothing can be approved."
        return (f"None of the {len(att)} candidates passed every check, so there is nothing to approve. "
                "The original stays in place.")
    win = att[w]
    t = win["timing"]
    total = sum(v["total"] for v in win["counts"].values())
    s = (f"Attempt {win['n']} ({win['strategy_label'].split(':')[0]}) wins: it passed all {total} checks "
         f"and ran {t['speedup']}× faster than the original")
    cr = t.get("control_ratio")
    if cr is not None:
        s += f", with a control reading of {cr} ({'fair' if 0.9 <= cr <= 1.1 else 'noisy machine: treat the speed with caution'})"
    s += "."
    others = sorted((a for a in passed if a is not win), key=lambda a: -a["timing"]["speedup"])
    if others:
        r = others[0]
        s += f" The runner-up, attempt {r['n']}, also passed but reached {r['timing']['speedup']}×."
    rejected = [a for a in att if not a["passed"]]
    for a in rejected[:2]:
        why = a["screen"][0] if a.get("screen") else (a.get("error") or next(
            (f"{c['label'].lower()} ({c['detail']})" for c in a["checks"] if c["status"] == "fail"), "a failed check"))
        s += f" Attempt {a['n']} was rejected: {why}."
    return s


def _public(doc):
    d = dict(doc)
    d.pop("hidden_shapes", None)
    d.pop("seed", None)
    return d


def public(doc):
    return _public(doc) if doc else None


# ------------------------------------------------------------------ create
def start_optimize(op_id=None, custom_code=None, custom_name=None, template=None, attempts=3):
    """Agnes (live) or offline replay (mock) proposes; the gate decides."""
    if custom_code:
        op = custom_operator(custom_name, custom_code, template or "softmax")
        if not config.live():
            raise ValueError("Optimising your own function needs live Agnes (offline mode only has "
                             "pre-written candidates for the built-in operators). Use Verify to test your own rewrite.")
    else:
        op = _template(op_id)
    v = screen(op.reference)
    if v:
        raise ValueError("The original did not pass the safety screen: " + "; ".join(v))
    doc = _new_doc("optimize", op)
    doc["planned_attempts"] = max(1, min(3, int(attempts)))
    _submit(doc, op, None)
    return doc


def start_verify(original, rewrites, template, name=None):
    """No AI: prove or disprove rewrites someone already wrote."""
    op = custom_operator(name or "Your original", original, template)
    v = screen(original)
    if v:
        raise ValueError("The original did not pass the safety screen: " + "; ".join(v))
    rewrites = [r for r in rewrites if r and r.get("code", "").strip()][:3]
    if not rewrites:
        raise ValueError("Paste at least one rewrite to verify.")
    doc = _new_doc("verify", op)
    doc["planned_attempts"] = len(rewrites)
    _submit(doc, op, rewrites)
    return doc


def _new_doc(kind, op):
    live = config.live() if kind == "optimize" else False
    return {
        "id": new_id(), "kind": kind, "created_at": now(), "status": "queued",
        "mode": "live" if live else ("user" if kind == "verify" else "mock"),
        "operator": {"id": op.id, "name": op.name, "domain": op.domain, "summary": op.summary,
                     "signature": op.signature, "used_in": op.used_in},
        "reference": op.reference, "seed": secrets.randbelow(2**31), "checks": [],
        "profile": None, "attempts": [], "winner": None, "best_speedup": None,
        "explanation": None, "ai_summary": None,
        "ledger": {"calls": 0, "retries": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0,
                   "latency_ms": 0, "model": config.AGNES_MODEL},
        "review": None, "review_history": [], "model": config.AGNES_MODEL,
    }


def _submit(doc, op, rewrites):
    _live[doc["id"]] = doc
    store.save(doc)
    BUS.emit(doc["id"], {"type": "queued", "position": _jobs.qsize()})
    _jobs.put((_execute, (doc, op, rewrites)))


# ------------------------------------------------------------------ execute
def _execute(doc, op, rewrites):
    rid = doc["id"]

    def emit(e):
        BUS.emit(rid, e)

    doc["status"] = "running"
    gate = Gate(op, doc["seed"], reference_code=doc["reference"])
    t_start = time.perf_counter()
    try:
        emit({"type": "stage", "stage": "profile", "detail": "Timing the original and finding where its time goes"})
        doc["checks"] = gate.prepare()
        doc["hidden_shapes"] = gate.hidden_shapes()
        emit({"type": "checks", "checks": doc["checks"]})
        profile = gate.run_reference(emit)
        profile["hotspot"] = _hotspot(profile)
        undefined = [i for i, ok in gate.ref_ok.items() if not ok]
        profile["undefined_checks"] = undefined
        doc["profile"] = profile
        emit({"type": "profile", "profile": profile})

        plan = ["vectorize", "fuse", "library"]
        feedback, previous = None, None
        for n in range(1, doc["planned_attempts"] + 1):
            attempt = {"n": n, "checks": [], "counts": {}, "timing": None, "passed": False,
                       "error": None, "screen": [],
                       # only a live run actually sends the failing checks back to Agnes
                       "feedback_received": feedback if doc["mode"] == "live" else None}
            doc["attempts"].append(attempt)
            emit({"type": "stage", "stage": "propose", "attempt": n})

            # ---- propose
            if doc["kind"] == "verify":
                rw = rewrites[n - 1]
                attempt.update(source="user", name=rw.get("name") or f"Rewrite {n}", strategy="user",
                               strategy_label="Your rewrite", code=rw["code"], approach="Supplied by you.")
            elif doc["mode"] == "live":
                strategy = plan[0] if n == 1 else (attempt_strategy(doc, plan, n))
                attempt.update(source="agnes", strategy=strategy, strategy_label=STRATEGIES[strategy])
                emit({"type": "agnes_call", "attempt": n, "strategy": strategy,
                      "repair": feedback is not None})
                try:
                    p = agnes.propose(doc["reference"], op.signature, op.summary, strategy,
                                      temperature=[0.2, 0.35, 0.5][n - 1], feedback=feedback,
                                      profile_hint=profile["hotspot"], previous_code=previous,
                                      on_retry=lambda k, why: emit({"type": "retry", "attempt": n, "try": k, "why": why}))
                except agnes.AgnesError as e:
                    attempt["error"] = f"Agnes unavailable: {e}"
                    attempt["source_failed"] = True
                    emit({"type": "attempt_end", "attempt": _brief(attempt)})
                    if n == 1:
                        doc["status"] = "failed"
                        doc["failure"] = f"Agnes could not be reached ({e}). Nothing was invented in its place."
                        break
                    continue
                L = doc["ledger"]
                L["calls"] += 1 + p["retries"]
                L["retries"] += p["retries"]
                L["tokens_in"] += p["tokens_in"]
                L["tokens_out"] += p["tokens_out"]
                L["latency_ms"] += p["latency_ms"]
                L["cost_usd"] = agnes.cost_usd(L["tokens_in"], L["tokens_out"])
                attempt.update(name=f"Agnes attempt {n}", code=p["code"], approach=p["approach"],
                               agnes={k: p[k] for k in ("latency_ms", "tokens_in", "tokens_out", "retries")})
            else:
                c = op.candidates[n - 1]
                time.sleep(0.5)  # keep the offline replay readable on screen
                attempt.update(source="mock", name=c.name, strategy=c.strategy,
                               strategy_label=STRATEGIES[c.strategy], code=c.code, approach=c.note or "")
            emit({"type": "proposal", "attempt": {k: attempt.get(k) for k in
                  ("n", "source", "name", "strategy", "strategy_label", "code", "approach", "agnes", "feedback_received")}})

            # ---- screen
            emit({"type": "stage", "stage": "screen", "attempt": n})
            attempt["screen"] = screen(attempt["code"])
            emit({"type": "screen", "attempt": n, "violations": attempt["screen"]})
            if attempt["screen"]:
                attempt["error"] = "rejected by the static screen before running"
            else:
                # ---- gate + timing
                emit({"type": "stage", "stage": "gate", "attempt": n})

                def on_check(e, n=n):
                    if e["type"] == "check":
                        emit({"type": "check", "attempt": n, "check": e["check"]})
                r = gate.run_candidate(attempt["code"], on_check)
                attempt["checks"] = r["checks"]
                attempt["counts"] = _counts(r["checks"])
                attempt["timing"] = r["timing"]
                attempt["error"] = r["error"]
                attempt["passed"] = r["passed"]
                if r["timing"]:
                    emit({"type": "timing", "attempt": n, "timing": r["timing"]})
            attempt["feedback_out"] = None if attempt["passed"] else _feedback(attempt)
            emit({"type": "attempt_end", "attempt": _brief(attempt)})
            if attempt["passed"]:
                feedback, previous = None, None
            else:
                feedback, previous = attempt["feedback_out"], attempt.get("code")

        if doc["status"] != "failed":
            passing = [i for i, a in enumerate(doc["attempts"]) if a["passed"]]
            if passing:
                w = max(passing, key=lambda i: (doc["attempts"][i]["timing"]["speedup"] or 0, -i))
                doc["winner"] = w
                doc["best_speedup"] = doc["attempts"][w]["timing"]["speedup"]
                doc["status"] = "awaiting_review"
            else:
                doc["status"] = "no_winner"
            doc["explanation"] = _explain(doc)
            emit({"type": "verdict", "winner": doc["winner"], "explanation": doc["explanation"],
                  "status": doc["status"]})
            if doc["mode"] == "live" and doc["winner"] is not None:
                _ai_summary(doc, emit)
    except Exception as e:
        traceback.print_exc()
        doc["status"] = "failed"
        doc["failure"] = f"{type(e).__name__}: {e}"
        emit({"type": "error", "detail": doc["failure"]})
    finally:
        gate.close()
        doc["duration_s"] = round(time.perf_counter() - t_start, 1)
        store.save(doc)
        _live.pop(rid, None)
        emit({"type": "done", "status": doc["status"]})


def attempt_strategy(doc, plan, n):
    prev = doc["attempts"][n - 2]
    if not prev["passed"]:
        return prev.get("strategy") or plan[0]      # repair the same idea
    used = {a.get("strategy") for a in doc["attempts"][:-1]}
    for s in plan + ["algebra"]:
        if s not in used:
            return s
    return plan[-1]


def _brief(a):
    return {k: a.get(k) for k in ("n", "passed", "error", "screen", "counts", "timing", "feedback_out", "name", "strategy_label")}


def _rejected_facts(doc):
    bad = [a for a in doc["attempts"] if not a["passed"]]
    if not bad:
        return "Every candidate passed. Explain in plain words why the winner is faster and what it costs. Do not mention rejected attempts."
    why = "; ".join(
        f"attempt {a['n']}: {(a.get('feedback_out') or '').splitlines()[0] if a.get('feedback_out') else a.get('error')}"
        for a in bad)
    return (f"Rejected attempts and why: {why}. "
            "Explain in plain words why the winner is faster and what the rejected attempts got wrong.")


def _ai_summary(doc, emit):
    w = doc["attempts"][doc["winner"]]
    t = w["timing"]
    facts = (f"Operator: {doc['operator']['name']} ({doc['operator']['summary']}). "
             f"{len(doc['attempts'])} AI-written candidates were tested; "
             f"{sum(a['passed'] for a in doc['attempts'])} passed every check. "
             f"Winner strategy: {w['strategy_label']}. Winner approach: {w.get('approach', '')}. "
             f"Measured: original {t['original_ms']} ms per call, winner {t['candidate_ms']} ms, "
             f"speedup {t['speedup']}x, control run {t['control_ratio']} (1.0 means fair timing). "
             f"Peak memory original {t['memory_original_kb']} KB, winner {t['memory_candidate_kb']} KB. "
             + _rejected_facts(doc))
    try:
        s = agnes.summarise(facts)
        L = doc["ledger"]
        L["calls"] += 1 + s["retries"]
        L["tokens_in"] += s["tokens_in"]
        L["tokens_out"] += s["tokens_out"]
        L["latency_ms"] += s["latency_ms"]
        L["cost_usd"] = agnes.cost_usd(L["tokens_in"], L["tokens_out"])
        doc["ai_summary"] = s["text"]
        emit({"type": "ai_summary", "text": s["text"]})
    except agnes.AgnesError as e:
        emit({"type": "ai_summary", "text": None, "error": str(e)})


# ------------------------------------------------------------------ review
def review(run_id, decision, note=""):
    if decision not in ("approve", "reject", "revise"):
        raise ValueError("decision must be approve, reject or revise")
    doc = store.get(run_id)
    if not doc:
        raise KeyError(run_id)
    if doc["status"] not in ("awaiting_review", "approved", "rejected", "revision_requested"):
        raise ValueError("this run has nothing to review")
    if decision == "approve" and doc["winner"] is None:
        raise ValueError("there is no passing candidate to approve")
    entry = {"decision": decision, "note": (note or "")[:500], "at": now()}
    doc["review"] = entry
    doc["review_history"].append(entry)
    doc["status"] = {"approve": "approved", "reject": "rejected", "revise": "revision_requested"}[decision]
    store.save(doc)
    return doc
