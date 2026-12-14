from fastapi.testclient import TestClient

from server import config, main


def test_public_demo_refuses_visitor_code(monkeypatch):
    monkeypatch.setattr(config, "PUBLIC", True)
    monkeypatch.setenv("AGNES_API_KEY", "not-a-real-key")
    c = TestClient(main.app)
    code = "def op(x):\n    return x"
    assert config.api_key() == ""
    assert c.post("/api/runs", json={"custom_code": code, "template": "softmax"}).status_code == 403
    assert c.post("/api/verify", json={"original": code, "rewrites": [], "template": "softmax"}).status_code == 403
    assert c.post("/api/mode", json={"mode": "live"}).status_code == 403
    assert c.post("/api/suite").status_code == 403
    assert c.delete("/api/runs/x").status_code == 403
