"""Read only event types, identifiers and times. Never unpack or execute payloads."""
import csv
import gzip
import hashlib
import io
import json
import tarfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

from ml.triage.early import LOGINS as LOGIN, ACTIONS as ACTION

MANIFEST = json.loads(Path(__file__).with_name("sources.json").read_text())
CACHE = Path("scratch/field")
CONNECT = "cowrie.session.connect"


def verified_files(download=False):
    CACHE.mkdir(exist_ok=True, parents=True)
    for entry in MANIFEST:
        path = CACHE / entry["name"]
        if not path.exists() and not download:
            raise FileNotFoundError(f"{path} missing. Use --download to fetch published data.")
        if path.exists():
            data = path.read_bytes()
        else:
            url = f"https://zenodo.org/api/records/{entry['record']}/files/{path.name}/content"
            with urlopen(url, timeout=240) as response:
                data = response.read(entry["size"]+1)
        # Match the publisher's checksum for accidental corruption.
        if len(data)!=entry["size"] or "md5:"+hashlib.md5(data,usedforsecurity=False).hexdigest()!=entry["checksum"]:
            raise ValueError(f"Unexpected data for {path.name}")
        if not path.exists():
            path.write_bytes(data)
        del data
        yield path


def seconds(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def example(events):
    """One decision at the first login within four raw events. Outcomes are separate."""
    events = sorted(events, key=lambda e:e[0])
    if not events or events[0][1] not in (CONNECT, "SSH connect"):
        return None
    start, _, source = events[0]
    for pos,(time,kind,_) in enumerate(events[:4]):
        if kind in LOGIN:
            if any(e[1] in ACTION for e in events[:pos]):
                return None
            future = {k for t,k,_ in events[pos+1:] if time < t <= time+60}
            return (time,source,time-start,pos+1,int(kind=="cowrie.login.success"),
                    int(bool(future & (ACTION|LOGIN))),int(bool(future & ACTION)))
    return None


def cyberlab(paths):
    for path in sorted(paths):
        with gzip.open(path,"rt",encoding="utf8") as f:
            # Each line holds a session object within an outer JSON array.
            for line in f:
                s = line.strip().removeprefix("[").removesuffix("]").removesuffix(",")
                if not s:
                    continue
                for session in json.loads(s).values():
                    if session and str(session[0].get("protocol","")).lower()=="ssh":
                        yield [(seconds(e["timestamp"]),e["eventid"],e.get("src_ip_identifier"))
                               for e in session]


def seagull(path):
    sessions=defaultdict(list)
    with tarfile.open(path, "r:*") as archive:
        for member in archive:
            if not member.isfile() or not member.name.endswith(".anon"):
                continue
            for line in archive.extractfile(member):
                if line.strip():
                    e=json.loads(line)
                    sessions[(e.get("sensor"),e["session"])].append(
                        (seconds(e["timestamp"]),e["eventid"],e.get("src_ip")))
    yield from sessions.values()


def boiko(path):
    sessions=defaultdict(list)
    csv.field_size_limit(1<<24)
    with tarfile.open(path, "r:*") as archive:
        for member in archive:
            if member.isfile() and member.name=="ssh_honeypot_dataset.csv":
                stream=io.TextIOWrapper(archive.extractfile(member),encoding="utf8",errors="replace")
                for e in csv.DictReader(stream):
                    sessions[e["session_id"]].append((seconds(e["timestamp"]),e["event_type"],e["ip"]))
    yield from sessions.values()


def datasets(download=False):
    paths=list(verified_files(download))
    for name, source in [
        ("Boiko",boiko(next(p for p in paths if p.name.endswith("tar.gz")))),
        ("Seagull",seagull(next(p for p in paths if p.suffix==".tar"))),
        ("CyberLab",cyberlab(p for p in paths if p.name.startswith("cyberlab"))),
    ]:
        ids={}
        rows=[]
        count=0
        for events in source:
            count+=1
            r=example(events)
            if r:
                stamp,src,*rest=r
                # Numeric codes never leave RAM and are used only for past activity.
                key=ids.setdefault(src,len(ids)+1) if src else -count
                rows.append((stamp,key,*rest))
        rows.sort(key=lambda r:r[0])
        yield name,count,rows
