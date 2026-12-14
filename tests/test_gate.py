"""The gate itself: a flawed rewrite must fail, a correct one must pass, and
hidden shapes must never appear in the public check list."""
import pytest

from server.gate import Gate
from server.ops import REGISTRY


@pytest.fixture(scope="module")
def softmax_gate():
    g = Gate(REGISTRY["softmax"], seed=7)
    g.prepare()
    g.run_reference(lambda e: None)
    yield g
    g.close()


def test_public_checks_hide_hidden_shapes(softmax_gate):
    hidden = [c for c in softmax_gate.checks if c["group"] == "hidden"]
    assert len(hidden) == 3
    for c in hidden:
        assert "shape" not in c or c.get("shape") is None
        for s in softmax_gate.hidden_shapes():
            assert "×".join(map(str, s)) not in c["label"]


def test_flawed_softmax_fails_on_huge_values(softmax_gate):
    flawed = REGISTRY["softmax"].candidates[0].code
    r = softmax_gate.run_candidate(flawed, lambda e: None)
    assert not r["passed"]
    failed = {c["attack"] for c in r["checks"] if c["status"] == "fail" and c.get("attack")}
    assert "huge" in failed


def test_correct_softmax_passes_and_is_faster(softmax_gate):
    good = REGISTRY["softmax"].candidates[1].code
    r = softmax_gate.run_candidate(good, lambda e: None)
    assert r["passed"], [c for c in r["checks"] if c["status"] == "fail"]
    t = r["timing"]
    assert t["speedup"] > 2
    assert 0.8 < t["control_ratio"] < 1.25


def test_input_mutation_is_caught(softmax_gate):
    code = ("import numpy as np\n"
            "def op(x):\n"
            "    x -= x.max(axis=1, keepdims=True)\n"
            "    np.exp(x, out=x)\n"
            "    x /= x.sum(axis=1, keepdims=True)\n"
            "    return x\n")
    r = softmax_gate.run_candidate(code, lambda e: None)
    assert not r["passed"]


def test_cached_answer_cannot_win(softmax_gate):
    # returns a constant-shaped array of the right size but wrong values
    code = "import numpy as np\ndef op(x):\n    return np.full(x.shape, 1.0 / x.shape[1])\n"
    r = softmax_gate.run_candidate(code, lambda e: None)
    assert not r["passed"]

def test_failure_evidence(softmax_gate):
    import json
    r = softmax_gate.run_candidate(REGISTRY["softmax"].candidates[0].code, lambda e: None)
    c = next(c for c in r["checks"] if c["attack"] == "huge")
    e = c["evidence"]
    assert e["actual"] == "NaN" and e["expected"] != "NaN"
    assert e["inputs"][0]["values"] and e["position"] and e["reason"]
    json.dumps(r, allow_nan=False)
    bad = softmax_gate.run_candidate("def op(x):\n    return 0", lambda e: None)
    for check in bad["checks"]:
        if check["group"] == "hidden":
            assert "evidence" not in check and "(" not in check["detail"]
