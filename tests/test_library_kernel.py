"""A legitimate SciPy library rewrite must run inside the sandbox and pass."""
from server.gate import Gate
from server.ops import REGISTRY


def test_cumulative_trapezoid_passes_the_gate():
    op = REGISTRY["trapezoid_integral"]
    g = Gate(op, seed=11)
    g.prepare()
    g.run_reference(lambda e: None)
    code = ("import numpy as np\nfrom scipy.integrate import cumulative_trapezoid\n"
            "def op(y):\n    y = np.asarray(y, dtype=np.float64)\n"
            "    return cumulative_trapezoid(y, dx=0.01, axis=1, initial=0.0)\n")
    r = g.run_candidate(code, lambda e: None)
    g.close()
    assert r["error"] is None, r["error"]
    assert r["passed"], [(c["label"], c.get("detail")) for c in r["checks"] if c["status"] == "fail"]
