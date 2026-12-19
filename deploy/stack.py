"""Local Docker Desktop only. Never pull images, publish externally."""
import json
import os
import re
import subprocess

import httpx

from .archive import PRIVATE, ROOT, secret
from .local import ES

REPOS = {"SENSOR_IMAGE":"cowrie/cowrie",
         "STORE_IMAGE":"docker.elastic.co/elasticsearch/elasticsearch",
         "SHIPPER_IMAGE":"docker.elastic.co/beats/filebeat"}
LOCK = ROOT/"pins.env"


def run(*args, variables=None):
    env = {k:v for k,v in os.environ.items()
           if not k.startswith("COMPOSE_") and k not in REPOS}
    env.update(variables or {})
    process = subprocess.run(["docker", *args], cwd=ROOT, env=env,
                             text=True,capture_output=True,timeout=180)
    if process.returncode:
        raise RuntimeError("Docker command failed. Check Docker Desktop access, service health and image locks.")
    return process.stdout.strip()


def verify_pins(values):
    if set(values)!=set(REPOS):
        raise ValueError("Incomplete local image lock")
    for name, repo in REPOS.items():
        if not re.fullmatch(re.escape(repo)+r"@sha256:[0-9a-f]{64}",values[name]):
            raise ValueError("Require repository-specific immutable digests")
    return values


def inspect_local():
    if os.getenv("DOCKER_HOST") or os.getenv("DOCKER_CONTEXT"):
        raise ValueError("Do not override the local Docker context")
    endpoint=run("context","inspect","--format","{{.Endpoints.docker.Host}}")
    if endpoint not in ("npipe:////./pipe/dockerDesktopLinuxEngine","unix:///var/run/docker.sock"):
        raise ValueError("Use a local Linux container engine")


def image_lock():
    pins={}
    for var,repo in REPOS.items():
        refs=sorted(set(run("image","ls",repo,"--format","{{.Digest}}").splitlines())-{"<none>"})
        if len(refs)!=1:
            raise ValueError("Require exactly one reviewed local registry digest for "+repo)
        pins[var]=repo+"@"+refs[0]
    verify_pins(pins)
    with LOCK.open("x",encoding="ascii") as f:
        for k,v in pins.items():
            print(k+"="+v,file=f)


def compose(pins,*args):
    return run("compose","--project-name","athena-local5","--file","compose.local.yml",
               *args,variables=verify_pins(pins))


def validate(cfg):
    services=cfg["services"]
    if set(services)!={"sensor","shipper","store"}:
        raise ValueError("Unexpected stack")
    ports={"sensor":[("127.0.0.1","12222",2222)],"store":[("127.0.0.1","19200",9200)],"shipper":[]}
    for name,svc in services.items():
        actual=[(p.get("host_ip"),str(p["published"]),int(p["target"])) for p in svc.get("ports",[])]
        net="sensor_only" if name=="sensor" else "storage_only"
        if (actual!=ports[name] or svc.get("privileged") or svc.get("network_mode")
            or set(svc["networks"])!={net} or not cfg["networks"][net].get("internal")
            or not svc.get("mem_limit") or not svc.get("cpus") or not svc.get("pids_limit")
            or "ALL" not in svc["cap_drop"] or svc.get("cap_add") or svc.get("pull_policy")!="never"
            or not svc.get("healthcheck") or not svc["logging"]["options"].get("max-size")):
            raise ValueError("Unsafe deployment configuration for "+name)
    if services["store"]["environment"].get("xpack.security.enabled")!="true":
        raise ValueError("Elasticsearch authentication is required")


def provision():
    # The privileged bootstrap secret stays off the Filebeat and API processes.
    with httpx.Client(base_url=ES,auth=("elastic",secret("password")),trust_env=False,timeout=5) as client:
        client.put("/_index_template/athena-local",json={
            "index_patterns":["cowrie-logs-local-*"],"priority":350,
            "template":{"settings":{"number_of_replicas":0,"number_of_shards":1},
                        "mappings":{"dynamic":False,"properties":{
                            "session":{"type":"keyword"},"src_ip":{"type":"ip","ignore_malformed":True},
                            "timestamp":{"type":"date"},"eventid":{"type":"keyword"}}}}}).raise_for_status()
        for file, privileges in (("writer",["auto_configure","create_doc"]),("reader",["read","view_index_metadata"])):
            path=PRIVATE/file
            if path.exists():
                continue
            body={"name":"athena-local-"+file,
                  "role_descriptors":{file:{"cluster":["monitor"],"indices":[
                      {"names":["cowrie-logs-local-*"],"privileges":privileges}]}}}
            key=client.post("/_security/api_key",json=body).raise_for_status().json()
            value=key["encoded"] if file=="reader" else key["id"]+":"+key["api_key"]
            with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"w") as f:
                f.write(value)


def control(action):
    inspect_local()
    if action=="lock":
        image_lock()
        return
    if action=="kill":
        # No dependency on lock files, Elasticsearch or the UI for emergency stop.
        ids=run("ps","-q","--filter","label=com.docker.compose.project=athena-local5",
                "--filter","label=com.docker.compose.service=sensor").splitlines()
        if ids:
            run("kill",*ids)
        print("Local sensor stopped or already inactive")
        return
    pins=verify_pins(dict(line.split("=",1) for line in LOCK.read_text().splitlines()))
    if action=="down":
        compose(pins,"down","--timeout","5")
        return
    if int(run("version","--format","{{.Server.Version}}").split(".")[0])<28:
        raise ValueError("Local deployment requires Docker Engine 28 or later")
    sensor_user=run("image","inspect",pins["SENSOR_IMAGE"],"--format","{{.Config.User}}")
    if sensor_user.split(":")[0] in ("","root","0"):
        raise ValueError("Require a non-root Cowrie image")
    cfg=json.loads(compose(pins,"config","--format","json"))
    validate(cfg)
    secret("password")
    compose(pins,"up","--pull","never","--wait","--wait-timeout","120","store")
    try:
        provision()
        compose(pins,"up","--pull","never","--wait","--wait-timeout","120","shipper","sensor")
    except BaseException:
        control("kill")
        raise
    print("Local stack started. Use python -m deploy live for the operator view.")
