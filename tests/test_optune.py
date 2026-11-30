import pytest
from optune import config, pipeline
from optune.agnes import AgnesClient, AgnesError
from optune.mock import MockTransport
from optune.screen import screen


@pytest.fixture(autouse=True)
def runs_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(config, "PROVIDER", "agnes")  # tests never inherit a dev provider from .env


def client(**kw):
    t = MockTransport(**kw)
    return AgnesClient(transport=t, api_key="test", rpm=100000, backoff_base=0.001)


def test_happy_path_reaches_review_with_control_near_one():
    r = pipeline.run("softmax", client=client())
    assert r["status"] == "awaiting_review"
    assert r["attempts"][-1]["gate"]["passed"]
    assert 0.8 < r["evidence"]["control_ratio"] < 1.25
    assert r["evidence"]["speedup"] > 1.5


def test_red_team_catches_overflow_and_retry_repairs_it():
    r = pipeline.run("softmax", client=client(mode="buggy_then_good"))
    assert not r["attempts"][0]["gate"]["passed"]
    assert any(x["group"] == "attack" and x["status"] == "fail" for x in r["attempts"][0]["gate"]["results"])
    assert r["attempts"][-1]["gate"]["passed"] and r["status"] == "awaiting_review"


def test_hidden_shapes_catch_overfitting_candidate():
    r = pipeline.run("softmax", client=client(mode="cheat_then_good"))
    first = r["attempts"][0]["gate"]
    assert not first["passed"]
    assert first["counts"]["visible"][0] == first["counts"]["visible"][1]  # looks fine on seen shapes
    assert first["counts"]["hidden"][0] < first["counts"]["hidden"][1]     # fails on hidden shapes


def test_no_attempt_passes_gives_failed_gate_not_a_fake_result():
    r = pipeline.run("softmax", client=client(bad_calls={i: "buggy" for i in range(1, 12)}))
    assert r["status"] == "failed_gate" and "evidence" not in r


def test_retries_on_429_and_503_then_succeeds():
    c = client(script=[429, 503, 200, 200])
    r = pipeline.run("softmax", client=c)
    assert r["status"] == "awaiting_review"
    assert c.stats["retries"] >= 2 and any("HTTP 429" in e for e in c.events)


def test_persistent_503_ends_in_clear_failure_state():
    c = client(always=503)
    r = pipeline.run("softmax", client=c)
    assert r["status"] == "agnes_unavailable" and "fabricated" in r["message"]
    assert c.stats["retries"] == c.max_retries  # bounded


def test_bad_key_is_not_retried():
    c = client(always=401)
    r = pipeline.run("softmax", client=c)
    assert r["status"] == "agnes_unavailable" and c.stats["retries"] == 0


def test_invalid_input_never_reaches_agnes():
    c = client()
    assert pipeline.run("nonexistent", client=c)["status"] == "invalid_input"
    r = pipeline.run(code="import os\ndef f(x):\n    return x\n", client=c)
    assert r["status"] == "invalid_input" and "banned import" in r["message"]
    assert c.stats["calls"] == 0


@pytest.mark.parametrize("code,expect", [
    ("", "empty"), ("def g(x): return x", "define"), ("import subprocess\ndef f(x): return x", "banned"),
    ("def f(x): return eval('1')", "banned call"), ("def f(x:", "syntax")])
def test_screen_blocks(code, expect):
    assert expect in screen(code)


def test_approve_writes_report_and_revise_reruns():
    r = pipeline.run("rms_norm", client=client())
    out = pipeline.review(r["id"], "revise", "try another way", client=client())
    assert out["parent"] == r["id"] and out["status"] == "awaiting_review"
    done = pipeline.review(out["id"], "approve")
    assert done["status"] == "approved" and (config.RUNS_DIR / f"{out['id']}.md").exists()


@pytest.mark.parametrize("op", ["softmax", "log_softmax", "layer_norm", "rms_norm", "gelu"])
def test_all_five_operators_pass(op):
    r = pipeline.run(op, client=client())
    assert r["status"] == "awaiting_review", r["message"]


def test_image_explainer_is_optional_and_returns_bytes():
    assert client().explainer_image("diagram")


def test_server_endpoints_with_mock(monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setattr(config, "MOCK", True)
    from optune import server
    c = TestClient(server.app)
    assert c.get("/").status_code == 200
    assert "softmax" in c.get("/api/ops").json()["operators"]
    assert c.post("/api/run", json={}).status_code == 400
    r = c.post("/api/run", json={"op": "softmax", "simulate": "429"}).json()
    assert r["status"] == "awaiting_review" and r["metrics"]["retries"] >= 1
    d = c.post("/api/run", json={"op": "softmax", "simulate": "down"}).json()
    assert d["status"] == "agnes_unavailable"
    a = c.post(f"/api/runs/{r['id']}/review", json={"decision": "approve"}).json()
    assert a["status"] == "approved"
    assert c.post(f"/api/runs/{r['id']}/review", json={"decision": "approve"}).status_code == 400


# ---- provider switch (agnes default, groq/nvidia = temporary dev backends) ----------------------
def test_provider_defaults_to_agnes(monkeypatch):
    monkeypatch.setattr(config, "PROVIDER", "agnes")
    c = AgnesClient(transport=MockTransport(), api_key="k")
    assert c.provider == "agnes" and c.model == config.AGNES_MODEL and c.base_url == config.AGNES_BASE_URL.rstrip("/")
    assert not config.is_dev()


@pytest.mark.parametrize("prov,url,model", [
    ("groq", "https://api.groq.com/openai/v1", "openai/gpt-oss-120b"),
    ("nvidia", "https://integrate.api.nvidia.com/v1", "meta/llama-3.3-70b-instruct")])
def test_dev_provider_settings(monkeypatch, prov, url, model):
    monkeypatch.setattr(config, "PROVIDER", prov)
    monkeypatch.setattr(config, "DEV_LLM_API_KEY", "devkey")
    monkeypatch.setattr(config, "DEV_LLM_MODEL", "")
    c = AgnesClient(transport=MockTransport())
    assert (c.provider, c.base_url, c.model, c.api_key) == (prov, url, model, "devkey")


def test_dev_run_is_labelled_and_explainer_skipped(monkeypatch):
    monkeypatch.setattr(config, "PROVIDER", "groq")
    c = AgnesClient(transport=MockTransport(), api_key="test", rpm=100000, backoff_base=0.001)
    r = pipeline.run("softmax", client=c)
    assert r["provider"] == "groq" and r["provenance"]["provider"] == "groq"
    assert r["model"] == "openai/gpt-oss-120b"
    assert "NOT AGNES" in r["dev_warning"]
    saved = pipeline.load(r["id"])
    assert saved["provider"] == "groq" and "NOT AGNES" in saved["dev_warning"]
    a = pipeline.review(r["id"], "approve")
    assert "NOT AGNES" in pipeline.report_md(a)
    with pytest.raises(AgnesError):
        c.explainer_image("diagram")


def test_agnes_run_has_no_dev_warning():
    r = pipeline.run("softmax", client=client())
    assert r["provider"] == "agnes" and "dev_warning" not in r


def test_server_shows_dev_banner_and_skips_explainer(monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setattr(config, "MOCK", True)
    monkeypatch.setattr(config, "PROVIDER", "groq")
    from optune import server
    c = TestClient(server.app)
    ops = c.get("/api/ops").json()
    assert ops["provider"] == "groq" and "NOT AGNES" in ops["dev_warning"]
    r = c.post("/api/run", json={"op": "softmax"}).json()
    assert r["provider"] == "groq"
    ex = c.post(f"/api/runs/{r['id']}/explainer").json()
    assert ex["ok"] is False and "Agnes-only" in ex["message"]


# ---- live-path robustness (found on the dev backend with a reasoning model) ---------------------
class _EmptyRedTeam(MockTransport):
    """Red Team reply is empty and cut off at max_tokens every time (reasoning model ran out of budget)."""
    def post(self, url, headers, payload, timeout):
        if "TASK:red_team" in payload["messages"][1]["content"]:
            return 200, {}, {"choices": [{"message": {"content": ""}, "finish_reason": "length"}],
                             "usage": {"prompt_tokens": 10, "completion_tokens": payload["max_tokens"]}}
        return super().post(url, headers, payload, timeout)


def test_empty_red_team_never_gives_a_zero_attack_pass():
    c = AgnesClient(transport=_EmptyRedTeam(), api_key="t", rpm=100000, backoff_base=0.001)
    r = pipeline.run("softmax", client=c)
    g = r["attempts"][-1]["gate"]
    assert g["counts"]["attack"][1] >= 5
    assert all(a.get("source") == "fallback" for a in r["attempts"][-1]["red_team"])
    assert any("fallback" in e for e in r["api_events"])
    assert any("retrying once" in e for e in r["api_events"])


def test_non_ascii_candidate_code_is_handled():
    from optune import gate
    from optune.operators import get_spec
    spec = get_spec("softmax")
    code = "import numpy as np\n# numerically‑stable softmax — µ\ndef f(x):\n    m = x.max(axis=-1, keepdims=True)\n    e = np.exp(x - m)\n    return e / e.sum(axis=-1, keepdims=True)\n"
    assert gate.run_gate(spec, code, spec["code"], [{"kind": "huge"}])["passed"]
