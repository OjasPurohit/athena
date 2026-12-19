# Athena service

Use the [OpenAPI document](../contracts/openapi.json) for HTTP and the [JSON Schema bundle](../contracts/ws_messages.schema.json) for socket messages. The schema source is [models.py](../api/models.py). The service runs on loopback. The /v2 prefix identifies the wire protocol.

## Start locally

From the Athena repository in PowerShell, use a separate Python 3.11 environment to preserve the ML environment. Create the local .env only when absent. Keep it out of screenshots, commits and logs.

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements-test.txt
if (!(Test-Path .env)) {
  & $py -c "from pathlib import Path; import secrets; f=Path('.env').open('x'); [print('ATHENA_'+k+'_TOKEN='+secrets.token_hex(32), file=f) for k in ('READ','ADMIN','INJECT')]; f.close()"
}
& $py -m uvicorn api.main:app --env-file .env --host 127.0.0.1 --port 8001 --workers 1 --ws websockets-sansio --ws-max-size 1024 --ws-per-message-deflate false
```

If you already have an .env, add the distinct credentials shown in [the example](../.env.example) with a local secrets manager. The service reads process environment variables. Uvicorn loads the env file. Missing credentials disable that scope. Use one process because cursors, budgets and fixture state are local. Do not expose the server directly. Private remote deployments require TLS/WSS, management isolation and separate deployment approval.

From another PowerShell window in the same directory, this smoke test uses the generated env file.

```powershell
$base = 'http://127.0.0.1:8001/v2'
function Get-AthenaHeader($scope) {
  $key = "ATHENA_${scope}_TOKEN"
  $line = Get-Content .env | Where-Object { $_.StartsWith("$key=") }
  @{Authorization = 'Bearer ' + ($line -split '=',2)[1]}
}
Invoke-RestMethod "$base/health" -Headers (Get-AthenaHeader READ)
Invoke-RestMethod "$base/replay/start" -Method Post -Headers (Get-AthenaHeader ADMIN) -ContentType application/json -Body '{"dataset_id":"classroom","speed":5}'
Invoke-RestMethod "$base/snapshot" -Headers (Get-AthenaHeader READ)
```

## HTTP semantics

Use a bearer token matching each operation's x-athena-scope. Scopes are exclusive. Missing or invalid credentials produce 401, insufficient scope 403, unknown resources 404, stale cursors or conflicting state 409 and invalid input 422. The OpenAPI document contains no telemetry and is available at /openapi.json.

| Scope | Endpoints under /v2 | Behavior |
|---|---|---|
| read | GET health, snapshot | Dependency state, uptime, current source, retained counts, queue head, budget and resume cursor |
| read | GET sessions, campaigns and their /{id} details | Newest first. Pass next_cursor as cursor. Use UTC since and min_priority for sessions. A moving window can change between pages. Refresh on 409. |
| read | GET sessions/{id}/events and /replay | Ordered sanitized records and command offsets from session start. No keystrokes are fabricated. |
| read | GET triage/queue, budget, models/compare, eval/summary | Queue ranks retained sessions independently of alert admission. Comparison window uses trailing minutes. Evaluation reads the trusted local eval/results/summary.json file when present. |
| admin | PUT budget | Sets the daily target. Lowering below used leaves existing admissions intact. A new UTC day clears usage. |
| admin | POST replay/start and replay/stop | Offline classroom fixture, speed above zero through 50. Start resets the synthetic window and usage. Stop leaves current state visible. |
| inject | POST inject/{scenario} | Offline benign, brute-force or spray fixture. Returns a label with independent run ID. No network traffic or arbitrary targets. |

## Data boundaries

- Offline is the default. Classroom records use one-second intervals shifted to the current day, fixture families and binary priorities. These exercise the protocol only. No real model accuracy, attribution weights, campaign inference, p-values or latency estimates are implied.
- For a private live source, set ATHENA_V2_SOURCE=elasticsearch and configure ATHENA_V2_ES_URL plus a read-only ATHENA_V2_ES_KEY. Set a private random ATHENA_V2_IP_KEY for stable pseudonyms across restarts. Without it, pseudonyms rotate at startup. Raw credentials and command arguments never enter the wire models.
- Live mode expects the existing v1 scorer to populate athena-sessions. It refreshes the newest 100 documents and up to 5,000 matching raw hits every two seconds plus query time. It retains at most 256 sessions and the newest 64 raw records per session. Retained counts exclude evicted history. This is a bounded read window. Unavailable dependencies can leave old data cached, so inspect health. The adapter was validated against mock responses only.
- Live priority is the compatibility composite. The rule indicator is separate. Live campaigns stay empty pending research. A priority of at least 0.50 consumes one slot per unique retained or previously admitted session ID for the current UTC day, up to the configured target. The default is 20. This is in-memory accounting without durable notification delivery. Restart resets it. Sessions outside the read window can be missed.
- Evaluation status is NOT YET MEASURED until a harness summary exists. An available summary requires measured_at and a nonempty numeric metrics object. No live injection tools are included.

## Socket protocol

Connect to /v2/ws. Send a JSON text hello with type hello, protocol_version "2", a read token and optional integer resume_from_seq within five seconds. Send no further client messages. Invalid handshakes receive an error and policy close where transport limits permit.

The welcome frame's seq is the delivery starting cursor. seq_now is the head at handshake. Only persist seq after applying data, never persist the welcome cursor as a new state. Fresh or expired cursors receive a snapshot. A valid cursor replays every retained subsequent frame, then tails the stream. A cursor at the head waits for a change or heartbeat. Session, event, score and campaign updates are keyed by ID. Replace the queue head and budget on their updates. An empty membership removes a campaign. Heartbeats occur every five seconds.

The shared ring retains 2,048 frames. Each connection sends at most 1,000 frames per rolling second. Hello is limited to 1,024 bytes, output to 65,536 UTF-8 bytes per frame. A blocked send times out after five seconds. When live lag exceeds 256 frames, the service keeps only the newest update per session and sends a replacement snapshot. On a gap invalidate cached details and refresh them via REST after the snapshot. If disconnected first, resume from the last contiguous sequence. A ring overrun also triggers snapshot reset. This intentionally permits gaps during overload. Normal delivery and retained reconnects require continuous sequences.

## Checks

```powershell
& $py -m api.export --check
& $py -m unittest discover -s tests/service -v
& $py -m tests.service.load
```

Run the exporter without --check after intentional schema changes. CI runs these checks on pushes and pull requests. [Test output](v2-tests.txt) and [load output](v2-load.json) were produced locally. The replay harness starts an ephemeral loopback server. It schedules a one-event-per-second synthetic stream at 50×, measuring from fixture submission through decoded WebSocket receipt. It checks every sequence, capped collections and the range of process RSS over the last seven samples against a 16 MiB regression threshold. Server and consumer share a process. This short check excludes Cowrie, indexing, network transit beyond loopback, and UI rendering. It cannot establish long-duration memory stability.
