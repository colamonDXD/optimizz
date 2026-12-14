"""The gate: builds every test input with trusted code, then runs the original
and each candidate in a separate sandbox process and streams the verdicts.

Check groups
  visible   2 shapes the proposer is shown
  hidden    3 shapes drawn per run from a pool and never shown to the proposer or the UI
  attack    12-14 code-built adversarial inputs (see ops.base.ATTACK_INFO)
  timing    the answers must stay right on the exact data that was timed
"""
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import numpy as np

from .ops import ATTACK_INFO, attack_plan, build_attack

WORKER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sandbox", "worker.py")
REFERENCE_TIMEOUT = 150
CANDIDATE_TIMEOUT = 150


def _shape_label(shape):
    return "×".join(str(s) for s in shape)


class Gate:
    def __init__(self, op, seed, reference_code=None):
        self.op = op
        self.seed = int(seed)
        self.reference = reference_code or op.reference
        self.dir = tempfile.mkdtemp(prefix="optune_")
        self.checks = []          # public metadata, one per check
        self._hidden_shapes = []  # never leaves the server
        self.ref_ok = {}
        self.profile = None

    # ------------------------------------------------------------ inputs
    def prepare(self):
        rng = np.random.default_rng(self.seed)
        op = self.op
        arrays, meta = {}, []

        def add(group, label, primary, layout="C", attack=None):
            args = op.make(rng, primary)
            i = len(meta)
            for k, a in enumerate(args):
                arrays[f"c{i}_a{k}"] = np.ascontiguousarray(a)
            meta.append({"group": group, "label": label, "shape": list(primary.shape),
                         "layout": layout, "nargs": len(args), "attack": attack})

        for s in op.visible:
            add("visible", f"Visible shape {_shape_label(s)}", rng.standard_normal(s))
        pool = list(op.hidden_pool)
        picks = rng.choice(len(pool), size=3, replace=False)
        for n, idx in enumerate(picks, 1):
            s = tuple(pool[int(idx)])
            self._hidden_shapes.append(s)
            add("hidden", f"Hidden shape #{n}", rng.standard_normal(s))
        for kind in attack_plan(op):
            x = build_attack(op, kind, rng)
            layout = "strided" if kind == "strided" else "fortran" if kind == "fortran" else "C"
            add("attack", kind.replace("_", " ").capitalize(), np.array(x), layout, kind)

        arrays["__meta__"] = np.array(json.dumps(meta))
        np.savez(self._p("checks.npz"), **arrays)

        t_arrays, t_meta = {}, []
        for k in range(3):
            args = op.make(rng, rng.standard_normal(op.timing))
            for j, a in enumerate(args):
                t_arrays[f"c{k}_a{j}"] = a
            t_meta.append({"group": "timing", "shape": list(op.timing), "nargs": len(args), "layout": "C"})
        t_arrays["__meta__"] = np.array(json.dumps(t_meta))
        np.savez(self._p("timing.npz"), **t_arrays)

        for i, m in enumerate(meta):
            pub = {"i": i, "group": m["group"], "label": m["label"], "attack": m["attack"]}
            if m["group"] != "hidden":
                pub["shape"] = m["shape"]
            if m["attack"]:
                pub["why"] = ATTACK_INFO.get(m["attack"], "")
            self.checks.append(pub)
        self.checks.append({"i": len(meta), "group": "timing", "label": "Correct on the timed data",
                            "attack": None, "why": "Re-checks the answers on the 3 inputs used for timing, so a cached or stale answer cannot win the race."})
        return self.checks

    def hidden_shapes(self):
        return [list(s) for s in self._hidden_shapes]

    def _p(self, name):
        return os.path.join(self.dir, name)

    # ------------------------------------------------------------ process
    def _run_worker(self, job, on_line, timeout):
        path = self._p(f"job_{job['mode']}_{time.time_ns()}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(job, f)
        env = {"PYTHONIOENCODING": "utf-8", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1",
               "MKL_NUM_THREADS": "1", "TEMP": self.dir, "TMP": self.dir}
        for k in ("SYSTEMROOT", "WINDIR", "PATH"):
            if k in os.environ:
                env[k] = os.environ[k]
        proc = subprocess.Popen([sys.executable, "-I", WORKER, path], cwd=self.dir, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                encoding="utf-8")
        q = queue.Queue()

        def pump():
            for line in proc.stdout:
                q.put(line)
            q.put(None)

        threading.Thread(target=pump, daemon=True).start()
        deadline = time.monotonic() + timeout
        timed_out = False
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                proc.kill()
                break
            try:
                line = q.get(timeout=min(remaining, 0.5))
            except queue.Empty:
                continue
            if line is None:
                break
            line = line.strip()
            if not line:
                continue
            try:
                on_line(json.loads(line))
            except json.JSONDecodeError:
                pass
        proc.wait(timeout=10)
        err = proc.stderr.read()[-800:] if proc.stderr else ""
        return timed_out, proc.returncode, err

    # ------------------------------------------------------------ stages
    def run_reference(self, emit):
        """Run the original on every check and profile it."""
        def on(msg):
            if msg["type"] == "ref":
                self.ref_ok[msg["i"]] = msg["ok"]
            elif msg["type"] == "profile":
                self.profile = msg
            elif msg["type"] == "worker_error":
                emit({"type": "error", "detail": "the original failed: " + msg["error"]})
        job = {"mode": "reference", "reference": self.reference,
               "checks": self._p("checks.npz"), "timing_inputs": self._p("timing.npz"),
               "ref_out": self._p("ref.npz"), "timing_ref": self._p("timing_ref.npz")}
        timed_out, rc, err = self._run_worker(job, on, REFERENCE_TIMEOUT)
        if timed_out:
            raise RuntimeError(f"the original took longer than {REFERENCE_TIMEOUT}s on the test inputs")
        if self.profile is None:
            raise RuntimeError("the original could not be run: " + (err.strip().splitlines() or ["unknown error"])[-1])
        return self.profile

    def run_candidate(self, code, emit):
        """Gate one candidate. emit() receives each check as it finishes."""
        result = {"checks": [], "timing": None, "error": None, "passed": False}
        n_regular = len(self.checks) - 1

        def on(msg):
            t = msg["type"]
            if t == "check":
                c = dict(self.checks[msg["i"]], status=msg["status"], detail=msg["detail"])
                if c["group"] == "hidden" and c["status"] == "fail":
                    c["detail"] = "The rewrite failed on a private input."
                elif c["status"] == "fail" and msg.get("evidence"):
                    c["evidence"] = msg["evidence"]
                result["checks"].append(c)
                emit({"type": "check", "check": c})
            elif t == "timing_check":
                c = dict(self.checks[n_regular], status=msg["status"], detail=msg["detail"])
                if c["group"] == "hidden" and c["status"] == "fail":
                    c["detail"] = "The rewrite failed on a private input."
                elif c["status"] == "fail" and msg.get("evidence"):
                    c["evidence"] = msg["evidence"]
                result["checks"].append(c)
                emit({"type": "check", "check": c})
            elif t == "timing":
                result["timing"] = {k: v for k, v in msg.items() if k != "type"}
            elif t in ("load_error", "worker_error"):
                result["error"] = msg["error"]
            elif t == "done":
                result["passed"] = bool(msg.get("passed")) and result["error"] is None

        job = {"mode": "candidate", "candidate": code, "reference": self.reference,
               "checks": self._p("checks.npz"), "ref_out": self._p("ref.npz"),
               "timing_inputs": self._p("timing.npz"), "timing_ref": self._p("timing_ref.npz")}
        timed_out, rc, err = self._run_worker(job, on, CANDIDATE_TIMEOUT)
        if timed_out:
            result["error"] = f"timed out after {CANDIDATE_TIMEOUT}s"
            result["passed"] = False
        elif rc not in (0, None) and not result["error"]:
            result["error"] = "sandbox process failed: " + ((err.strip().splitlines() or ["exit " + str(rc)])[-1])
            result["passed"] = False
        if result["passed"] and not result["timing"]:
            result["passed"] = False
            result["error"] = "no timing was recorded"
        return result

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)
