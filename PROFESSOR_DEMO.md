# Athena | Setup and professor demo

Athena is a local Security Operations Center (SOC) prototype. It captures activity in a decoy Secure Shell (SSH) service, turns individual events into sessions, and shows an analyst the evidence behind each verdict. Start from the inner `athena` folder containing `docker-compose.yml`. The adjacent `cowrie` checkout is upstream sensor source. Compose uses a prebuilt Cowrie image.

## Run on this Windows laptop

Use Docker Desktop with its Linux engine running, Python 3.11, and Node.js 22.12+ or 24. This checkout already contains a Python virtual environment and installed dashboard packages. The full installation commands below also work when those packages need to be restored. Downloads require internet. Use a private lab network for the live demo because the supplied Compose configuration publishes ports and disables Elasticsearch authentication.

**PowerShell 1 — infrastructure and API**

```powershell
cd C:\Work\SY\athena\athena
if (!(Test-Path .\.venv\Scripts\python.exe)) { py -3.11 -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r requirements.txt "elasticsearch>=8.17,<8.18" "scikit-learn==1.8.0"
docker compose up -d
docker compose ps
Invoke-RestMethod http://localhost:9200 | Select-Object -ExpandProperty version
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Wait for Elasticsearch to become healthy and for the four services to be running. Keep this terminal open. The two Python pins match the server's 8.17 series and the serialized model's training version. Elastic documents its supported major-version pairs in the [Python client compatibility table](https://www.elastic.co/docs/reference/elasticsearch/clients/python#compatibility).

**PowerShell 2 — dashboard**

```powershell
cd C:\Work\SY\athena\athena\dashboard
if (!(Test-Path .\node_modules\.bin\vite.cmd)) { npm.cmd ci }
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [Athena](http://localhost:5173) and [API health](http://localhost:8000/health). The health response should include `elasticsearch: true`, `honeypot: true` and `ready_for_demo: true`. These checks establish reachability. Seeing a fresh event and scored session after one benign session verifies ingestion and scoring. FastAPI already runs the scoring loop.

**Optional Kibana view.** From the inner Athena folder, run `.\.venv\Scripts\python.exe scripts\setup_kibana.py`. Open the [provisioned dashboard](http://localhost:5601/app/dashboards#/view/athena-soc-dashboard). In Discover, choose the raw or scored-session data view and widen the time range if needed.

**Stop after class.** Press Ctrl+C in the dashboard and API terminals. From the inner Athena folder run `docker compose stop`. The named volumes retain the recorded data.

## Four-minute presentation

| Time | What to show | What to say |
|---|---|---|
| 0:00–0:30 | System status strip and current event count | “We built a local monitoring pipeline. Cowrie provides the decoy terminal. Athena converts its activity into a session that an analyst can investigate.” |
| 0:30–1:30 | Click **Benign Session** once. Watch **Honeypot Telemetry** for a fresh login and commands. | “These are individual events from one ordinary administrator session. Filebeat reads Cowrie's JSON log and ships it to Elasticsearch.” |
| 1:30–2:15 | **Session Threat Evaluation**, then **Anomaly Score Trajectory** | “We group events by session ID and calculate attempts per minute, distinct usernames, duration and command count. For this completed baseline, expect commands, zero failures and a score below 0.50.” |
| 2:15–3:15 | Open a previously recorded entry in **Flagged Incidents** or run the offline replay below. | “Here are the session ID, evidence and reason for the alert. The detection method tells us whether an explicit rule took precedence or the adjusted model score crossed the threshold.” |
| 3:15–4:00 | Show the matching session in the API or Kibana and conclude. | “This lets us trace a dashboard verdict back to its evidence. Our contribution is the integration, session feature extraction, hybrid scoring and analyst interface. The present baseline is synthetic. A next evaluation would measure false alarms and missed detections on labeled sessions.” |

Use [recent sessions](http://localhost:8000/api/sessions?limit=3) and [recent alerts](http://localhost:8000/api/alerts?limit=3) to see full session IDs, timestamps and reasons. Compare IDs and timestamps before attributing a result to your click. The dashboard evaluates the latest session and other activity can arrive concurrently. A valid baseline alone requires no alert.

## Offline demonstration

From the inner project folder, run:

```powershell
.\.venv\Scripts\python.exe -m scripts.demo_offline
```

Say **“These are synthetic log records. We are running the actual Athena detector with in-memory storage.”** The script supplies 11 events to the normal aggregation and scoring pipeline. It captures the documents the pipeline would write. No Docker, SSH traffic or running dashboard is required. With the supplied model, the observed run produced:

| Session | Evidence | Verdict | Score observed |
|---|---|---|---:|
| class-baseline | One success, four commands over 20 seconds | BENIGN | 0.230 |
| class-review | One failed login, zero commands | ISOLATION_FOREST | 0.615 |
| class-alert | Five failures in 12 seconds, or 25 attempts/minute | RULE_PREFILTER | 0.850 |

The middle case is worth discussing. A person mistyping a password could produce that evidence. The application raises the adjusted score for a failure with zero commands, so a flag calls for review. The score is a risk indicator rather than a calibrated probability. Exact scores can vary with the model and package version.

## What each part does

| File or directory in the Athena application | Role |
|---|---|
| `docker-compose.yml` | Runs Cowrie (published ports 2222/2223), Filebeat, Elasticsearch (9200) and Kibana (5601). Defines their volumes and network. |
| `config/userdb.txt`, `config/filebeat.yml` | Define decoy authentication policy and the JSON log paths, forwarding destination and daily raw index names. |
| `api/main.py` | FastAPI entry point, background scoring trigger, data queries, health checks, scenario state, and WebSocket snapshots. The poll loop sleeps two seconds between cycles. |
| `ml/anomaly_detector.py`, `ml/isolation_forest.joblib` | Features, rules, Isolation Forest, score adjustment, session and alert writes. The second file is the locally saved trained model. A missing model is regenerated from a synthetic baseline. |
| `scripts/simulate_attack.py`, `scripts/test_pipeline.py` | Existing lab traffic scenarios and the integration validation script. The latter can recalibrate the model and generate traffic. |
| `scripts/demo_offline.py` | Classroom replay with synthetic inputs and in-memory output. |
| `scripts/setup_kibana.py`, `kibana/athena_dashboard.ndjson` | Provision data views, a saved search and a dashboard. The NDJSON file contains saved Kibana objects. |
| `scripts/debug2.py`, `scripts/debug_cmds.py`, `scripts/score_compare.py` | Developer diagnostics for command aggregation and score comparison. The two debug scripts still reference an older `commands` field. Current output fields include `commands_list` and `command_count`. |
| `START_ATHENA.bat`, `requirements.txt` | Windows launcher and Python dependencies. The launcher hard-codes this machine's path and invokes system Python. The manual commands select the intended environment and compatible versions. |
| `README.md`, `PROJECT_BRIEF.md`, `STATUS_REPORT.md`, `context.md` | Setup overview, academic brief, milestone report and development notes. Use the current source for exact thresholds and runtime behavior. |
| `dashboard/index.html`, `src/main.jsx`, `src/App.jsx` (under `dashboard`) | Browser entry document, React mount and dashboard layout/actions. |
| `dashboard/src/components/StatsBar.jsx`, `SystemStatusBar.jsx` | Count cards and connection/readiness indicators. |
| `dashboard/src/components/LiveFeed.jsx`, `AnomalyGauge.jsx`, `TimelineChart.jsx`, `AlertStream.jsx` | Event stream, latest session score/features, historical score chart and alert reasons. |
| `dashboard/src/components/DemoWalkthrough.jsx`, `AttackerList.jsx` | Guided scenario state and summaries. AttackerList is a separate source-IP aggregation component that the current App does not mount. |
| `dashboard/src/hooks/useApiData.js`, `useWebSocket.js`, `dashboard/src/store/reducer.js` | Initial HTTP fetch, live snapshot connection/reconnect and React state updates. |
| `dashboard/src/ui/Panel.jsx`, `RiskBadge.jsx`, `src/index.css`, `src/App.css` (under `dashboard`) | Shared presentation components and styles. The React entry imports `index.css`. |
| `dashboard/package.json`, `package-lock.json`, `vite.config.js`, `tailwind.config.js`, `.oxlintrc.json` | JavaScript dependencies and commands, lockfile, build server, styling and lint configuration. |
| `dashboard/public/favicon.svg`, `icons.svg`, `dashboard/src/assets/hero.png`, `react.svg`, `vite.svg` | Static images, icons and starter assets. |
| `dashboard/README.md`, `dashboard/screenshot.mjs`, both `.gitignore` files | Frontend template notes, a local screenshot helper and source-control exclusions. |
| `.venv/`, `dashboard/node_modules/`, `dashboard/dist/`, `__pycache__/` | Installed Python and JavaScript packages, compiled frontend and Python caches. |

**Adjacent Cowrie checkout.** Its 537 tracked files include the SSH/Telnet handlers, emulated shell and commands, output modules, test suites and sample data in `src/`. Its `docs/`, `etc/`, `docker/`, `bin/` and `var/` hold upstream documentation, configuration examples, image definitions, utilities and runtime layout. The additional `cowrie/athena/` contains a placeholder README. Describe Cowrie as the open-source sensor used by the project. Editing this checkout does not change the prebuilt image Compose runs.

## Viva answers and troubleshooting

- **What is the difference between an event and a session?** One login result or command is an event. Events sharing a session ID are grouped so the analyst can understand a whole connection.
- **How is the login rate calculated?** Total successful plus failed login attempts divided by the observed duration in seconds, multiplied by 60. The minimum denominator is one second.
- **How does the detector decide?** It computes an Isolation Forest score, adjusts it using session evidence and checks explicit rules. A rule match takes precedence and sets the score to at least 0.85. Otherwise the application flags the adjusted score at 0.50 or above.
- **Why Isolation Forest?** It can learn a baseline without labeled attacks. Random splits tend to isolate unusual feature combinations in fewer steps. The default training path generates 300 synthetic baseline records and configures 150 trees with 5% contamination. Contamination is a model setting, not a measured detection rate.
- **Where is the data?** Raw events go into daily `cowrie-logs-*` indices, enriched sessions into `athena-sessions`, and flagged records into `athena-alerts`.
- **What limitations can you defend?** The detector reads the most recent 5,000 raw events per pass. Grouping by session can miss a pattern distributed across many connections. Accuracy, false-positive rate and live latency require separate measurement.
- **If the dashboard is blank**, check [API health](http://localhost:8000/health), then compare the raw count before and after a benign session. Use `docker compose logs --tail 40 filebeat cowrie` if the count stays flat. If raw events rise but the verdict stays empty, inspect the API terminal, the installed client version and [recent sessions](http://localhost:8000/api/sessions).
- **If Docker is unavailable**, use the offline replay. If `/health` says `status: ok` but `ready_for_demo` is false, the API is responding and a required dependency is still unavailable.
