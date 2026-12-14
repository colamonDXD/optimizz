"""Sandbox worker. Runs in its own process, started with `python -I worker.py job.json`.

It imports nothing from the OpTune server: inputs and reference outputs arrive as
.npz files written by trusted code, so candidate code can neither see nor
influence how the test data was built. The process gets a stripped environment
(no API key) and a hard timeout from the parent.

Modes
  reference  run the original on every check input, save outputs, profile it
  candidate  run a candidate on every check, compare, then time it fairly

Output: one JSON object per line on stdout, so the parent can stream results.
"""
import builtins
import cProfile
import io
import json
import math
import pstats
import sys
import time
import tracemalloc

import numpy as np

ALLOWED_ROOTS = {"numpy", "math", "scipy"}
SAFE_BUILTINS = {
    k: getattr(builtins, k) for k in (
        "abs", "all", "any", "bool", "dict", "enumerate", "filter", "float", "int",
        "isinstance", "len", "list", "map", "max", "min", "pow", "range", "reversed",
        "round", "set", "slice", "sorted", "sum", "tuple", "zip", "ValueError",
        "ZeroDivisionError", "ArithmeticError", "OverflowError", "Exception",
        "IndexError", "TypeError", "KeyError", "print", "divmod", "complex", "frozenset",
        "True", "False", "None", "iter", "next", "hash", "callable", "str", "repr",
    ) if hasattr(builtins, k)
}


def _guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
    if level or name.split(".")[0] not in ALLOWED_ROOTS:
        raise ImportError(f"import of '{name}' is blocked in the sandbox")
    return __import__(name, globals, locals, fromlist, level)


def load_fn(code, entry="op"):
    b = dict(SAFE_BUILTINS)
    b["__import__"] = _guarded_import
    ns = {"__builtins__": b, "__name__": "candidate"}
    exec(compile(code, "<candidate>", "exec"), ns)
    fn = ns.get(entry)
    if not callable(fn):
        raise RuntimeError(f"code does not define {entry}(...)")
    return fn


def emit(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def load_checks(path):
    z = np.load(path, allow_pickle=False)
    meta = json.loads(str(z["__meta__"]))
    checks = []
    for i, m in enumerate(meta):
        args = tuple(z[f"c{i}_a{k}"] for k in range(m["nargs"]))
        checks.append((m, args))
    return checks


def fresh(args, layout="C"):
    """Fresh copies of the inputs. The primary array is rebuilt in the memory
    layout the attack asked for (a strided view or Fortran order), because
    saving to .npz always stores a plain C-ordered copy."""
    out = [a.copy() for a in args]
    a = out[0]
    if layout == "strided" and a.ndim == 2:
        wide = np.zeros((a.shape[0], a.shape[1] * 2), dtype=a.dtype)
        wide[:, ::2] = a
        out[0] = wide[:, ::2]
    elif layout == "fortran":
        out[0] = np.asfortranarray(a)
    return tuple(out)


def run_one(fn, args):
    t0 = time.perf_counter()
    with np.errstate(all="ignore"):
        out = fn(*args)
    return out, time.perf_counter() - t0


# ------------------------------------------------------------------ compare
def compare(ref, out):
    """(passed, detail). Same NaN/inf pattern, then rtol 1e-5 on finite values."""
    ref = np.asarray(ref, dtype=np.float64)
    try:
        out = np.asarray(out, dtype=np.float64)
    except Exception:
        return False, "output is not numeric"
    if out.shape != ref.shape:
        return False, f"output shape {tuple(out.shape)}, expected {tuple(ref.shape)}"
    rn, on = np.isnan(ref), np.isnan(out)
    if not np.array_equal(rn, on):
        k = int((rn != on).sum())
        return False, f"NaN pattern differs at {k} position(s)"
    for sign, name in ((1, "+inf"), (-1, "-inf")):
        ri, oi = ref == sign * np.inf, out == sign * np.inf
        if not np.array_equal(ri, oi):
            return False, f"{name} pattern differs at {int((ri != oi).sum())} position(s)"
    fin = np.isfinite(ref)
    if not fin.any():
        return True, "same NaN/inf pattern (no finite values)"
    r, o = ref[fin], out[fin]
    scale = float(np.max(np.abs(r)))
    # 1e-6 of the output scale, with an absolute floor of 1e-10 so values that
    # are mathematically zero (rounding noise ~1e-13) are not judged relatively
    atol = max(1e-6 * scale, 1e-10)
    err = np.abs(o - r)
    ok = bool(np.all(err <= atol + 1e-5 * np.abs(r)))
    worst = float(err.max())
    rel = worst / scale if scale > 0 else worst
    if ok:
        return True, f"max error {worst:.1e} ({rel:.1e} of scale)"
    return False, f"max error {worst:.2e} ({rel:.1e} of scale); allowed 1e-5 relative"


# ------------------------------------------------------------------ timing
def _sample(fn, inputs, reps):
    t0 = time.perf_counter()
    with np.errstate(all="ignore"):
        for r in range(reps):
            fn(*inputs[r % len(inputs)])
    return (time.perf_counter() - t0) / reps


def race(fa, fb, inputs, samples=9, budget=0.01):
    """Median per-call time of fa and fb, measured in alternating order on
    rotating inputs (a cache keyed on the input cannot fake a speedup)."""
    for f in (fa, fb):
        for x in inputs:
            with np.errstate(all="ignore"):
                f(*x)
    ta = _sample(fa, inputs, 1)
    tb = _sample(fb, inputs, 1)
    ra = max(1, min(2000, int(budget / max(ta, 1e-7))))
    rb = max(1, min(2000, int(budget / max(tb, 1e-7))))
    sa, sb = [], []
    for s in range(samples):
        if s % 2 == 0:
            sa.append(_sample(fa, inputs, ra)); sb.append(_sample(fb, inputs, rb))
        else:
            sb.append(_sample(fb, inputs, rb)); sa.append(_sample(fa, inputs, ra))
    return float(np.median(sa)), float(np.median(sb)), sa, sb


def peak_kb(fn, args):
    tracemalloc.start()
    try:
        with np.errstate(all="ignore"):
            fn(*args)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return round(peak / 1024, 1)


# ------------------------------------------------------------------ modes
def mode_reference(job):
    fn = load_fn(job["reference"])
    checks = load_checks(job["checks"])
    outs = {}
    for i, (m, args) in enumerate(checks):
        try:
            out, dt = run_one(fn, fresh(args, m.get("layout", "C")))
            outs[f"r{i}"] = np.asarray(out, dtype=np.float64)
            emit({"type": "ref", "i": i, "ok": True, "ms": round(dt * 1000, 3)})
        except Exception as e:  # the original itself is undefined here
            emit({"type": "ref", "i": i, "ok": False, "error": f"{type(e).__name__}: {e}"})
    np.savez(job["ref_out"], **outs)
    timing = load_checks(job["timing_inputs"])
    np.savez(job["timing_ref"], **{f"t{k}": np.asarray(run_one(fn, fresh(a))[0], dtype=np.float64)
                                   for k, (_, a) in enumerate(timing)})

    # profile: per-shape timing of the original and where its time goes
    per_shape = []
    for m, args in checks:
        if m["group"] == "visible":
            ts = [run_one(fn, fresh(args))[1] for _ in range(3)]
            per_shape.append({"shape": m["shape"], "ms": round(float(np.median(ts)) * 1000, 3)})
    big = timing[0][1]
    ts = [run_one(fn, big)[1] for _ in range(2)]
    per_shape.append({"shape": timing[0][0]["shape"], "ms": round(float(min(ts)) * 1000, 3)})
    prof = cProfile.Profile()
    prof.enable()
    with np.errstate(all="ignore"):
        fn(*big)
    prof.disable()
    st = pstats.Stats(prof, stream=io.StringIO())
    total = st.total_tt or 1e-9
    rows = []
    for (file, line, func), (cc, nc, tt, ct, _) in st.stats.items():
        where = func if file.startswith("~") or file.startswith("<built") else f"{func} (line {line})"
        if file == "<candidate>":
            where = f"op() body, line {line}" if func == "op" else f"{func}() line {line}"
        rows.append({"where": where.replace("<", "").replace(">", ""), "calls": nc,
                     "self_ms": round(tt * 1000, 2), "share": round(tt / total, 3)})
    rows.sort(key=lambda r: -r["self_ms"])
    emit({"type": "profile", "per_shape": per_shape, "top": rows[:6],
          "total_ms": round(total * 1000, 2)})
    emit({"type": "done"})



def number(v):
    v = float(v)
    return v if math.isfinite(v) else ("NaN" if math.isnan(v) else str(v))


def evidence(args, ref, out, detail):
    """Diagnostic samples only. No additional calls to either operator."""
    data = {"inputs": [{"shape": list(a.shape), "values": [number(v) for v in a.flat[:1024]]}
                       for a in args], "expected": number(ref.flat[0]) if ref.size else "Empty",
            "actual": "No output", "reason": "The rewrite stopped before returning an answer."}
    if detail.startswith("crashed"):
        return data
    try:
        y = np.asarray(out, dtype=np.float64)
    except Exception:
        data.update(actual="Non-numeric", reason="The rewrite did not return numbers.")
        return data
    data["actual"] = number(y.flat[0]) if y.size else "Empty"
    if detail.startswith("modified"):
        data["reason"] = "The rewrite changed the input it was supposed to leave untouched."
    elif y.shape != ref.shape:
        data.update(reason="The rewrite returned the wrong output dimensions.",
                    expected=str(ref.shape), actual=str(y.shape))
    else:
        finite = np.isfinite(ref)
        scale = float(np.max(np.abs(ref[finite]), initial=0))
        with np.errstate(all="ignore"):
            mismatch = np.isnan(ref) != np.isnan(y)
            if not mismatch.any():
                mismatch = np.isposinf(ref) != np.isposinf(y)
            if not mismatch.any():
                mismatch = np.isneginf(ref) != np.isneginf(y)
            if not mismatch.any():
                mismatch = finite & (np.abs(y-ref) > max(1e-6*scale, 1e-10) + 1e-5*np.abs(ref))
        i = int(np.argmax(mismatch))
        a, b = ref.flat[i], y.flat[i]
        reason = "The rewrite missed the expected value by more than the allowed tolerance."
        if not np.isfinite(b) and np.isfinite(a):
            reason = "The rewrite returned an undefined value (NaN) instead of a number." if np.isnan(b) else "The rewrite returned infinity instead of a finite number."
        elif not np.isfinite(a):
            reason = "The rewrite handled an undefined or infinite result differently."
        data.update(position=[int(k) for k in np.unravel_index(i, ref.shape)],
                    expected=number(a), actual=number(b), reason=reason)
        if args[0].shape == ref.shape:
            data["at_input"] = number(args[0].flat[i])
    return data


def mode_candidate(job):
    try:
        fn = load_fn(job["candidate"])
    except Exception as e:
        emit({"type": "load_error", "error": f"{type(e).__name__}: {e}"})
        emit({"type": "done"})
        return
    checks = load_checks(job["checks"])
    ref = np.load(job["ref_out"], allow_pickle=False)
    all_ok = True
    for i, (m, args) in enumerate(checks):
        key = f"r{i}"
        if key not in ref.files:
            emit({"type": "check", "i": i, "status": "skip", "detail": "the original is undefined on this input"})
            continue
        inputs = fresh(args, m.get("layout", "C"))
        before = [a.copy() for a in inputs]
        try:
            out, dt = run_one(fn, inputs)
        except Exception as e:
            all_ok = False
            msg = {"type": "check", "i": i, "status": "fail", "detail": f"crashed: {type(e).__name__}: {str(e)[:160]}"}
            if m["group"] != "hidden":
                msg["evidence"] = evidence(before, ref[key], None, "crashed")
            emit(msg)
            continue
        for a, b in zip(inputs, before):
            if not np.array_equal(a, b, equal_nan=True):
                ok, detail = False, "modified its input array (side effect)"
                break
        else:
            ok, detail = compare(ref[key], out)
        all_ok &= ok
        msg = {"type": "check", "i": i, "status": "pass" if ok else "fail", "detail": detail,
               "ms": round(dt * 1000, 3)}
        if not ok and m["group"] != "hidden":
            msg["evidence"] = evidence(before, ref[key], out, detail)
        emit(msg)

    if not all_ok:
        emit({"type": "done", "passed": False})
        return

    # timing on 3 fresh inputs of the timing shape, original vs candidate
    timing = load_checks(job["timing_inputs"])
    tin = [t[1] for t in timing]
    tref = np.load(job["timing_ref"], allow_pickle=False)
    reference = load_fn(job["reference"])
    control_twin = load_fn(job["reference"])
    t_ref, t_cand, sa, sb = race(reference, fn, tin)
    c_a, c_b, _, _ = race(reference, control_twin, tin)
    remeasured = False
    if c_b > 0 and not (0.9 <= c_a / c_b <= 1.1):
        # the machine was noisy: measure everything once more, with more samples
        remeasured = True
        t_ref, t_cand, sa, sb = race(reference, fn, tin, samples=15)
        c_a, c_b, _, _ = race(reference, control_twin, tin, samples=15)
    # answers must stay right on the data that was timed
    fresh_ok, fresh_detail = True, "all 3 timing inputs match the original"
    sample = None
    for k, x in enumerate(tin):
        with np.errstate(all="ignore"):
            out = fn(*fresh(x))
        ok, detail = compare(tref[f"t{k}"], out)
        if not ok:
            sample = evidence(x, tref[f"t{k}"], out, detail)
            fresh_ok, fresh_detail = False, f"timing input {k + 1}: {detail}"
            break
    emit({"type": "timing_check", "status": "pass" if fresh_ok else "fail", "detail": fresh_detail, "evidence": sample})
    mem_ref = peak_kb(reference, tin[0])
    mem_cand = peak_kb(fn, tin[0])
    emit({"type": "timing",
          "original_ms": round(t_ref * 1000, 4), "candidate_ms": round(t_cand * 1000, 4),
          "speedup": round(t_ref / t_cand, 2) if t_cand > 0 else None,
          "control_ratio": round(c_a / c_b, 3) if c_b > 0 else None,
          "samples_original_ms": [round(s * 1000, 4) for s in sa],
          "samples_candidate_ms": [round(s * 1000, 4) for s in sb],
          "memory_original_kb": mem_ref, "memory_candidate_kb": mem_cand,
          "remeasured": remeasured})
    emit({"type": "done", "passed": fresh_ok})


def main():
    with open(sys.argv[1], encoding="utf-8") as f:
        job = json.load(f)
    try:
        {"reference": mode_reference, "candidate": mode_candidate}[job["mode"]](job)
    except Exception as e:
        emit({"type": "worker_error", "error": f"{type(e).__name__}: {str(e)[:300]}"})
        emit({"type": "done", "passed": False})


if __name__ == "__main__":
    main()
