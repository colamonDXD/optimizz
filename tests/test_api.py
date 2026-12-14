"""End-to-end through the HTTP API in offline-replay mode."""
import time

import pytest
from fastapi.testclient import TestClient

from server.main import app

ORIGIN = {"origin": "http://testserver"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def wait_done(client, run_id, timeout=240):
    t0 = time.time()
    while time.time() - t0 < timeout:
        d = client.get(f"/api/runs/{run_id}").json()
        if d["status"] not in ("queued", "running"):
            return d
        time.sleep(0.5)
    raise AssertionError("run did not finish")


def test_health_and_operators(client):
    assert client.get("/api/health").json()["ok"] is True
    ops = client.get("/api/operators").json()["operators"]
    assert len(ops) == 13
    assert all("reference" in o and "candidates" not in o for o in ops)


def test_status_never_leaks_the_key(client):
    s = client.get("/api/status").text
    assert "AGNES_API_KEY" not in s
    assert s.count("sk-") == 0


def test_cross_origin_post_is_blocked(client):
    r = client.post("/api/runs", json={"operator_id": "softmax"}, headers={"origin": "http://evil.example"})
    assert r.status_code == 403


def test_unknown_operator_is_rejected(client):
    assert client.post("/api/runs", json={"operator_id": "nope"}, headers=ORIGIN).status_code == 400


def test_offline_run_review_and_export(client):
    run = client.post("/api/runs", json={"operator_id": "layer_norm"}, headers=ORIGIN).json()
    d = wait_done(client, run["id"])
    assert d["status"] == "awaiting_review"
    assert d["mode"] == "mock"
    assert "hidden_shapes" not in d and "seed" not in d
    assert not d["attempts"][0]["passed"]          # the one-pass-variance rewrite is caught
    assert d["winner"] is not None and d["best_speedup"] > 1
    assert d["comparison"]["spans"] and d["comparison"]["removed"] > 0
    assert "Code changes" in client.get("/api/runs/" + d["id"] + "/report.md").text
    # nothing ships before a human approves
    assert client.get(f"/api/runs/{run['id']}/winner.py").status_code == 400
    r = client.post(f"/api/runs/{run['id']}/review", json={"decision": "approve", "note": "ok"}, headers=ORIGIN)
    assert r.status_code == 200
    py = client.get(f"/api/runs/{run['id']}/winner.py")
    assert py.status_code == 200 and "def op" in py.text
    md = client.get(f"/api/runs/{run['id']}/report.md")
    assert md.status_code == 200 and "layer" in md.text.lower()


def test_verify_mode_needs_no_ai(client):
    body = {
        "original": "import numpy as np\ndef op(x):\n    out = np.empty_like(x)\n    for i in range(x.shape[0]):\n        out[i] = x[i] * 2.0\n    return out\n",
        "rewrites": [{"name": "wrong", "code": "def op(x):\n    return x * 3.0\n"},
                     {"name": "right", "code": "def op(x):\n    return x * 2.0\n"}],
        "template": "gelu", "name": "double",
    }
    run = client.post("/api/verify", json=body, headers=ORIGIN).json()
    d = wait_done(client, run["id"])
    assert d["mode"] == "user"
    assert [a["passed"] for a in d["attempts"]] == [False, True]
    assert all(not a.get("feedback_received") for a in d["attempts"])


def test_unsafe_rewrite_never_runs(client):
    body = {"original": "def op(x):\n    return x + 1.0\n",
            "rewrites": [{"name": "bad", "code": "import os\ndef op(x):\n    os.remove('x')\n    return x + 1.0\n"}],
            "template": "gelu", "name": "unsafe"}
    run = client.post("/api/verify", json=body, headers=ORIGIN).json()
    d = wait_done(client, run["id"])
    a = d["attempts"][0]
    assert not a["passed"] and a["screen"] and not a["checks"]


def test_spa_routes_and_404(client):
    assert client.get("/studio").status_code == 200
    assert client.get("/run/abc").status_code == 200
    assert client.get("/no-such-page").status_code == 404
    h = client.get("/").headers
    assert "script-src 'self'" in h.get("content-security-policy", "")

def test_interactive_home_assets(client):
    html = client.get("/").text
    assert "/assets/css/vista.css" in html
    for asset in ("js/silicon.js", "css/vista.css", "valley.png"):
        assert client.get("/assets/" + asset).status_code == 200
    assert any(op["id"] == "softmax" for op in client.get("/api/operators").json()["operators"])


