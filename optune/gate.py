"""Correctness gate: the candidate must match the ORIGINAL on visible shapes, hidden shapes Agnes never saw,
and Red Team attack inputs. Attack inputs come from a fixed safe grammar: Agnes picks kinds, code builds arrays."""
import numpy as np

from .operators import make_input
from . import sandbox

ATTACK_KINDS = ["zeros", "constant", "huge", "tiny", "negative_large", "nan_row", "inf_row",
                "single_row", "single_col", "wide", "tall"]


def build_attack(kind, base_shape=(16, 64)):
    r, c = base_shape
    x = make_input((r, c), seed=7)
    if kind == "zeros":
        return np.zeros((r, c), np.float32)
    if kind == "constant":
        return np.full((r, c), 3.0, np.float32)
    if kind == "huge":
        return x * 1e4
    if kind == "tiny":
        return x * 1e-30
    if kind == "negative_large":
        return -np.abs(x) * 1e3 - 500
    if kind == "nan_row":
        x[0, 0] = np.nan
        return x
    if kind == "inf_row":
        x[0, 0] = np.inf
        return x
    if kind == "single_row":
        return make_input((1, c), seed=8)
    if kind == "single_col":
        return make_input((r, 1), seed=9)
    if kind == "wide":
        return make_input((4, 4096), seed=10)
    if kind == "tall":
        return make_input((4096, 4), seed=11)
    return None


def build_inputs(spec, attacks):
    """Returns (arrays dict keyed by name, group dict name->group)."""
    arrays, groups = {}, {}
    for i, sh in enumerate(spec["visible"]):
        k = f"visible_{sh[0]}x{sh[1]}"
        arrays[k], groups[k] = make_input(sh, seed=100 + i), "visible"
    for i, sh in enumerate(spec["hidden"]):
        k = f"hidden_{sh[0]}x{sh[1]}"
        arrays[k], groups[k] = make_input(sh, seed=200 + i), "hidden"
    for a in attacks:
        kind = a.get("kind")
        if kind in ATTACK_KINDS:
            k = f"attack_{kind}"
            arrays[k], groups[k] = build_attack(kind), "attack"
    return arrays, groups


def run_gate(spec, candidate_code, original_code, attacks):
    arrays, groups = build_inputs(spec, attacks)
    try:
        ostat, oouts = sandbox.run_check(original_code, arrays)
        cstat, couts = sandbox.run_check(candidate_code, arrays)
    except sandbox.SandboxError as e:
        return {"passed": False, "results": [], "summary": f"candidate crashed or timed out: {e}",
                "counts": {"visible": [0, 0], "hidden": [0, 0], "attack": [0, 0]}}
    results = []
    for k, g in groups.items():
        if ostat[k] != "ok":
            results.append({"name": k, "group": g, "status": "skip", "detail": "original fails here too"})
            continue
        if cstat[k] != "ok":
            results.append({"name": k, "group": g, "status": "fail", "detail": cstat[k]})
            continue
        o, c = oouts[k], couts[k]
        if o.shape != c.shape:
            results.append({"name": k, "group": g, "status": "fail", "detail": f"shape {c.shape} != {o.shape}"})
        elif np.allclose(c, o, rtol=spec["rtol"], atol=spec["atol"], equal_nan=True):
            results.append({"name": k, "group": g, "status": "pass", "detail": ""})
        else:
            with np.errstate(all="ignore"):
                err = float(np.nanmax(np.abs(c.astype(np.float64) - o.astype(np.float64)))) if np.isfinite(c).any() else float("nan")
            results.append({"name": k, "group": g, "status": "fail", "detail": f"max abs error {err:.3g}" if err == err else "NaN/inf mismatch"})
    counts = {g: [sum(1 for r in results if r["group"] == g and r["status"] == "pass"),
                  sum(1 for r in results if r["group"] == g and r["status"] != "skip")] for g in ("visible", "hidden", "attack")}
    fails = [r for r in results if r["status"] == "fail"]
    summary = "all checks passed" if not fails else "; ".join(f"{r['name']}: {r['detail']}" for r in fails[:4])
    return {"passed": not fails, "results": results, "summary": summary, "counts": counts}
