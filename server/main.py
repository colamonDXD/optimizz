"""OpTune HTTP API and web server.

Run:  python -m uvicorn server.main:app --port 8000
"""
import asyncio
import json
import os
import statistics
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config, pipeline, reports, store
from .ops import ALL, ATTACK_INFO, REGISTRY, STRATEGIES
from .pipeline import BUS, STATUS_DONE
from .comparison import winning_changes
from .diagnose import diagnose

store.init()
app = FastAPI(title="OpTune", version="2.0", docs_url="/api/swagger", redoc_url=None)

MAX_BODY = 200_000
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'")


PUBLIC_OFF = "Turned off in the public demo. Run OpTune on your own computer to use this."


def _public_allows(method, path):
    """Allow-list: anything new that writes is blocked until it is added here."""
    return method == "POST" and (path in ("/api/runs", "/api/diagnose")
                                 or (path.startswith("/api/runs/") and path.endswith("/review")))


@app.middleware("http")
async def guard(request: Request, call_next):
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > MAX_BODY:
        return JSONResponse({"detail": "request too large"}, status_code=413)
    if request.method in ("POST", "DELETE", "PUT"):
        origin = request.headers.get("origin")
        host = request.headers.get("host", "")
        if origin and origin.split("://", 1)[-1] != host:
            return JSONResponse({"detail": "cross-origin request blocked"}, status_code=403)
        if config.PUBLIC and not _public_allows(request.method, request.url.path):
            return JSONResponse({"detail": PUBLIC_OFF}, status_code=403)
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Content-Security-Policy"] = CSP
    return resp


# ------------------------------------------------------------------ status
@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/status")
def status():
    return {"mode": "live" if config.live() else "mock", "requested_mode": config.requested_mode(),
            "key_configured": bool(config.api_key()), "model": config.AGNES_MODEL,
            "base_url": config.AGNES_BASE_URL, "queue": pipeline.queue_size(),
            "price_per_million": {"input": config.PRICE_IN, "output": config.PRICE_OUT}}


class ModeIn(BaseModel):
    mode: str


@app.post("/api/mode")
def set_mode(body: ModeIn):
    try:
        config.set_mode(body.mode)
    except ValueError as e:
        raise HTTPException(400, str(e))
    s = status()
    if body.mode == "live" and not config.live():
        s["warning"] = "No AGNES_API_KEY in .env, so OpTune stays in offline mode."
    return s


# ------------------------------------------------------------------ catalogue
@app.get("/api/operators")
def operators():
    return {"operators": [op.public() for op in ALL],
            "strategies": STRATEGIES,
            "attacks": [{"id": k, "why": v} for k, v in ATTACK_INFO.items()]}


@app.get("/api/operators/{op_id}")
def operator(op_id: str):
    op = REGISTRY.get(op_id)
    if not op:
        raise HTTPException(404, "unknown operator")
    return op.public()


# ------------------------------------------------------------------ runs
class RunIn(BaseModel):
    operator_id: Optional[str] = None
    custom_code: Optional[str] = Field(None, max_length=20_000)
    name: Optional[str] = Field(None, max_length=80)
    template: Optional[str] = None
    attempts: int = 3


class Rewrite(BaseModel):
    name: Optional[str] = Field(None, max_length=80)
    code: str = Field(..., max_length=20_000)


class VerifyIn(BaseModel):
    original: str = Field(..., max_length=20_000)
    rewrites: List[Rewrite]
    template: str
    name: Optional[str] = Field(None, max_length=80)


def _summary(d):
    w = d["attempts"][d["winner"]] if d.get("winner") is not None and d.get("attempts") else None
    return {"id": d["id"], "kind": d["kind"], "created_at": d["created_at"], "status": d["status"],
            "mode": d["mode"], "operator": d["operator"], "speedup": d.get("best_speedup"),
            "attempts": len(d.get("attempts", [])), "passed": sum(a["passed"] for a in d.get("attempts", [])),
            "control": (w or {}).get("timing", {}).get("control_ratio") if w else None,
            "cost_usd": d["ledger"]["cost_usd"], "suite": d.get("suite")}


@app.post("/api/runs")
def create_run(body: RunIn):
    if config.PUBLIC:
        if body.custom_code is not None:
            raise HTTPException(403, PUBLIC_OFF)
        if pipeline.queue_size() >= 5:
            raise HTTPException(429, "the demo is busy; try again in a minute")
    if not body.custom_code and body.operator_id not in REGISTRY:
        raise HTTPException(400, "unknown operator")
    try:
        doc = pipeline.start_optimize(body.operator_id, body.custom_code, body.name, body.template, body.attempts)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return pipeline.public(doc)


@app.post("/api/verify")
def verify(body: VerifyIn):
    if body.template not in REGISTRY:
        raise HTTPException(400, "unknown input template")
    try:
        doc = pipeline.start_verify(body.original, [r.model_dump() for r in body.rewrites], body.template, body.name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return pipeline.public(doc)


@app.get("/api/runs")
def list_runs(kind: Optional[str] = None):
    docs = store.list_docs(kind)
    return {"runs": [_summary(d) for d in docs if d["kind"] != "suite"]}


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    d = pipeline.current(run_id)
    if not d or d["kind"] == "suite":
        raise HTTPException(404, "run not found")
    return {**pipeline.public(d), 'comparison': winning_changes(d)}


@app.get("/api/runs/{run_id}/events")
async def events(run_id: str, request: Request, since: int = 0):
    d = pipeline.current(run_id)
    if not d:
        raise HTTPException(404, "run not found")

    last = request.headers.get("last-event-id")
    if last and last.isdigit():
        since = max(since, int(last) + 1)   # browser reconnect: resume, do not replay

    async def stream():
        seq = since
        if d["status"] in STATUS_DONE and not BUS.all(run_id):
            yield f"data: {json.dumps({'type': 'done', 'status': d['status'], 'seq': 0})}\n\n"
            return
        while True:
            if await request.is_disconnected():
                return
            evs = await asyncio.to_thread(BUS.since, run_id, seq, 10.0)
            if not evs:
                yield ": keep-alive\n\n"
                continue
            for e in evs:
                seq = e["seq"] + 1
                yield f"id: {e['seq']}\ndata: {json.dumps(e)}\n\n"
                if e["type"] == "done":
                    return

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class ReviewIn(BaseModel):
    decision: str
    note: Optional[str] = Field("", max_length=500)


@app.post("/api/runs/{run_id}/review")
def review(run_id: str, body: ReviewIn):
    try:
        return pipeline.public(pipeline.review(run_id, body.decision, "" if config.PUBLIC else body.note))
    except KeyError:
        raise HTTPException(404, "run not found")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/runs/{run_id}")
def delete_run(run_id: str):
    d = store.get(run_id)
    if not d:
        raise HTTPException(404, "run not found")
    if d["status"] not in STATUS_DONE:
        raise HTTPException(400, "a run cannot be deleted while it is running")
    store.delete(run_id)
    return {"deleted": run_id}


def _done_doc(run_id):
    d = store.get(run_id)
    if not d or d["kind"] == "suite":
        raise HTTPException(404, "run not found")
    return d


@app.get("/api/runs/{run_id}/report.md")
def report_md(run_id: str):
    d = _done_doc(run_id)
    return PlainTextResponse(reports.markdown(d), media_type="text/markdown; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="optune-{run_id}.md"'})


@app.get("/api/runs/{run_id}/report.json")
def report_json(run_id: str):
    d = pipeline.public(_done_doc(run_id))
    return Response(json.dumps(d, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="optune-{run_id}.json"'})


@app.get("/api/runs/{run_id}/winner.py")
def winner(run_id: str):
    src = reports.winner_py(_done_doc(run_id))
    if src is None:
        raise HTTPException(400, "only an approved run with a passing winner can be exported")
    name = _done_doc(run_id)["operator"]["id"].replace(":", "_")
    return PlainTextResponse(src, media_type="text/x-python; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{name}_optimised.py"'})


# ------------------------------------------------------------------ suite
@app.post("/api/suite")
def start_suite():
    for prev in store.list_docs("suite", limit=1):
        runs = [pipeline.current(r) for r in prev["runs"]]
        if any(d and d["status"] not in STATUS_DONE for d in runs):
            raise HTTPException(409, "a suite is already running; wait for it to finish")
    suite = {"id": pipeline.new_id(), "kind": "suite", "created_at": pipeline.now(), "status": "running",
             "mode": "live" if config.live() else "mock", "operator": None, "runs": [],
             "ledger": {"cost_usd": 0}}
    for op in ALL:
        d = pipeline.start_optimize(op.id)
        d["suite"] = suite["id"]
        store.save(d)
        suite["runs"].append(d["id"])
    store.save(suite)
    return suite_view(suite["id"])


def _suite_summary(docs):
    done = [d for d in docs if d["status"] in STATUS_DONE]
    wins = [d for d in done if d.get("winner") is not None]
    sp = [d["best_speedup"] for d in wins if d.get("best_speedup")]
    ctrl = [d["attempts"][d["winner"]]["timing"]["control_ratio"] for d in wins]
    n = len(docs)
    pct = lambda k: round(100 * k / n, 1) if n else 0
    return {"total": n, "finished": len(done), "correct": len(wins),
            "fast_1": pct(sum(s > 1 for s in sp)), "fast_2": pct(sum(s >= 2 for s in sp)),
            "fast_10": pct(sum(s >= 10 for s in sp)),
            "median_speedup": round(statistics.median(sp), 2) if sp else None,
            "control_fair": sum(1 for c in ctrl if c is not None and 0.9 <= c <= 1.1),
            "cost_usd": round(sum(d["ledger"]["cost_usd"] for d in docs), 6),
            "tokens": sum(d["ledger"]["tokens_in"] + d["ledger"]["tokens_out"] for d in docs),
            "first_try_pass": sum(1 for d in done if d.get("attempts") and d["attempts"][0]["passed"])}


@app.get("/api/suite/{suite_id}")
def suite_view(suite_id: str):
    s = store.get(suite_id)
    if not s or s["kind"] != "suite":
        raise HTTPException(404, "suite not found")
    docs = [pipeline.current(r) for r in s["runs"]]
    docs = [d for d in docs if d]
    s["summary"] = _suite_summary(docs)
    s["rows"] = [_summary(d) for d in docs]
    if s["summary"]["finished"] == s["summary"]["total"] and s["status"] == "running":
        s["status"] = "done"
        store.save({k: v for k, v in s.items() if k not in ("summary", "rows")})
    return s


@app.get("/api/suites")
def suites():
    return {"suites": [suite_view(s["id"]) for s in store.list_docs("suite", limit=5)]}


# ------------------------------------------------------------------ stats
@app.get("/api/stats")
def stats():
    docs = [d for d in store.list_docs() if d["kind"] != "suite"]
    atts = [a for d in docs for a in d.get("attempts", [])]
    caught = {}
    for a in atts:
        if a["passed"]:
            continue
        if a.get("screen"):
            caught["static screen"] = caught.get("static screen", 0) + 1
            continue
        for c in a.get("checks", []):
            if c["status"] == "fail":
                key = c["attack"] or c["group"]
                caught[key] = caught.get(key, 0) + 1
    live = [d for d in docs if d["mode"] == "live"]
    wins = [d for d in docs if d.get("winner") is not None]
    ctrl = [d["attempts"][d["winner"]]["timing"]["control_ratio"] for d in wins]
    return {
        "runs": len(docs), "attempts": len(atts), "attempts_passed": sum(a["passed"] for a in atts),
        "attempts_rejected": sum(not a["passed"] for a in atts), "winners": len(wins),
        "approved": sum(d["status"] == "approved" for d in docs),
        "median_speedup": round(statistics.median([d["best_speedup"] for d in wins]), 2) if wins else None,
        "control_fair": sum(1 for c in ctrl if c is not None and 0.9 <= c <= 1.1), "control_total": len(ctrl),
        "caught_by": sorted(caught.items(), key=lambda kv: -kv[1]),
        "live": {"runs": len(live), "calls": sum(d["ledger"]["calls"] for d in live),
                 "tokens_in": sum(d["ledger"]["tokens_in"] for d in live),
                 "tokens_out": sum(d["ledger"]["tokens_out"] for d in live),
                 "cost_usd": round(sum(d["ledger"]["cost_usd"] for d in live), 6),
                 "first_try_pass": sum(1 for d in live if d.get("attempts") and d["attempts"][0]["passed"]),
                 "repaired": sum(1 for d in live for a in d.get("attempts", []) if a.get("feedback_received") and a["passed"])},
    }


# ------------------------------------------------------------------ web app
app.post("/api/diagnose")(diagnose)
ROUTES = {"", "diagnose", "studio", "verify", "benchmarks", "runs", "method", "settings"}


@app.get("/favicon.ico")
def favicon():
    return FileResponse(os.path.join(config.WEB_DIR, "favicon.svg"), media_type="image/svg+xml")


app.mount("/assets", StaticFiles(directory=config.WEB_DIR), name="assets")


@app.get("/{path:path}")
def spa(path: str):
    first = path.strip("/").split("/")[0]
    if path.startswith("api/"):
        raise HTTPException(404, "not found")
    if first in ROUTES or first.startswith("run"):
        return FileResponse(os.path.join(config.WEB_DIR, "index.html"))
    return FileResponse(os.path.join(config.WEB_DIR, "index.html"), status_code=404)

