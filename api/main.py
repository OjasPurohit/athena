"""Run with python -m uvicorn api.main:app --host 127.0.0.1 --port 8001."""
import asyncio
import os
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import models as m
from .sources import poll, replay, ticks, secure_endpoint
from .state import Store, parse_time
from .stream import authorized, serve

bearer = HTTPBearer(auto_error=False)
Limit = Annotated[int, Query(ge=1, le=100)]


def create_app():
    store = Store()
    if store.live:
        secure_endpoint(os.environ.get("ATHENA_V2_ES_URL", "http://127.0.0.1:9200"))
    tokens = {scope: os.getenv(f"ATHENA_{scope.upper()}_TOKEN", "")
              for scope in ("read", "inject", "admin")}
    keys = [key for key in tokens.values() if key]
    if len(set(keys)) != len(keys) or any(not k.isascii() or not 32 <= len(k) <= 256
                                          or any(c.isspace() for c in k) for k in keys):
        raise ValueError("Use distinct 32-256 character ASCII tokens without spaces")

    @asynccontextmanager
    async def lifespan(app):
        tasks = [asyncio.create_task(ticks(store))]
        if store.live:
            tasks.append(asyncio.create_task(poll(store)))
        try:
            yield
        finally:
            if store.run:
                tasks.append(store.run)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    api = FastAPI(title="Athena", version=m.VERSION, lifespan=lifespan,
                  docs_url=None, redoc_url=None,
                  responses={n: {"model": m.Problem} for n in (401, 403, 404, 409, 422)})
    api.state.store = store

    @api.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse(status_code=422, content={"detail": "Invalid request"})

    def scope(name):
        async def check(auth: HTTPAuthorizationCredentials | None = Depends(bearer)):
            if not auth or not any(authorized(tokens, auth.credentials, s) for s in tokens):
                raise HTTPException(401, "Invalid credentials", headers={"WWW-Authenticate": "Bearer"})
            if not authorized(tokens, auth.credentials, name):
                raise HTTPException(403, "Insufficient scope")
            store.rollover()
        return [Depends(check)]

    read = scope("read")
    admin = scope("admin")
    inject = scope("inject")

    @api.get("/v2/health", dependencies=read)
    async def health() -> m.Health:
        return m.Health(version=m.VERSION, uptime_seconds=time.monotonic() - store.started,
                        elasticsearch=store.es, elasticsearch_version=store.es_version, source=store.source)

    @api.get("/v2/snapshot", dependencies=read)
    async def snapshot() -> m.Snapshot:
        return store.snapshot()

    def page(rows, cursor, limit, model):
        ordered = sorted(rows, key=lambda row: (parse_time(row.last_seen), row.id), reverse=True)
        if cursor is not None:
            ids = [row.id for row in ordered]
            if cursor not in ids:
                raise HTTPException(409, "Cursor expired")
            ordered = ordered[ids.index(cursor)+1:]
        return model(items=ordered[:limit],
                     next_cursor=ordered[limit-1].id if len(ordered) > limit else None)

    @api.get("/v2/sessions", dependencies=read)
    async def sessions(cursor: str | None = None, limit: Limit = 30, since: m.Time | None = None,
                       min_priority: float = Query(0, ge=0, le=1)) -> m.Sessions:
        try:
            after = parse_time(since) if since else None
        except ValueError:
            raise HTTPException(422, "Invalid UTC time")
        rows = [s for s in store.sessions.values() if s.priority >= min_priority
                and (after is None or parse_time(s.last_seen) >= after)]
        return page(rows, cursor, limit, m.Sessions)

    @api.get("/v2/sessions/{id}", dependencies=read)
    async def session(id: str) -> m.Session:
        if id not in store.sessions:
            raise HTTPException(404, "Unknown session")
        return store.sessions[id]

    @api.get("/v2/sessions/{id}/events", dependencies=read)
    async def events(id: str) -> list[m.Event]:
        await session(id)
        return store.events[id]

    @api.get("/v2/sessions/{id}/replay", dependencies=read)
    async def playback(id: str) -> list[m.Playback]:
        start = parse_time((await session(id)).first_seen)
        return [m.Playback(event_id=e.id, ts=e.ts, command=e.command,
                           offset_ms=round((parse_time(e.ts)-start).total_seconds()*1000))
                for e in store.events[id] if e.command]

    @api.get("/v2/campaigns", dependencies=read)
    async def campaigns(cursor: str | None = None, limit: Limit = 30) -> m.Campaigns:
        return page(store.campaigns.values(), cursor, limit, m.Campaigns)

    @api.get("/v2/campaigns/{id}", dependencies=read)
    async def campaign(id: str) -> m.Campaign:
        if id not in store.campaigns:
            raise HTTPException(404, "Unknown campaign")
        return store.campaigns[id]

    @api.get("/v2/triage/queue", dependencies=read)
    async def queue(limit: Limit = 10) -> list[m.Entry]:
        return store.queue(limit)

    @api.get("/v2/budget", dependencies=read)
    async def budget() -> m.Budget:
        return store.budget()

    @api.put("/v2/budget", dependencies=admin)
    async def update_budget(body: m.Target) -> m.Budget:
        if store.target != body.target:
            store.target = body.target
            store.publish(m.BudgetFrame, "budget_update", budget=store.budget())
        return store.budget()

    @api.get("/v2/models/compare", dependencies=read)
    async def compare(window: int = Query(60, ge=1, le=10080, description="Trailing minutes")) -> list[m.Scores]:
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=window)
        return [s.scores for s in store.sessions.values() if parse_time(s.last_seen) >= cutoff]

    @api.get("/v2/eval/summary", dependencies=read)
    async def evaluation() -> m.Evaluation:
        path = Path(__file__).resolve().parents[1] / "eval" / "results" / "summary.json"
        try:
            data = await asyncio.to_thread(path.read_bytes)
            result = m.Evaluation.model_validate_json(data)
            if result.status == "available":
                if not result.measured_at or not result.metrics:
                    raise ValueError
                parse_time(result.measured_at)
            return result
        except FileNotFoundError:
            return m.Evaluation(status="NOT YET MEASURED")
        except (OSError, ValueError):
            raise HTTPException(409, "Invalid evaluation summary")

    def offline_only():
        if store.live or store.run is not None:
            raise HTTPException(409, "Requires idle offline instance")

    @api.post("/v2/replay/start", dependencies=admin)
    async def start(body: m.ReplayRequest) -> m.ReplayStatus:
        offline_only()
        store.source = "SYNTHETIC"
        store.sessions.clear()
        store.campaigns.clear()
        store.events.clear()
        store.admitted.clear()
        store.reset_engine()
        store.run = asyncio.create_task(replay(store, body.speed))
        store.broadcast_state()
        return m.ReplayStatus(running=True, source=store.source)

    @api.post("/v2/replay/stop", dependencies=admin)
    async def stop() -> m.ReplayStatus:
        if store.run:
            task = store.run
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            if store.run is task:
                store.run = None
                store.broadcast_state()
        return m.ReplayStatus(running=False, source=store.source)

    @api.post("/v2/inject/{scenario}", dependencies=inject)
    async def fixture(scenario: Literal["benign", "brute-force", "spray"]) -> m.Label:
        offline_only()
        sid = secrets.token_hex(12)
        store.fixture(scenario, sid, datetime.now(timezone.utc)-timedelta(seconds=4), 5)
        label = m.Label(run_id=secrets.token_hex(12), session_id=sid, scenario=scenario,
                        ts=m.utc(), source="SYNTHETIC")
        store.labels.append(label)
        return label

    @api.websocket("/v2/ws")
    async def socket(ws: WebSocket):
        await serve(ws, store, tokens)

    for route in api.routes:
        for name, deps in (("read", read), ("admin", admin), ("inject", inject)):
            if getattr(route, "dependencies", None) == deps:
                route.openapi_extra = {"x-athena-scope": name}
    return api


app = create_app()
