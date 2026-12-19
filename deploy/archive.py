"""Private Cowrie archive, deterministic replay and offline derived-index recovery."""
import gzip
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
from datetime import datetime, timezone

from api.state import parse_time
from api.triage import prepare, publish

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT / ".private"


def secret(name, root=PRIVATE):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = root / name
    if not path.exists():
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
            f.write(secrets.token_hex(32))
    value = path.read_text().strip()
    if len(value) != 64 or not value.isalnum():
        raise ValueError("Invalid local secret file")
    return value


def read_rows(path):
    reader = gzip.open if path.suffix == ".gz" else open
    previous = None
    with reader(path, "rt", encoding="utf8") as stream:
        for line in stream:
            row = json.loads(line)
            if not isinstance(row, dict) or not isinstance(row.get("session"), str) or not row["session"]:
                raise ValueError("Expected a nonempty session")
            if not isinstance(row.get("eventid"), str) or not row["eventid"].startswith("cowrie."):
                raise ValueError("Expected a Cowrie event")
            ts = parse_time(row["timestamp"])
            if previous is not None and ts < previous:
                raise ValueError("Require chronological records")
            previous = ts
            yield row


def atomic_gzip(path, lines):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + secrets.token_hex(6) + ".tmp")
    count = 0
    try:
        with os.fdopen(os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as raw:
            with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as stream:
                for line in lines:
                    stream.write(json.dumps(line, separators=(",", ":"), allow_nan=False).encode()+b"\n")
                    count += 1
        if not count:
            raise ValueError("No usable records")
        with gzip.open(tmp, "rb") as restored:
            if sum(1 for _ in restored) != count:
                raise ValueError("Incomplete archive")
        if path.exists():
            raise FileExistsError("Choose a new output name")
        if os.name == "nt":
            tmp.rename(path)  # Windows rename rejects an existing destination.
        else:
            os.link(tmp, path)
        return count
    finally:
        tmp.unlink(missing_ok=True)


def fingerprint(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def archive(source, folder=PRIVATE):
    digest = fingerprint(source)
    target = folder/"raw"/(digest+".jsonl.gz")
    def stable_rows():
        yield from read_rows(source)
        if fingerprint(source) != digest:
            raise ValueError("Use a closed log segment")
    atomic_gzip(target, stable_rows())
    return target


def receive(store, row):
    sid = store.digest("session:"+row["session"])
    item = prepare(store, sid, row)
    if item is None:
        return None
    publish(store, item)
    return store.sessions[sid]


def derived(store, source):
    """Emit one pseudonymous version per prefix. Last document for a session wins."""
    for row in read_rows(source):
        result = receive(store, row)
        if result:
            yield dict(id=result.id, state=result.state, first_seen=result.first_seen,
                       last_seen=result.last_seen, event_count=result.events_seen,
                       priority=result.priority, campaign=result.campaign_id,
                       flag_event=result.flag_latency_events, source=store.source)


def release_rows(source, salt):
    """Pseudonymous candidates for review only. No exact times or free text."""
    import ipaddress
    if len(salt) < 32:
        raise ValueError("Use an independent release key")
    for row in read_rows(source):
        address = row.get("src_ip")
        if not address:
            continue
        packed = ipaddress.ip_address(address).packed
        digest = hmac.new(salt, packed, hashlib.sha256).hexdigest()
        event = row["eventid"]
        category = ("login" if event.startswith("cowrie.login.") else
                    "command" if event.startswith("cowrie.command.") else "other")
        yield dict(day=parse_time(row["timestamp"]).date().isoformat(),
                   source_code=digest[:32], category=category)


def demo_rows():
    """Inert labelled records only. No network access."""
    from eval.harness.observations import fixture
    from api.models import utc
    for i, kind in enumerate(("reference_order", "long_gaps", "irregular_timing",
                              "new_sequence", "changed_order", "client_change")):
        for seconds, row in fixture(kind):
            yield dict(row, session=f"local-{i}", src_ip=f"192.0.2.{1+i%4}",
                       timestamp=utc(datetime.fromtimestamp(1780272000 + 120*i + seconds, timezone.utc)))


def restore(store, source, client):
    """Write to a fresh local recovery index, never the source or a live alias."""
    index="athena-recovered-"+fingerprint(source)[:16]+"-"+secrets.token_hex(5)
    client.put("/"+index,json={"settings":{"number_of_replicas":0,"number_of_shards":1},
                              "mappings":{"properties":{"id":{"type":"keyword"},
                                                        "state":{"type":"keyword"},
                                                        "first_seen":{"type":"date"},
                                                        "last_seen":{"type":"date"}}}}).raise_for_status()
    def flush(batch):
        result=client.post("/"+index+"/_bulk",content="".join(batch).encode(),
                           headers={"Content-Type":"application/x-ndjson"}).raise_for_status().json()
        if result.get("errors") is not False:
            raise ValueError("Incomplete recovery. Keep the index quarantined.")
    batch=[]
    count=0
    for row in derived(store,source):
        batch.append(json.dumps({"index":{"_id":row["id"]}})+"\n"+json.dumps(row)+"\n")
        count+=1
        if len(batch)==256:
            flush(batch)
            batch.clear()
    if batch:
        flush(batch)
    if not count:
        raise ValueError("No usable events")
    client.post("/"+index+"/_refresh").raise_for_status()
    return index, count
