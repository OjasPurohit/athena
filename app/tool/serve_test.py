"""Loopback-only disposable v2 fixture for the Flutter transport test."""
import os
import socket
import sys
from pathlib import Path
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ["ATHENA_V2_SOURCE"] = "offline"

if __name__ == "__main__":
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        print(sock.getsockname()[1], flush=True)
        uvicorn.Server(uvicorn.Config("api.main:app", log_level="error",
                                      ws="websockets-sansio")).run(sockets=[sock])
