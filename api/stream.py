"""Bounded delivery. A cursor is the last fully applied server sequence."""
import asyncio
import secrets
import time
from collections import deque
from itertools import islice

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from . import models as m
from .state import LAG, RATE, encode

HELLO_BYTES = 1024


def authorized(tokens, supplied, scope):
    if not supplied or not supplied.isascii():
        return False
    expected = tokens.get(scope, "")
    return bool(expected) and secrets.compare_digest(expected, supplied)


def state_frame(store):
    return m.StateFrame(type="snapshot", seq=store.seq, ts=m.utc(), snapshot=store.snapshot())


def pending(store, cursor, reconnect=False):
    if cursor == store.seq:
        return []
    gap = store.seq - cursor
    if gap < 0 or gap > len(store.ring):
        return [state_frame(store)]
    frames = list(islice(store.ring, len(store.ring) - gap, None))
    if reconnect or gap <= LAG:
        return frames
    # Keep the newest complete session per ID. Snapshot invalidates stale details.
    latest = {f.session.id: f for f in frames if f.type == "session_update"}
    kept = sorted((f for f in latest.values() if f.seq < store.seq), key=lambda f: f.seq)
    return kept + [state_frame(store)]


class Limiter:
    def __init__(self):
        self.sent = deque()

    async def wait(self):
        if len(self.sent) == RATE:
            deadline = self.sent.popleft() + 1
            while deadline > time.monotonic():
                await asyncio.sleep(deadline - time.monotonic())
        self.sent.append(time.monotonic())


async def serve(ws: WebSocket, store, tokens):
    await ws.accept()
    limiter = Limiter()

    async def send(frame):
        await limiter.wait()
        await asyncio.wait_for(ws.send_text(encode(frame)), timeout=5)

    try:
        try:
            msg = await asyncio.wait_for(ws.receive(), 5)
            if msg["type"] == "websocket.disconnect":
                return
            raw = msg.get("text") or ""
            if len(raw.encode()) > HELLO_BYTES:
                raise ValueError
            hello = m.Hello.model_validate_json(raw)
            if not authorized(tokens, hello.token, "read"):
                raise ValueError
        except (ValueError, ValidationError, asyncio.TimeoutError):
            await send(m.Error(type="error", seq=0, ts=m.utc(), detail="Invalid hello or credentials"))
            await ws.close(code=1008)
            return

        resume = hello.resume_from_seq
        head = store.seq
        valid = resume is not None and head - len(store.ring) <= resume <= head
        cursor = resume if valid else head - 1
        batch = pending(store, cursor, True) if valid else [state_frame(store)]
        welcome = m.Welcome(type="welcome", server_version=m.VERSION, seq=cursor,
                            seq_now=head, ts=m.utc())
        await send(welcome)
        # After hello this protocol is server push only.
        watch = asyncio.create_task(ws.receive())
        try:
            while not watch.done():
                for frame in batch:
                    await send(frame)
                    cursor = frame.seq
                if cursor == store.seq:
                    await asyncio.wait([watch], timeout=0.005)
                batch = pending(store, cursor)
            if watch.result()["type"] != "websocket.disconnect":
                await ws.close(code=1008)
        finally:
            watch.cancel()
            await asyncio.gather(watch, return_exceptions=True)
    except asyncio.TimeoutError:
        try:
            await asyncio.wait_for(ws.close(code=1013), 1)
        except (WebSocketDisconnect, asyncio.TimeoutError, OSError, RuntimeError):
            pass
    except (WebSocketDisconnect, OSError):
        return
