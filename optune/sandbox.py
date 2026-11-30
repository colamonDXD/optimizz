"""Sandbox: candidate code runs in a separate process with a time limit and an empty environment
(no API key, no inherited secrets). This is process isolation, not a security boundary: demo use only."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

RUNNER = str(Path(__file__).with_name("runner.py"))
TIME_LIMIT_S = 30


class SandboxError(Exception):
    pass


def _run(code, arrays, mode, reps=15):
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "cand.py").write_text(code, encoding="utf-8")
        np.savez(d / "in.npz", **arrays)
        env = {"PATH": "/usr/bin:/bin", "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "PYTHONIOENCODING": "utf-8"}
        try:
            p = subprocess.run([sys.executable, "-I", RUNNER, str(d / "cand.py"), str(d / "in.npz"),
                                str(d / "out.npz"), mode, str(reps)],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIME_LIMIT_S, env=env, cwd=str(d))
        except subprocess.TimeoutExpired:
            raise SandboxError(f"timeout after {TIME_LIMIT_S}s")
        if p.returncode != 0:
            raise SandboxError("crashed: " + (p.stderr.strip().splitlines() or ["unknown"])[-1][:200])
        report = json.loads(p.stdout.strip().splitlines()[-1])
        outputs = {}
        if mode == "check":
            with np.load(d / "out.npz") as o:  # close the file so Windows can delete the temp dir
                outputs = {k: o[k] for k in o.files}
        return report, outputs


def run_check(code, arrays):
    """Returns (per-input status, per-input outputs)."""
    return _run(code, arrays, "check")


def run_timing(code, x, reps=15):
    report, _ = _run(code, {"x": x}, "time", reps)
    return report
