"""Local acceptance checks, no container engine or public network required."""
import asyncio
import gzip
import json
import os
import shutil

import httpx
import pytest
from fastapi.testclient import TestClient

from deploy import archive, local, stack


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    for name in ("V2_SOURCE","TRIAGE","DETECTORS","V2_ES_URL","V2_IP_KEY","READ_TOKEN",
                 "ADMIN_TOKEN","INJECT_TOKEN","V2_ES_KEY"):
        monkeypatch.setenv("ATHENA_"+name,"")


def test_demo_is_read_only_and_marked(tmp_path):
    with TestClient(local.application("demo",folder=tmp_path)) as client:
        result=client.get("/?json=1").json()
        assert result["source"]=="SYNTHETIC"
        predictions=[r for r in result["rows"] if r["trained"] is not None]
        assert len(predictions)==3
        assert all(0<=r["adaptive"]<=1 and 0<=r["trained"]<=1 for r in predictions)
        assert (result["sessions"],result["sources"],result["alerts"])==(6,4,2)
        assert client.get("/v2/sessions").status_code==401
        token=(tmp_path/"read-token").read_text()
        headers={"Authorization":"Bearer "+token}
        assert client.get("/v2/snapshot",headers=headers).json()["source"]=="SYNTHETIC"
        assert client.post("/v2/replay/start",headers=headers,json={"speed":1}).status_code==403
        html=client.get("/").text
        assert token not in html and "192.0.2." not in html and "opaque-" not in html
        assert client.get("/",headers={"host":"outside.invalid"}).status_code==400


def test_dev_read_scope(tmp_path):
    with TestClient(local.application("dev",folder=tmp_path)) as client:
        assert client.get("/").status_code==401
        assert client.get("/?json=1",headers={"Authorization":"Bearer "+(tmp_path/"admin-token").read_text()}).status_code==401
        token=(tmp_path/"read-token").read_text()
        data=client.get("/?json=1",headers={"Authorization":"Bearer "+token}).json()
        assert data["state"]=="WAITING" and data["source"]=="OFFLINE"
        assert os.getenv("ATHENA_V2_ES_URL")=="http://127.0.0.1:19200"


def test_recovery_and_minimization(tmp_path):
    raw=tmp_path/"input.jsonl"
    raw.write_text("".join(json.dumps(row)+"\n" for row in archive.demo_rows()))
    saved=archive.archive(raw,tmp_path)
    assert list(archive.read_rows(saved))==list(archive.demo_rows())
    with pytest.raises(FileExistsError):
        archive.archive(raw,tmp_path)
    local.configure("replay",tmp_path)
    from api.state import Store
    a,b=tmp_path/"a.gz",tmp_path/"b.gz"
    assert archive.atomic_gzip(a,archive.derived(Store(),saved))==25
    archive.atomic_gzip(b,archive.derived(Store(),saved))
    assert a.read_bytes()==b.read_bytes()
    docs=gzip.decompress(a.read_bytes())
    assert b"opaque-" not in docs and b"192.0.2." not in docs and b"marker-" not in docs
    x=list(archive.release_rows(saved,b"x"*32))
    y=list(archive.release_rows(saved,b"y"*32))
    assert x[0]["source_code"]!=y[0]["source_code"]
    assert set(x[0])=={"day","source_code","category"}
    assert len(set(r["source_code"] for r in x))==4
    with TestClient(local.application("replay",saved,tmp_path)) as client:
        auth={"Authorization":"Bearer "+(tmp_path/"read-token").read_text()}
        assert client.get("/",headers=auth).status_code==200
        assert client.get("/?json=1",headers=auth).json()["events"]==25


def test_invalid_recording_never_published(tmp_path):
    raw=tmp_path/"unsorted"
    raw.write_text("\n".join(json.dumps(r) for r in reversed(list(archive.demo_rows()))))
    with pytest.raises(ValueError):
        archive.archive(raw,tmp_path)
    assert not list((tmp_path/"raw").iterdir())


def test_silence_alarm_and_counts():
    def mock(request):
        assert request.url.host=="127.0.0.1"
        assert json.loads(request.content)["query"]["range"]["timestamp"]["gte"]=="now-1h"
        return httpx.Response(200,json={"aggregations":{"sessions":{"value":42},
            "sources":{"value":8},"latest":{"value":1000000}}})
    async def check():
        async with httpx.AsyncClient(base_url=local.ES,transport=httpx.MockTransport(mock)) as client:
            assert (await local.totals(client,1301))["state"]=="SILENT"
            assert (await local.totals(client,1100))==dict(sessions=42,sources=8,
                                                           lag_seconds=100,state="RECEIVING")
    asyncio.run(check())


def test_low_disk(monkeypatch,tmp_path):
    from types import SimpleNamespace
    monkeypatch.setattr(shutil,"disk_usage",lambda path:SimpleNamespace(total=100*2**30,free=9*2**30))
    assert local.capacity(tmp_path)["disk_alarm"]


def test_pin_refusal():
    with pytest.raises(ValueError):
        stack.verify_pins({k:v+":latest" for k,v in stack.REPOS.items()})


@pytest.mark.skipif(not shutil.which("docker"),reason="Compose CLI is required to render")
def test_compose_offline():
    # Syntax-only placeholders, never written as a lock or used to start an image.
    pins={k:v+"@sha256:"+"a"*64 for k,v in stack.REPOS.items()}
    cfg=json.loads(stack.compose(pins,"config","--format","json"))
    stack.validate(cfg)
    cfg["services"]["store"]["environment"]["xpack.security.enabled"]="false"
    with pytest.raises(ValueError):
        stack.validate(cfg)
    cfg["services"]["store"]["environment"]["xpack.security.enabled"]="true"
    cfg["services"]["sensor"]["ports"][0]["host_ip"]="0.0.0.0"
    with pytest.raises(ValueError):
        stack.validate(cfg)


def test_kill_is_scoped(monkeypatch):
    calls=[]
    def run(*args,**kw):
        calls.append(args)
        return {"ps":"aa1122","context":"npipe:////./pipe/dockerDesktopLinuxEngine"}.get(args[0],"")
    monkeypatch.setattr(stack,"run",run)
    monkeypatch.delenv("DOCKER_CONTEXT",raising=False)
    monkeypatch.delenv("DOCKER_HOST",raising=False)
    stack.control("kill")
    assert calls[-1]==("kill","aa1122")
    assert "label=com.docker.compose.project=athena-local5" in calls[-2]
    assert "label=com.docker.compose.service=sensor" in calls[-2]


def test_restore_only_writes_new_index(tmp_path):
    local.configure("replay",tmp_path)
    from api.state import Store
    raw=tmp_path/"input.jsonl"
    raw.write_text("".join(json.dumps(row)+"\n" for row in archive.demo_rows()))
    paths=[]
    def mock(req):
        paths.append(req.url.path)
        assert req.url.path.startswith("/athena-recovered-")
        assert b"opaque-" not in req.content and b"192.0.2." not in req.content
        return httpx.Response(200,json={"errors":False})
    with httpx.Client(base_url=local.ES,transport=httpx.MockTransport(mock)) as client:
        index,count=archive.restore(Store(),raw,client)
    assert count==25
    assert paths==["/"+index,"/"+index+"/_bulk","/"+index+"/_refresh"]
