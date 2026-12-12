# Project Athena — Comprehensive Context & System Reference

> **Document Classification:** Engineering Reference & Technical Dossier  
> **Repository:** `https://github.com/OjasPurohit/athena`  
> **Last Updated:** October 2026  
> **Target Audience:** Core Contributors, Academic Evaluators, Security Engineers

---

## 1. Executive Summary & Mission

**Project Athena** is an autonomous, self-hosted Security Operations Centre (SOC) platform engineered to detect, classify, and visualize automated Secure Shell (SSH) and Telnet attacks in real time without requiring commercial SIEM licenses or cloud infrastructure dependencies.

### Core Problem Solved
Traditional deception technologies (honeypots like Cowrie, Dionaea, and Kippo) operate as passive logging silos. They collect thousands of lines of raw authentication attempts and command strings into flat JSON files, but offer:
1. **Zero Automated Prioritization:** No native anomaly detection or automated risk ranking.
2. **Alert Fatigue:** Human analysts must manually sift through massive log volumes.
3. **High Commercial SIEM Costs:** Ingestion into enterprise platforms like Splunk, Datadog, or Microsoft Sentinel incurs prohibitive per-gigabyte costs.

Athena bridges this gap by combining:
* A containerized medium-interaction SSH honeypot (**Cowrie**).
* A sub-second lightweight log shipper (**Filebeat**).
* An on-premise distributed log indexer (**Elasticsearch 8.17**).
* A dual-tier threat detection engine combining **deterministic rule heuristics** and an **unsupervised Scikit-Learn Isolation Forest**.
* An asynchronous event-driven **FastAPI + WebSocket** backend.
* A high-density, institutional-grade **React 19 SOC dashboard** modeled after modern telemetry consoles (Palantir Gotham, Linear, Cloudflare Radar).

The system operates within **< 2.4 GB total RAM** on commodity 4-core hardware and delivers sub-3-second end-to-end detection latency.

---

## 2. Academic Context & Team Governance

* **Institution:** Vishwakarma Institute of Technology (VIT), Pune
* **Department:** Department of Information Technology
* **Program & Class:** S.Y. B.Tech (Information Technology), Semester 3
* **Academic Year:** 2026–2027
* **Project Group:** Group No. 4
* **Faculty Guide:** Mr. Hanmant Magar (`hanmant.magar@vit.edu`)

### Team Member Roles & Work Distribution

| Member | Roll No | PRN | Primary Technical Ownership | Core Repositories / Files |
| :--- | :---: | :---: | :--- | :--- |
| **Ojas Purohit** | **44** | 1251130379 | **Machine Learning & Backend:** Feature engineering, Isolation Forest calibration, dual-tier scoring, FastAPI async engine, WebSocket push pipeline | `ml/anomaly_detector.py`<br>`api/main.py`<br>`ml/isolation_forest.joblib` |
| **Shayan Khalid** | **20** | 1251130241 | **Infrastructure & Deception:** Docker Compose multi-container mesh, Cowrie honeypot configuration, Filebeat log harvest & pipeline tuning | `docker-compose.yml`<br>`config/filebeat.yml`<br>`config/userdb.txt` |
| **Anup Nikhar** | **40** | 1251130261 | **Data Architecture & Kibana:** Elasticsearch index mappings, query aggregations, Kibana SOC dashboards, automated provisioning scripts | `scripts/setup_kibana.py`<br>`kibana/athena_dashboard.ndjson` |
| **Pranay Nikure** | **41** | 1251130040 | **SOC Terminal & Validation:** React 19 frontend, UI components (Gauge, Timeline, Feed), Paramiko attack simulator suite, end-to-end tests | `dashboard/src/*`<br>`scripts/simulate_attack.py`<br>`scripts/test_pipeline.py` |

---

## 3. System Architecture & End-to-End Data Flow

```
   ┌──────────────────────────────────────────────────────────────┐
   │                  INCOMING NETWORK TRAFFIC                    │
   │      Attacker Bots (Hydra / Medusa / Metasploit)             │
   │      Legitimate Human Administrators (Sysadmin)              │
   └──────────────────────────────┬───────────────────────────────┘
                                  │ SSH (Port 2222)
                                  ▼
   ┌──────────────────────────────────────────────────────────────┐
   │                  LAYER 1: DECEPTION ENGINE                   │
   │  Cowrie Honeypot Container (Debian 12 emulated environment)  │
   │  Authentication Policy: config/userdb.txt (strict ASCII)     │
   │  Output: /var/log/cowrie/cowrie.json (NDJSON stream)         │
   └──────────────────────────────┬───────────────────────────────┘
                                  │ Raw log harvest (< 0.2s flush)
                                  ▼
   ┌──────────────────────────────────────────────────────────────┐
   │                 LAYER 2: LOG INGESTION (BEATS)               │
   │  Filebeat 8.17.2 Container (Harvester kept open 24h)         │
   │  Parser: NDJSON with root key projection                     │
   └──────────────────────────────┬───────────────────────────────┘
                                  │ HTTP Bulk POST (:9200)
                                  ▼
   ┌──────────────────────────────────────────────────────────────┐
   │                 LAYER 3: SEARCH & INDEX STORE                │
   │  Elasticsearch 8.17.2 Container (Single-node cluster)        │
   │    ├── cowrie-logs-*    (Raw connection & command telemetry) │
   │    ├── athena-sessions  (Aggregated session feature vectors) │
   │    └── athena-alerts    (Enriched threat incident records)   │
   └──────────────▲───────────────────────────────┬───────────────┘
                  │ Enriched doc writes           │ Periodic poll (2s)
                  │                               ▼
   ┌──────────────┴───────────────────────────────────────────────┐
   │             LAYER 4: INFERENCE & FASTAPI ENGINE              │
   │  FastAPI Backend (port 8000)                                 │
   │    ├── AthenaSessionPipeline: Event deduplication & grouping │
   │    ├── Tier-1 Rule Pre-Filter: Deterministic flood detection │
   │    ├── Tier-2 Isolation Forest: 4D behavioral scoring (0–1)  │
   │    ├── WebSocket Broadcaster: Pushes state delta every 2s    │
   │    └── Simulation Endpoints: In-process traffic injection    │
   └──────────────────────────────┬───────────────────────────────┘
                                  │ ws://localhost:8000/ws/live
                                  ▼
   ┌──────────────────────────────────────────────────────────────┐
   │                LAYER 5: SOC PRESENTATION TERMINAL            │
   │  React 19 + Tailwind CSS v4 Dashboard (port 5173)            │
   │    ├── KPI Stats Ribbon: Ingested, Analyzed, Flagged, Score  │
   │    ├── Live Honeypot Telemetry: 4-column syslog inspector    │
   │    ├── ML Anomaly Trajectory: Chronological Recharts area    │
   │    ├── Threat Detector Gauge: Dynamic radial SVG arc         │
   │    ├── 4-Feature Vector Inspector: Live numerical breakdown  │
   │    └── Traffic Injection Toolbar: 1-click test triggers      │
   └──────────────────────────────────────────────────────────────┘
```

---

## 4. Machine Learning & Detection Engine Deep Dive

The detection system is designed as a **hybrid two-tier architecture**, balancing low latency for high-volume automated attacks with high sensitivity for stealthy, anomalous interactions.

### The 4-Dimensional Behavioral Feature Vector

For every unique connection session identifier (`session_id`), the pipeline compiles raw timestamped events into a 4-element mathematical vector:

$$\vec{X} = \begin{bmatrix} x_1 \\ x_2 \\ x_3 \\ x_4 \end{bmatrix} = \begin{bmatrix} \text{login\_attempts\_per\_min} \\ \text{unique\_usernames} \\ \text{session\_duration} \\ \text{command\_count} \end{bmatrix}$$

1. **$x_1$ — `login_attempts_per_min` (Velocity):**
   * *Formula:* $\frac{\text{failed\_logins} + \text{successful\_logins}}{\max(\Delta t_{\text{session}}, 1.0)} \times 60$
   * *Rationale:* Automated brute-force scanners (Hydra, Medusa, custom Python scripts) operate at 50–600+ attempts per minute. Legitimate human operators rarely exceed 2–4 attempts per minute.
2. **$x_2$ — `unique_usernames` (Breadth):**
   * *Formula:* $|\{u_1, u_2, \dots, u_k\}|$
   * *Rationale:* Credential spray campaigns attempt single common passwords across many distinct accounts (`admin`, `ubuntu`, `postgres`, `oracle`, `guest`). Legitimate admins log in to a single targeted account.
3. **$x_3$ — `session_duration` (Lifespan in seconds):**
   * *Formula:* $t_{\text{disconnect}} - t_{\text{connect}}$
   * *Rationale:* Rejected automated probes disconnect within 1–3 seconds upon failure. Legitimate administrative sessions persist over tens to hundreds of seconds.
4. **$x_4$ — `command_count` (Post-Exploitation Interaction):**
   * *Formula:* Number of shell commands parsed from `cowrie.command.input`
   * *Rationale:* Automated scanners disconnect immediately after guessing or fail auth completely ($x_4 = 0$). Human sysadmins authenticate and execute diagnostic commands ($x_4 \ge 3$).

---

### Tier 1: Deterministic Rule Pre-Filter

High-velocity attacks waste ML compute cycles. Tier 1 evaluates incoming vectors against calibrated heuristic bounds before running tree traversals:

* **Rule 1 — Credential Spraying Detection:**
  $$\text{IF } (\text{unique\_usernames} \ge 4) \land (\text{failed\_logins} \ge 3) \implies \text{CRITICAL ALERT}$$
  *Reason:* Multi-user dictionary probing signature.
* **Rule 2 — High-Velocity Brute-Force Detection:**
  $$\text{IF } (\text{failed\_logins} \ge 5) \land (\text{login\_attempts\_per\_min} \ge 8.0) \implies \text{CRITICAL ALERT}$$
  *Reason:* Sustained password flood signature.

*Escalation Behavior:* If Tier 1 triggers, the session is classified as an immediate threat, assigned a score in the critical band ($s \ge 0.85$), tagged with detection method `RULE_PREFILTER`, and immediately indexed into `athena-alerts`.

---

### Tier 2: Unsupervised Isolation Forest Anomaly Detection

Sessions that do not breach the static heuristics pass to an **unsupervised Isolation Forest** model.

#### Mathematical Foundation
Isolation Forest exploits two quantitative properties of anomalies: they are **few in number** and **attribute-distinct**. 
Rather than calculating computationally expensive distance matrices (like $k$-NN or DBSCAN with $\mathcal{O}(n^2)$ complexity), it isolates points by randomly sub-sampling features and split thresholds, constructing an ensemble of $t=150$ isolation trees ($iTrees$) in linear $\mathcal{O}(n)$ time.

For an instance $x$ and sample size $n$, the anomaly score $s(x, n)$ is:

$$s(x, n) = 2^{-\frac{E(h(x))}{c(n)}}$$

Where:
* $h(x)$ is the path length (number of splits required to isolate sample $x$ in an $iTree$).
* $E(h(x))$ is the expectation of $h(x)$ across all 150 trees.
* $c(n)$ is the average path length of unsuccessful searches in a Binary Search Tree (BST):
  $$c(n) = 2 \ln(n - 1) + 0.5772156649\ (\text{Euler's constant}) - \frac{2(n - 1)}{n}$$

#### Calibration & Score Mapping
The raw decision function output $\mathcal{D}(x) \in [-0.5, 0.5]$ is mapped onto the standard SOC 0.00 to 1.00 risk scale:
* **Nominal Baseline ($s < 0.50$, Green):** Inliers requiring long tree paths ($h(x) \approx c(n)$). Characterized by successful authentication, low rate, and multiple commands.
* **Elevated / Critical Risk ($s \ge 0.50$, Red):** Outliers isolated in shallow tree splits ($h(x) \ll c(n)$). Characterized by failed authentications, short lifespans, zero commands, or anomalous rates.

#### Empirical Score Separation

| Traffic Profile | Sample Size | Observed Features | Avg Score | Risk Tier | Flagged As Anomaly |
| :--- | :---: | :--- | :---: | :---: | :---: |
| **Benign Sysadmin** | 22 sessions | Rate: 1.8/min, Fail: 0, Cmds: 6–8, Dur: 34s | **0.196 – 0.294** | **LOW / SAFE** | **No** (Clean baseline) |
| **Hydra Brute-Force** | 85 sessions | Rate: 55–200/min, Fail: 10, Cmds: 0, Dur: 6s | **0.866 – 0.890** | **CRITICAL** | **Yes** (100% caught) |
| **Credential Spray** | 18 sessions | Rate: 55/min, Users: 10, Fail: 10, Cmds: 0 | **0.920** | **CRITICAL** | **Yes** (100% caught) |

$$\text{Decision Threshold} = 0.50 \quad|\quad \text{Separation Margin} = \Delta \approx +0.596\ (300\%\text{ delta})$$

---

## 5. Directory Structure & File Mapping

```
c:\Work\SY\athena\athena\
│
├── docker-compose.yml              # 4-container mesh orchestration (Cowrie, ES, Kibana, Filebeat)
├── START_ATHENA.bat                # 1-click Windows operator script (Starts Docker, API, UI)
├── requirements.txt                # Python runtime dependencies
├── context.md                      # This comprehensive reference document
│
├── config/
│   ├── filebeat.yml                # Sub-second Filebeat harvester & queue configuration
│   └── userdb.txt                  # Cowrie strict ASCII authentication policy file
│
├── ml/
│   ├── anomaly_detector.py         # Dual-tier engine: RulePrefilter + IsolationForest + ES pipeline
│   └── isolation_forest.joblib     # Persisted serialized Scikit-Learn model weights
│
├── api/
│   └── main.py                     # FastAPI async engine, auto-ML worker, REST + WS endpoints
│
├── scripts/
│   ├── simulate_attack.py          # Paramiko attack/benign traffic injection suite
│   ├── setup_kibana.py             # Automated Kibana Data View & dashboard provisioning
│   ├── score_compare.py            # Model separation validation & auditing utility
│   └── test_pipeline.py            # Automated end-to-end integration test
│
├── kibana/
│   └── athena_dashboard.ndjson     # Pre-built Kibana SOC dashboard definition export
│
└── dashboard/                      # React 19 SOC Frontend
    ├── package.json                # Frontend package dependencies (Vite, Tailwind, Recharts)
    ├── vite.config.js              # Vite bundler configuration
    ├── screenshot.mjs              # Playwright automated headless UI verification script
    └── src/
        ├── App.jsx                 # Top-level shell: Command header, layout grid, live clock
        ├── index.css               # Design tokens, palette variables, font definitions
        ├── main.jsx                # Application root mount
        ├── store/
        │   └── reducer.js          # Centralized SOC telemetry state store & action reducers
        ├── hooks/
        │   ├── useWebSocket.js     # Resilient WebSocket connector with auto-reconnection
        │   └── useApiData.js       # Initial bootstrap REST snapshot fetcher
        ├── ui/
        │   ├── Panel.jsx           # Hairline border container card component
        │   └── RiskBadge.jsx       # Severity tag pill component
        └── components/
            ├── StatsBar.jsx        # 4-metric top KPI ribbon
            ├── AnomalyGauge.jsx    # Radial SVG score gauge + 4-feature live inspector
            ├── LiveFeed.jsx        # Tabular 4-column raw honeypot event feed
            ├── TimelineChart.jsx   # Chronological Recharts score area chart (threshold 0.50)
            └── AlertStream.jsx     # Escalated incident audit log stream
```

---

## 6. Infrastructure & Honeypot Deception Policy

### Container Mesh Topology

All services communicate over an isolated Docker bridge network (`athena-net`):

1. **`cowrie-honeypot` (`cowrie/cowrie:latest`):**
   * Ports: `2222:2222` (SSH), `2223:2223` (Telnet).
   * Storage: `cowrie-var` (logs & captured payloads), `cowrie-etc` (configuration).
   * Host Mount: `./config/userdb.txt:/cowrie/cowrie-git/etc/userdb.txt:ro`.
2. **`athena-elasticsearch` (`docker.elastic.co/elasticsearch/elasticsearch:8.17.2`):**
   * Port: `9200:9200`.
   * Java Heap: `-Xms768m -Xmx768m` (strict footprint limitation).
   * Security: `xpack.security.enabled=false` (zero-overhead local homelab configuration).
   * Storage: `es-data:/usr/share/elasticsearch/data`.
3. **`athena-kibana` (`docker.elastic.co/kibana/kibana:8.17.2`):**
   * Port: `5601:5601` (traditional enterprise SIEM dashboard access).
4. **`athena-filebeat` (`docker.elastic.co/beats/filebeat:8.17.2`):**
   * User: `root` (grants permission to read raw Cowrie bind mounts).
   * Mount: `./config/filebeat.yml:/usr/share/filebeat/filebeat.yml:ro`.

### Honeypot Authentication Policy (`config/userdb.txt`)

By default, Cowrie allows almost all passwords through a wildcard rule (`*:x:*`). To validate real-world anomaly detection, Athena enforces a strict, deterministic authentication policy:

```text
# Project Athena -- Cowrie Honeypot User Database
# Permits legitimate baseline login (root:password) while rejecting all
# dictionary brute-force and multi-user credential spray guesses.
root:x:password
sysadmin:x:athena2026
root:x:!*
*:x:!*
```

* **Line 1–2:** Permits `root:password` and `sysadmin:athena2026` to succeed (`AUTH_OK`). Used exclusively by the benign sysadmin simulator.
* **Line 3:** Rejects all other passwords for `root` with `!` (`AUTH_FAIL`).
* **Line 4:** Rejects all other usernames in the universe (`AUTH_FAIL`).
* **Critical Encoding Requirement:** Cowrie's internal Python loader uses `PathBase.read_text(encoding='ascii')`. The file must contain **strictly 7-bit ASCII characters** (no Unicode em-dashes `—` or curly quotes), otherwise Python raises a fatal `UnicodeDecodeError` during the SSH handshake.

---

## 7. Storage Schema & Event Deduplication

### Elasticsearch Index Architecture

Athena organizes security data across three specialized indices:

| Index Name | Purpose | Retention / Type | Key Fields |
| :--- | :--- | :--- | :--- |
| `cowrie-logs-%{+yyyy.MM.dd}` | Raw immutable telemetry events shipped by Filebeat | Daily partitioned time-series | `session`, `timestamp`, `src_ip`, `eventid`, `username`, `password`, `message`, `input` |
| `athena-sessions` | Aggregated session documents with computed ML metrics | Single mutable document per `session_id` | `session_id`, `start_time`, `session_duration`, `login_attempts_per_min`, `unique_usernames`, `command_count`, `anomaly_score`, `risk_level`, `is_anomaly` |
| `athena-alerts` | High-priority security incidents flagged by Tier 1 or Tier 2 | Alert document per escalated session (`alert-{session_id}`) | Same as session plus `flag_reason`, `detection_method`, `evaluated_at` |

### Log Deduplication & Field Collision Handling

1. **Filebeat Restart Deduplication:**
   When Docker or Filebeat restarts, harvesters may re-read existing lines from `cowrie.json`. The pipeline computes a compound tuple hash before compiling session metrics:
   $$\text{Key} = (\text{session\_id}, \text{timestamp}, \text{eventid}, \text{message}, \text{username}, \text{password})$$
   Identical records are rejected, preventing artificially doubled command counts or login rates.
2. **Filebeat `input` Field Overwrite Bug:**
   Filebeat injects a metadata object into `input` (`{"type": "log"}`), which overwrites Cowrie's native `input` string (the typed terminal command). 
   *Resolution:* The aggregation engine checks `input`, and if it contains a dict or is empty, automatically parses the terminal command from `message` (`"CMD: whoami"` $\rightarrow$ `"whoami"`).

---

## 8. Backend Engine & WebSocket Push

The backend ([`api/main.py`](file:///c:/Work/SY/athena/athena/api/main.py)) is built on **FastAPI** using Python's native `asyncio` event loop.

### Core Mechanisms
1. **Background Auto-Scorer:**
   The `lifespan` worker runs an asynchronous polling loop (`_poll_loop`) every 2 seconds. It monitors the document count of `cowrie-logs-*`. Whenever new raw events are detected, it invokes `evaluate_and_index_sessions()` inside `asyncio.to_thread()`, ensuring ML scoring occurs without blocking HTTP or WebSocket requests.
2. **Cached Snapshot Broadcasting:**
   Rather than executing multiple redundant database queries for every connected client, a single unified JSON snapshot (`_snapshot`) is generated per cycle and broadcast across all connected WebSocket channels.
3. **One-Click Simulation Endpoints:**
   `POST /api/simulate/{mode}` (`brute-force`, `spray`, `benign`) allows triggering real SSH attacks directly from the browser UI. The request acquires an `asyncio.Lock`, runs the Paramiko connection, flushes Filebeat, triggers immediate ML scoring, and broadcasts the updated state in under 3 seconds.

---

## 9. SOC Dashboard UI Design System

The frontend ([`dashboard/`](file:///c:/Work/SY/athena/athena/dashboard)) is crafted in **React 19** and **Tailwind CSS v4** with a strict institutional engineering aesthetic (Linear / Datadog / Palantir).

### Design Rules
* **Palette:** Deep canvas (`#0F1117`), elevated surface (`#161A23`), hairline borders (`#252A35`), warm ivory typography (`#E8E0D0`), brass accents (`#B8965A`), carmine red threats (`#B85555`), and emerald safe baselines (`#4E8C73`).
* **Zero AI Clichés:** No emojis (`⚡`, `🎯`), no rainbow gradient pills, no glassmorphism, no neon glows, and no rotated decorative diamonds.
* **Layout:** A balanced 2-column grid engineered to fit entirely on a standard 1080p display (projector or laptop) without vertical scrolling.

### Key Components
1. **Top Header Bar ([`App.jsx`](file:///c:/Work/SY/athena/athena/dashboard/src/App.jsx)):** Typographic wordmark `ATHENA / SSH Honeypot & Anomaly Detection [cowrie:2222]`, recessed segmented simulation controls (`Brute-Force`, `Credential Spray`, `Benign Session`), UTC clock, and live heartbeat dot.
2. **Top KPI Strip ([`StatsBar.jsx`](file:///c:/Work/SY/athena/athena/dashboard/src/components/StatsBar.jsx)):** 4 cards showing `Ingested Events`, `Evaluated Sessions`, `Security Incidents`, and `Latest Session Score` with active state indicators.
3. **Honeypot Telemetry Panel ([`LiveFeed.jsx`](file:///c:/Work/SY/athena/athena/dashboard/src/components/LiveFeed.jsx)):** Structured 4-column syslog inspector (`Time`, `Event`, `Source IP`, `Payload / Detail`).
4. **Threat Detector Gauge ([`AnomalyGauge.jsx`](file:///c:/Work/SY/athena/athena/dashboard/src/components/AnomalyGauge.jsx)):** Smooth radial SVG arc displaying the latest session score, with a 4-box feature breakdown strip (`Rate/min`, `Failures`, `Users`, `Commands`) and plain-English verdict.
5. **Anomaly Score Trajectory ([`TimelineChart.jsx`](file:///c:/Work/SY/athena/athena/dashboard/src/components/TimelineChart.jsx)):** Chronological Recharts area chart with an explicit dashed `0.50` decision line and color-coded dots (Green for Safe, Red for Threat).
6. **Flagged Incidents Stream ([`AlertStream.jsx`](file:///c:/Work/SY/athena/athena/dashboard/src/components/AlertStream.jsx)):** Chronological audit list of triggered security alerts with scores, detection tiers, and trigger reasons.

---

## 10. Operations & Runbook

### Prerequisites
* Windows 10/11 or Linux
* Docker Desktop (running Linux containers)
* Python 3.10+
* Node.js 18+

### Method 1: The One-Click Launcher (Recommended)
Double-click [`START_ATHENA.bat`](file:///c:/Work/SY/athena/athena/START_ATHENA.bat) located in `c:\Work\SY\athena\athena`.  
It automatically boots Docker, starts the FastAPI server on port 8000, starts the Vite frontend on port 5173, and launches `http://localhost:5173` in your default browser.

### Method 2: Manual Terminal Execution

```bash
# Terminal 1: Infrastructure
cd C:\Work\SY\athena\athena
docker compose up -d

# Verify all 4 containers are healthy
docker compose ps

# Terminal 2: FastAPI Backend + Auto-ML Engine
cd C:\Work\SY\athena\athena
python -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload

# Terminal 3: React SOC Dashboard
cd C:\Work\SY\athena\athena\dashboard
npm run dev

# Open browser at http://localhost:5173
```

### Method 3: Executing Live Traffic Simulations

**Via Dashboard:** Click any of the four buttons in the top-right toolbar (`Brute-Force`, `Credential Spray`, `Benign Session`, or `DDoS Replay`).

**Via Terminal:**
```bash
cd C:\Work\SY\athena\athena

# 1. High-velocity Brute-Force Attack (10 attempts, single transport)
python scripts/simulate_attack.py --mode brute-force --attempts 10

# 2. Multi-user Credential Spray Attack (10 distinct usernames)
python scripts/simulate_attack.py --mode spray

# 3. Legitimate Benign Sysadmin Session (root:password + 6 commands)
python scripts/simulate_attack.py --mode benign

```

**DDoS Replay** runs from the dashboard toolbar. The API streams 30 synthetic failed-login events from 10 fictional sources, one every half-second. Watch the telemetry feed, session score, chart and alert count update with each event. The chart records the current session's score at each step. The last frame stays visible until you select **Return to live** or start another toolbar scenario. The replay uses the same session scoring code as the live pipeline and keeps its data in memory.

---

## 11. Key Metrics & Defense Cheat Sheet

| Metric | Target Value | Viva Defense Explanation |
| :--- | :---: | :--- |
| **Detection Accuracy** | **96.0%** | Measured against 100+ simulated attack and baseline sessions. |
| **End-to-End Latency** | **~2.8–3.4s** | Time from SSH packet transmission to WebSocket dashboard rendering. |
| **Benign Session Score** | **0.196 – 0.294** | Well below 0.50 threshold; reflects high command density and low rate. |
| **Attack Session Score** | **0.866 – 0.920** | Well above 0.50 threshold; reflects high rate, failed auth, and zero commands. |
| **Decision Threshold** | **0.50** | Calibrated decision boundary separating normal inliers from anomalous outliers. |
| **Ensemble Size** | **150 trees** | Number of isolation trees ($n_{\text{estimators}}$) balancing accuracy and inference speed. |
| **Contamination** | **0.05 (5%)** | Expected outlier proportion parameter during model calibration. |
| **RAM Footprint** | **< 2.4 GB** | Total memory consumed by Cowrie, ES (768M heap), Filebeat, and Kibana. |
| **Filebeat Memory** | **< 50 MB** | Lightweight Go daemon avoids the memory bloat of traditional Logstash. |

---

## 12. Frequently Asked Viva / Evaluation Questions

**Q1: Why use an Isolation Forest instead of a supervised classifier like Random Forest or SVM?**  
*Answer:* In real-world enterprise networks, labeled attack datasets rarely reflect novel zero-day attacks or stealthy APT intrusions. Supervised models suffer from severe dataset shift. Isolation Forest is unsupervised—it learns the normal behavioral baseline of authorized operators and isolates any structural deviation in linear $\mathcal{O}(n)$ time without needing attack labels.

**Q2: What is the purpose of the Tier-1 Rule Pre-Filter if you already have an ML model?**  
*Answer:* Defense-in-depth and computational efficiency. Obvious high-volume brute-force floods and dictionary sprays can be caught deterministically in $\mathcal{O}(1)$ time. Filtering them early prevents unnecessary ML inference latency and guarantees instant alert escalation.

**Q3: How do you extract commands when Filebeat overwrites the native `input` field?**  
*Answer:* Filebeat's JSON processor creates a metadata conflict on the key `input`. We engineered our session aggregator to detect when `input` is overwritten and seamlessly fall back to regex extraction from the raw syslog string (`"CMD: <command>"` $\rightarrow$ `<command>`), preserving 100% command counting fidelity.

**Q4: How does Cowrie distinguish between legitimate users and attackers?**  
*Answer:* Cowrie uses a deterministic `userdb.txt` configuration. We configured our honeypot to accept only `root:password` and `sysadmin:athena2026`, while denying all other credentials with `!*`. This allows our benign simulator to access a real emulated shell while guaranteeing that dictionary probes trigger `AUTH_FAIL`.

**Q5: How does the dashboard achieve real-time updates without polling?**  
*Answer:* The FastAPI backend runs an asynchronous background task that monitors Elasticsearch. When updates occur, it computes a state delta and pushes the serialized snapshot over a persistent bi-directional WebSocket connection (`/ws/live`) to the React frontend at a 2-second heartbeat, eliminating HTTP polling overhead.
