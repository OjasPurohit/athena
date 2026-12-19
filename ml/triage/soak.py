"""Constant-space test driver. Retain only periodic memory readings."""
import gc
import json
import time
import psutil
from .checks import KEY, series
from .engine import Engine
from .campaigns import CampaignIndex


def run():
    e = Engine(KEY,capacity=64,ttl=86400)
    e.index = CampaignIndex(capacity=32)
    process = psutil.Process()
    readings = []
    start = time.perf_counter()
    for i in range(5000):
        for at,row in series(i,i*45,i%100,.5+(i%17)*.15):
            e.ingest(str(i),row,at,day=i//100)
        if (i+1)%500==0:
            gc.collect()
            readings.append(process.memory_info().rss)
            assert len(e.active)<=64 and len(e.index.groups)<=32 and len(e.seen)<=8192
            assert len(e.index.buckets)<=32*16 and len(e.policy.tail.values)<=512
    return dict(source="synthetic isolated engine",events=35000,seconds=time.perf_counter()-start,
                rss_every_500_sessions=readings,last_five_range_bytes=max(readings[-5:])-min(readings[-5:]),
                retained_sessions=len(e.active),retained_event_ids=len(e.seen),campaigns=len(e.index.groups),
                campaign_evictions=e.index.evicted,session_evictions=e.evicted)


if __name__=="__main__":
    print(json.dumps(run(),indent=2))
