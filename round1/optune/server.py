"""FastAPI app. The Agnes key is read here, server-side; the browser never sees it."""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from . import config, pipeline
from .agnes import AgnesClient, AgnesError, RequestsTransport
from .mock import MockTransport
from .operators import OPERATORS

app = FastAPI(title="OpTune")
WEB = Path(__file__).resolve().parent.parent / "web"


class FaultTransport:
    """Demo helper: fails the first N calls with a given HTTP status, then passes through.
    The UI labels this 'simulated API failure' so it is never mistaken for a real outage."""

    def __init__(self, inner, status, n):
        self.inner, self.status, self.n = inner, status, n

    def post(self, *a, **k):
        if self.n > 0:
            self.n -= 1
            return self.status, ({"Retry-After": "1"} if self.status == 429 else {}), {"error": "simulated"}
        return self.inner.post(*a, **k)


def make_client(simulate=None):
    inner = MockTransport() if config.MOCK else RequestsTransport()
    if simulate in ("429", "503"):
        inner = FaultTransport(inner, int(simulate), 2)
    elif simulate == "down":
        inner = FaultTransport(inner, 503, 999)
    _, _, _, key = config.llm_settings()
    return AgnesClient(transport=inner, api_key=key or ("mock" if config.MOCK else ""))


class RunReq(BaseModel):
    op: str | None = None
    code: str | None = None
    simulate: str | None = None  # "429" | "503" | "down" (demo only)


class ReviewReq(BaseModel):
    decision: str
    note: str = ""
    simulate: str | None = None


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


@app.get("/api/ops")
def ops():
    provider, _, model, key = config.llm_settings()
    return {"operators": list(OPERATORS), "mock": config.MOCK, "model": model, "provider": provider,
            "dev_warning": config.dev_warning(provider) if config.is_dev(provider) else None,
            "key_configured": bool(key)}


@app.post("/api/run")
def run(req: RunReq):
    if not req.op and not req.code:
        raise HTTPException(400, "Choose an operator or paste code")
    return pipeline.run(op=req.op, code=req.code, client=make_client(req.simulate))


@app.get("/api/runs")
def runs():
    return pipeline.list_runs()


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    r = pipeline.load(run_id)
    if r is None:
        raise HTTPException(404, "run not found")
    return r


@app.post("/api/runs/{run_id}/review")
def review(run_id: str, req: ReviewReq):
    try:
        out = pipeline.review(run_id, req.decision, req.note, client=make_client(req.simulate))
    except ValueError as e:
        raise HTTPException(400, str(e))
    if out is None:
        raise HTTPException(404, "run not found")
    return out


@app.post("/api/runs/{run_id}/explainer")
def explainer(run_id: str):
    """Optional: Agnes Image draws a plain-language explainer. Labelled AI-generated; never evidence."""
    r = pipeline.load(run_id)
    if r is None or "evidence" not in r:
        raise HTTPException(404, "no evidence for this run")
    if config.is_dev():
        return {"ok": False, "message": "Explainer picture is Agnes-only; skipped on " + config.dev_warning()}
    client = make_client()
    try:
        png = client.explainer_image(f"Simple flat diagram explaining why a vectorized {r['op']} operator is faster than a Python loop over rows. No text.")
    except AgnesError as e:
        return JSONResponse({"ok": False, "message": e.message}, status_code=200)
    if not png:
        return {"ok": False, "message": "image model returned no image"}
    p = Path(config.RUNS_DIR) / f"{run_id}_explainer.png"
    p.write_bytes(png)
    return {"ok": True, "url": f"/api/runs/{run_id}/explainer.png", "label": "AI-generated illustration, not evidence"}


@app.get("/api/runs/{run_id}/explainer.png")
def explainer_png(run_id: str):
    p = Path(config.RUNS_DIR) / f"{run_id}_explainer.png"
    if not run_id.isalnum() or not p.exists():
        raise HTTPException(404)
    return FileResponse(p, media_type="image/png")
