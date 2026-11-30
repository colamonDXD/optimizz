"""Runs inside a separate Python process (the sandbox). Loads a module from a file, runs f on inputs,
saves outputs, and measures median warm time and peak memory. Never receives the API key."""
import json
import statistics
import sys
import time
import tracemalloc
import importlib.util
import numpy as np


def load(path):
    spec = importlib.util.spec_from_file_location("cand", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.f


def main():
    code_path, in_path, out_path, mode, reps = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5])
    f = load(code_path)
    data = np.load(in_path)
    keys = sorted(data.files)
    result, report = {}, {}
    if mode == "check":
        for k in keys:
            try:
                result[k] = np.asarray(f(data[k].copy()))
                report[k] = "ok"
            except Exception as e:  # candidate raised
                report[k] = "error: " + type(e).__name__ + ": " + str(e)[:120]
        np.savez(out_path, **result)
    else:  # time
        x = data[keys[0]]
        for _ in range(3):
            f(x.copy())
        times = []
        for _ in range(reps):
            xc = x.copy()
            t = time.perf_counter()
            f(xc)
            times.append(time.perf_counter() - t)
        tracemalloc.start()
        f(x.copy())
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        report = {"median_s": statistics.median(times), "peak_bytes": peak}
    print(json.dumps(report))


if __name__ == "__main__":
    main()
