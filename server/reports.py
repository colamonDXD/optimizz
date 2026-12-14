"""Evidence report (Markdown) and the approved winner as a self-checking .py file."""
import json
from .comparison import winning_changes

SOURCE = {"agnes": "Agnes AI (live)", "mock": "offline replay of expert candidates", "user": "supplied by the user"}


def _total(counts):
    return (sum(v["passed"] for v in counts.values()), sum(v["total"] for v in counts.values()))


def markdown(doc):
    op = doc["operator"]
    L = doc["ledger"]
    out = [f"# OpTune evidence report: {op['name']}", "",
           f"- Run `{doc['id']}`, {doc['created_at']}",
           f"- Kind: {doc['kind']}; proposer: {doc['mode'].upper()}"
           + (" (no AI was used; the rewrites were supplied by the user)" if doc["kind"] == "verify" else ""),
           f"- Status: **{doc['status']}**", ""]
    if doc.get("explanation"):
        out += ["## Verdict", "", doc["explanation"], ""]
    if doc.get("ai_summary"):
        out += ["## Plain-language summary (written by Agnes from the measured facts above)", "", doc["ai_summary"], ""]
    p = doc.get("profile") or {}
    if p:
        out += ["## Profile of the original", "", p.get("hotspot", ""), "",
                "| Input shape | Time per call |", "|---|---|"]
        out += [f"| {'×'.join(map(str, s['shape']))} | {s['ms']} ms |" for s in p.get("per_shape", [])]
        out += [""]
    out += ["## Attempts", ""]
    for a in doc["attempts"]:
        pas, tot = _total(a.get("counts") or {})
        t = a.get("timing") or {}
        out += [f"### Attempt {a['n']}: {a.get('name', '')}",
                f"- Source: {SOURCE.get(a.get('source'), a.get('source'))}; strategy: {a.get('strategy_label', '')}",
                f"- Result: **{'PASSED' if a['passed'] else 'REJECTED'}**, checks {pas}/{tot}"
                + (f", {t.get('speedup')}× faster, control {t.get('control_ratio')}" if t else "")]
        if a.get("approach"):
            out.append(f"- Approach: {a['approach']}")
        if a.get("feedback_received") and a.get("source") == "agnes":
            out.append("- This attempt was a repair. Feedback it received:\n\n```\n" + a["feedback_received"] + "\n```")
        if a.get("screen"):
            out.append("- Static screen: " + "; ".join(a["screen"]))
        if a.get("error"):
            out.append(f"- Error: {a['error']}")
        if a.get("checks"):
            out += ["", "| Group | Check | Result | Detail |", "|---|---|---|---|"]
            out += [f"| {c['group']} | {c['label']} | {c['status'].upper()} | {c['detail']} |" for c in a["checks"]]
        if t:
            out += ["", f"Timing: original {t['original_ms']} ms, candidate {t['candidate_ms']} ms (median of alternating samples on 3 rotating inputs); "
                        f"peak memory {t['memory_original_kb']} KB → {t['memory_candidate_kb']} KB"
                        + ("; the machine was noisy, so it was re-measured with more samples" if t.get("remeasured") else "") + "."]
        out += ["", "```python", (a.get("code") or "").rstrip(), "```", ""]
    if doc["mode"] == "live":
        out += ["## Agnes usage", "",
                f"{L['calls']} API calls ({L['retries']} retries), {L['tokens_in']} tokens in / {L['tokens_out']} out, "
                f"{L['latency_ms']} ms total model time, estimated ${L['cost_usd']} at list price ({L['model']}).", ""]
    if doc.get("review_history"):
        out += ["## Human decisions", ""] + [f"- {r['at']}: **{r['decision']}**" + (f" ({r['note']})" if r["note"] else "")
                                             for r in doc["review_history"]] + [""]
    out += ["## How to read this", "",
            "- Checks compare against the original with the same NaN/inf positions and at most 1e-5 relative error.",
            "- Hidden shapes are drawn per run and never shown to the proposer.",
            "- The control run times the original against itself; it should read about 1.0. Outside 0.9 to 1.1 means the machine was noisy.",
            "- Limits: CPU NumPy only; the sandbox is a separate process with an import allow-list and a timeout, not a security boundary for hostile code.", ""]
    changes = winning_changes(doc)
    if changes:
        out += ["## Code changes", "",
                f"Compared with the original, the winner removes {changes['removed']} lines "
                f"and adds {changes['added']} lines. Replacements count on both sides.", ""]
    return "\n".join(out)


def winner_py(doc):
    if doc.get("winner") is None or (doc.get("review") or {}).get("decision") != "approve":
        return None
    a = doc["attempts"][doc["winner"]]
    t = a["timing"]
    pas, tot = _total(a["counts"])
    head = f'''# -*- coding: utf-8 -*-
"""{doc['operator']['name']}: optimised operator exported by OpTune.

Run {doc['id']} ({doc['created_at']}), approved by a human reviewer.
Proposed by: {SOURCE.get(a['source'], a['source'])}; strategy: {a['strategy_label']}
Verified: {pas}/{tot} checks (visible, hidden shapes, adversarial inputs, timed data)
Measured: {t['speedup']}x faster than the original ({t['original_ms']} ms -> {t['candidate_ms']} ms), control {t['control_ratio']}

Run this file directly to re-check the rewrite against the original on fresh random inputs.
"""
'''
    body = a["code"].rstrip() + "\n"
    shape = list(doc["profile"]["per_shape"][0]["shape"]) if doc.get("profile") else [16, 32]
    test = f'''

# ---------------------------------------------------------------- self-check
_ORIGINAL_SOURCE = {doc["reference"]!r}


if __name__ == "__main__":
    import numpy as _np
    _ns = {{}}
    exec(_ORIGINAL_SOURCE, _ns)  # the original, in its own namespace
    _original_op = _ns["op"]
    _rng = _np.random.default_rng()
    _ok = True
    for _trial in range(5):
        _x = _rng.standard_normal({tuple(shape)})
        _args = (_x,)
        _sig = {json.dumps(doc['operator']['signature'])}
        if "labels" in _sig:
            _args = (_x, _rng.integers(0, _x.shape[1], _x.shape[0]))
        elif "q, k, v" in _sig:
            _args = (_x, _rng.standard_normal(_x.shape), _rng.standard_normal(_x.shape))
        elif "mass" in _sig:
            _args = (_x, _rng.uniform(0.5, 2.0, _x.shape[0]))
        elif "charge" in _sig:
            _args = (_x, _rng.choice([-1.0, 1.0], _x.shape[0]))
        _a = _np.asarray(op(*_args), dtype=float)
        _b = _np.asarray(_original_op(*_args), dtype=float)
        _ok &= bool(_np.allclose(_a, _b, rtol=1e-5, atol=1e-9, equal_nan=True))
    print("self-check:", "PASS" if _ok else "FAIL")
    raise SystemExit(0 if _ok else 1)
'''
    return head + body + test
