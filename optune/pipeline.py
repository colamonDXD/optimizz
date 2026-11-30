"""OpTune pipeline: Agnes proposes -> Red Team -> correctness gate (incl. hidden shapes) -> timing with a
control run -> evidence panel -> human review. Generated and validated results are kept separate."""
import json
import time
import uuid
from pathlib import Path

from . import config, gate, sandbox
from .agnes import AgnesClient, AgnesError
from .operators import get_spec, custom_spec, make_input
from .screen import screen

NOISE_FLOOR = 0.05  # a speedup inside +/-5% of the control run is called noise


def _history_notes(op, limit=3):
    """Improvement across attempts: failure notes from earlier runs of the same operator."""
    notes = []
    d = Path(config.RUNS_DIR)
    if d.exists():
        for p in sorted(d.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]:
            try:
                r = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            if r.get("op") == op:
                for a in r.get("attempts", []):
                    if a.get("gate") and not a["gate"]["passed"]:
                        notes.append(a["gate"]["summary"][:200])
            if len(notes) >= limit:
                break
    return notes[:limit]


def _time_all(spec, original, candidate, single_shot):
    x = make_input(spec["visible"][-1], seed=999)
    t_orig = sandbox.run_timing(original, x)
    t_ctrl = sandbox.run_timing(original, x)  # control: the original timed AS the candidate
    t_cand = sandbox.run_timing(candidate, x)
    out = {"shape": list(spec["visible"][-1]),
           "original": t_orig, "control": t_ctrl, "candidate": t_cand}
    ctrl_ratio = t_orig["median_s"] / t_ctrl["median_s"]
    out["control_ratio"] = ctrl_ratio
    out["control_ok"] = abs(ctrl_ratio - 1.0) <= 0.10
    sp = t_orig["median_s"] / t_cand["median_s"]
    out["speedup"] = sp
    out["speedup_beyond_noise"] = sp > 1.0 + max(NOISE_FLOOR, abs(ctrl_ratio - 1.0))
    out["memory_ratio"] = t_cand["peak_bytes"] / max(t_orig["peak_bytes"], 1)
    out["memory_ok"] = out["memory_ratio"] <= 1.1
    if spec.get("domain"):
        td = sandbox.run_timing(spec["domain"], x)
        out["domain_tool"] = {"name": spec["domain_name"], **td, "speedup": t_orig["median_s"] / td["median_s"]}
    if single_shot and single_shot.get("gate_passed"):
        ts = sandbox.run_timing(single_shot["code"], x)
        out["single_shot"] = {**ts, "speedup": t_orig["median_s"] / ts["median_s"]}
    return out


def run(op=None, code=None, client=None, human_note="", parent=None):
    """Returns a run dict. status: awaiting_review | failed_gate | invalid_input | agnes_unavailable."""
    t0 = time.time()
    client = client or AgnesClient()
    run_id = uuid.uuid4().hex[:8]
    provider = getattr(client, "provider", "agnes")
    rec = {"id": run_id, "op": op or "custom", "parent": parent, "status": None, "attempts": [], "message": "",
           "provider": provider, "model": client.model,
           "provenance": {"provider": provider, "model": client.model,
                          "source": "built-in operator" if op else "user-pasted code"}}
    if provider != "agnes":
        rec["dev_warning"] = config.dev_warning(provider)
    # ---- invalid input handling (clear failure state, nothing sent to Agnes)
    try:
        spec = get_spec(op) if op else custom_spec(code or "")
    except KeyError:
        rec.update(status="invalid_input", message=f"Unknown operator '{op}'")
        return _finish(rec, client, t0)
    original = spec["code"]
    reason = screen(original)
    if reason:
        rec.update(status="invalid_input", message="Input rejected: " + reason)
        return _finish(rec, client, t0)
    rec["original_code"] = original

    try:
        # ---- baseline 2: single-shot Agnes (no feedback, no red team), judged by the same gate
        shot_code = client.propose(original, spec["visible"])
        shot = {"code": shot_code, "screen": screen(shot_code)}
        if shot["screen"]:
            shot["gate_passed"], shot["gate_summary"] = False, "blocked: " + shot["screen"]
        else:
            g = gate.run_gate(spec, shot_code, original, [])
            shot["gate_passed"], shot["gate_summary"] = g["passed"], g["summary"]
            shot["visible_only_pass"] = g["counts"]["visible"][0] == g["counts"]["visible"][1] and g["counts"]["visible"][1] > 0
        rec["single_shot"] = {k: v for k, v in shot.items() if k != "code"}
        rec["single_shot"]["code"] = shot_code

        # ---- main loop: propose -> red team -> gate, bounded retries with feedback
        feedback_parts = list(_history_notes(rec["op"]))
        if human_note:
            feedback_parts.append("REVIEWER NOTE: " + human_note)
        winner = None
        for n in range(1, config.MAX_ATTEMPTS + 1):
            fb = "\n".join(feedback_parts)
            cand = client.propose(original, spec["visible"], fb)
            att = {"n": n, "code": cand, "source": "agnes (generated)"}
            bad = screen(cand)
            if bad:
                att["gate"] = {"passed": False, "summary": "blocked: " + bad, "results": [], "counts": {}}
            else:
                attacks = client.red_team(cand, original)
                att["red_team"] = attacks
                att["gate"] = gate.run_gate(spec, cand, original, attacks)
            rec["attempts"].append(att)
            if att["gate"]["passed"]:
                winner = cand
                break
            feedback_parts.append(f"Attempt {n} failed: {att['gate']['summary']}")
    except AgnesError as e:
        rec.update(status="agnes_unavailable", message=f"{e.message}. No result was fabricated.")
        return _finish(rec, client, t0)

    if winner is None:
        rec.update(status="failed_gate", message=f"No attempt passed the correctness gate in {config.MAX_ATTEMPTS} tries. Nothing to approve.")
        return _finish(rec, client, t0)
    try:
        rec["evidence"] = _time_all(spec, original, winner, rec["single_shot"])
    except sandbox.SandboxError as e:
        rec.update(status="failed_gate", message=f"Timing failed: {e}")
        return _finish(rec, client, t0)
    rec["candidate_code"] = winner
    rec["status"] = "awaiting_review"
    rec["message"] = "Passed the gate. Waiting for your decision."
    return _finish(rec, client, t0)


def _finish(rec, client, t0):
    rec["metrics"] = {"calls": client.stats["calls"], "retries": client.stats["retries"],
                      "api_failures": client.stats["failures"], "tokens_in": client.stats["in_tokens"],
                      "tokens_out": client.stats["out_tokens"], "cost_usd_est": round(client.cost_usd, 5),
                      "wall_s": round(time.time() - t0, 2)}
    rec["api_events"] = list(client.events)
    save(rec)
    return rec


def save(rec):
    d = Path(config.RUNS_DIR)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{rec['id']}.json").write_text(json.dumps(rec, indent=2, default=str), encoding="utf-8")


def load(run_id):
    p = Path(config.RUNS_DIR) / f"{run_id}.json"
    if not p.exists() or not run_id.isalnum():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def list_runs():
    d = Path(config.RUNS_DIR)
    out = []
    if d.exists():
        for p in sorted(d.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:50]:
            r = json.loads(p.read_text(encoding="utf-8"))
            out.append({"id": r["id"], "op": r["op"], "status": r["status"], "decision": r.get("decision"),
                        "provider": r.get("provider", "agnes"), "model": r.get("model")})
    return out


def review(run_id, decision, note="", client=None):
    """decision: approve | reject | revise. Revise re-runs the pipeline with the reviewer's note as feedback."""
    rec = load(run_id)
    if rec is None:
        return None
    if decision not in ("approve", "reject", "revise"):
        raise ValueError("decision must be approve, reject or revise")
    if rec["status"] != "awaiting_review":
        raise ValueError("this run is not awaiting review")
    rec["decision"], rec["review_note"] = decision, note
    if decision == "revise":
        save(rec)
        new = run(op=rec["op"] if rec["op"] != "custom" else None, code=rec.get("original_code") if rec["op"] == "custom" else None,
                  client=client, human_note=note or "Please try a different approach", parent=run_id)
        return new
    rec["status"] = "approved" if decision == "approve" else "rejected"
    save(rec)
    if decision == "approve":
        (Path(config.RUNS_DIR) / f"{run_id}.md").write_text(report_md(rec), encoding="utf-8")
    return rec


def report_md(r):
    e = r["evidence"]
    g = r["attempts"][-1]["gate"]
    prov = r.get("provider", "agnes")
    lines = [f"# OpTune report: {r['op']} (run {r['id']})", ""]
    if prov != "agnes":
        lines += [f"**{config.dev_warning(prov)}** - generated by {r.get('model')} on a temporary dev backend. "
                  "Do not quote these numbers.", ""]
    who = "Agnes" if prov == "agnes" else f"{r.get('model')} (dev backend)"
    lines += [
             f"Status: APPROVED by a human reviewer. Speed numbers are measured; the code and rationale are {who}-generated.", "",
             f"- Provider: {prov}, model: {r['provenance']['model']} ({r['provenance']['source']})",
             f"- Correctness: visible {g['counts']['visible']}, hidden {g['counts']['hidden']}, red-team {g['counts']['attack']} (passed/total)",
             f"- Control run ratio: {e['control_ratio']:.2f} (should be about 1.0; {'OK' if e['control_ok'] else 'NOISY, do not trust speedup'})",
             f"- Speedup vs original: {e['speedup']:.2f}x ({'beyond' if e['speedup_beyond_noise'] else 'within'} noise)",
             f"- Peak memory vs original: {e['memory_ratio']:.2f}x",
             f"- API calls: {r['metrics']['calls']}, retries: {r['metrics']['retries']}, est. cost ${r['metrics']['cost_usd_est']}",
             "", f"## Approved code (generated by {who}, validated by tests above)", "```python", r["candidate_code"].strip(), "```", "",
             "Assumptions: CPU-scale float32 operators, single-file NumPy code. Speedups may not carry over to GPU."]
    return "\n".join(lines)
