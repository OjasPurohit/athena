"""Read-only local operations view. The Flutter wire contract stays unchanged."""
import asyncio
import json
import logging
import os
import secrets
import shutil
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import httpx
from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from api.state import parse_time
from .archive import ROOT, PRIVATE, secret, receive, read_rows, demo_rows

ES = "http://127.0.0.1:19200"


def configure(mode, folder=PRIVATE):
    live = mode == "live"
    os.environ.update(ATHENA_V2_SOURCE="elasticsearch" if live else "offline",
                      ATHENA_TRIAGE="1", ATHENA_DETECTORS="local", ATHENA_V2_ES_URL=ES,
                      ATHENA_V2_IP_KEY=secret("index-key",folder),
                      ATHENA_READ_TOKEN=secret("read-token",folder),
                      ATHENA_ADMIN_TOKEN=secret("admin-token",folder) if mode=="dev" else "",
                      ATHENA_INJECT_TOKEN="", ATHENA_V2_ES_KEY="")
    if live:
        key = (folder/"reader").read_text().strip()
        if not key:
            raise ValueError("Missing local Elasticsearch reader")
        os.environ["ATHENA_V2_ES_KEY"]=key


def capacity(folder):
    disk = shutil.disk_usage(folder)
    return dict(disk_free_gib=round(disk.free / 2**30, 2),
                disk_alarm=disk.free < max(2**30, disk.total * .10))


async def totals(client, now):
    response = await client.post("/cowrie-logs-*/_search", json={
        "size":0,"query":{"range":{"timestamp":{"gte":"now-1h","lte":"now"}}},
        "aggs":{"sessions":{"cardinality":{"field":"session","precision_threshold":40000}},
                "sources":{"cardinality":{"field":"src_ip","precision_threshold":40000}},
                "latest":{"max":{"field":"timestamp"}}}})
    response.raise_for_status()
    data = response.json()["aggregations"]
    ts = data["latest"]["value"]
    lag = max(0, int(now - ts/1000)) if ts is not None else None
    return dict(sessions=data["sessions"]["value"], sources=data["sources"]["value"],
                lag_seconds=lag, state="SILENT" if lag is None or lag > 300 else "RECEIVING")


def view(store, mode, monitor):
    sessions = list(store.sessions.values())
    recent = max((parse_time(s.last_seen).timestamp() for s in sessions), default=0)
    window = [s for s in sessions if parse_time(s.last_seen).timestamp() > recent - 3600]
    state = dict(sessions=len(window),sources=len({s.ip for s in window if s.ip!="unknown"}),
                 state="READY" if sessions else "WAITING",lag_seconds=None)
    if mode=="live":
        state.update(monitor)
    state.update(source=store.source,mode=mode,events=sum(s.events_seen for s in sessions),
                 alerts=sum(s.flag_latency_events is not None for s in sessions),
                 rows=[dict(id=s.id[:8],events=s.events_seen,priority=round(s.priority,3),
                            flag=s.flag_latency_events,state=s.state,
                              adaptive=(s.scores.detectors or {}).get("Adaptive engagement"),
                              trained=(s.scores.detectors or {}).get("Synthetic ML"))
                       for s in sorted(sessions,key=lambda s:-s.priority)[:8]])
    return state


def playback(store):
    from ml.triage.engine import Engine
    from ml.triage.checks import KEY
    from eval.harness.observations import fixture
    store.source="SYNTHETIC"
    store.engine=Engine(KEY)
    for i in range(100):
        kind=("reference_order", "reference_sequence")[i%2]
        for offset, event in fixture(kind):
            store.engine.ingest(f"warm-{i}",event,1780185600 + 120*i + offset)
    frames=[]
    names={}
    scenarios=("Baseline", "Long gaps", "Irregular timing", "New sequence",
               "Changed order", "Client change")
    started=set()
    for row in demo_rows():
        # Demo fixtures start at login. Simulate connection timing for the
        # shadow predictor only, without editing the historical detector replay.
        if row["eventid"]=="cowrie.login.failed" and row["session"] not in started:
            started.add(row["session"])
            delay={"local-0":.4,"local-1":5.,"local-4":1.8}[row["session"]]
            store.shadow.observe(store.digest("session:"+row["session"]),
                                 store.digest("ip:"+row["src_ip"]),"cowrie.session.connect",
                                 parse_time(row["timestamp"]).timestamp()-delay)
        session=receive(store,row)
        if session:
            names[session.id[:8]]=scenarios[int(row["session"].split("-")[-1])]
            frame=view(store,"demo",{})
            for item in frame["rows"]:
                item["id"]=names[item["id"]]
            frame["kind"]=row["eventid"].removeprefix("cowrie.")
            frames.append(frame)
    return frames


def page(frames):
    # Only sanitized aggregate/ID fields reach this template.
    data = json.dumps(frames,allow_nan=False).replace("<","\\u003c")
    return (ROOT/"status.html").read_text(encoding="utf8").replace("__FRAMES__",data)


def application(mode, recording=None, folder=PRIVATE):
    configure(mode, folder)
    from api.main import create_app
    app=create_app()
    store=app.state.store
    token=os.environ["ATHENA_READ_TOKEN"]
    store.source={"demo":"SYNTHETIC","replay":"OFFLINE","live":"LIVE","dev":"OFFLINE"}[mode]
    monitor={"state":"CHECKING","sessions":None,"sources":None,"lag_seconds":None}
    frames=playback(store) if mode=="demo" else []
    if mode=="replay":
        if not recording:
            raise ValueError("Supply a reviewed recording")
        for row in read_rows(recording):
            if receive(store,row):
                frames.append(view(store,mode,{}))
                if len(frames)>2000:
                    raise ValueError("Curate at most 2,000 events per replay")
        if not frames:
            raise ValueError("No observations")
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=["127.0.0.1","localhost","testserver"])

    async def watch():
        previous=None
        headers={"Authorization":"ApiKey "+os.environ["ATHENA_V2_ES_KEY"]}
        async with httpx.AsyncClient(base_url=ES,headers=headers,timeout=4,trust_env=False) as client:
            while True:
                if mode=="live":
                    try:
                        monitor.update(await totals(client,datetime.now(timezone.utc).timestamp()))
                        if store.es=="unavailable":
                            monitor["state"]="API UNAVAILABLE"
                    except (httpx.HTTPError,ValueError,KeyError,TypeError):
                        monitor.update(state="UNAVAILABLE",sessions=None,sources=None,lag_seconds=None)
                monitor.update(capacity(folder))
                current=(monitor["state"],monitor["disk_alarm"])
                if current!=previous and (current[1] or current[0] in ("SILENT","UNAVAILABLE","API UNAVAILABLE")):
                    logging.warning("Local Athena observation alert %s, disk alarm %s",*current)
                    with (folder/"alarms.log").open("a",encoding="utf8") as log:
                        print(datetime.now(timezone.utc).isoformat(),*current,file=log)
                previous=current
                await asyncio.sleep(15)

    original=app.router.lifespan_context

    @asynccontextmanager
    async def life(api):
        async with original(api):
            task=asyncio.create_task(watch())
            try:
                yield
            finally:
                task.cancel()
                await asyncio.gather(task,return_exceptions=True)
    app.router.lifespan_context=life

    @app.get("/",include_in_schema=False)
    async def operations(request:Request):
        supplied=request.headers.get("authorization","")
        if mode!="demo" and (not supplied.isascii() or not secrets.compare_digest(supplied,"Bearer "+token)):
            return HTMLResponse((ROOT/"login.html").read_text(encoding="utf8"),status_code=401,
                                headers={"Cache-Control":"no-store"})
        result=view(store,mode,monitor)
        result.update(capacity(folder))
        headers={"Cache-Control":"no-store","X-Frame-Options":"DENY","Referrer-Policy":"no-referrer",
                 "Content-Security-Policy":"default-src 'none'; connect-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'"}
        if request.query_params.get("json")=="1":
            return JSONResponse(result,headers=headers)
        return HTMLResponse(page(frames or [result]),headers=headers)
    return app
