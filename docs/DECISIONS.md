# Decisions and version register

## Phase 2 implementation

The local stable SDK was Flutter 3.50.3 with Dart 3.14.3. The SDK lock was read-only, so builds used a temporary copy of the SDK and package cache. The compiler and Windows SDK were present even though Visual Studio discovery reported an incomplete installation. Flutter assembled the AOT assets, then MSVC compiled the desktop runner directly against the release Flutter engine. Standard platform jobs are defined in [console CI](../.github/workflows/console.yml).

Follow the official [standalone migration](https://docs.flutter.dev/release/breaking-changes/material-ui-and-cupertino-ui). The [lockfile](../app/pubspec.lock) records the complete offline resolution, including material_ui 1.13.0, http 1.6.0 and web_socket_channel 3.0.3. The installed SDK and design package were newer than the preferred two-week window. The available cache permitted a build without modifying the user's SDK. Use [generated Dart readers](../app/tool/generate.py) rather than manually duplicating wire types. The [acceptance record](PERF.md) details dependency substitutions and outstanding work.

## Phase 1 implementation

Run v2 as a separate single-worker FastAPI application so the existing dashboard and locally modified backend remain independent. Offline fixtures and live reads cannot mix. The isolated service uses separate scope credentials and read-only Elasticsearch queries. Operational limits, reset semantics and validation commands are in [API.md](API.md).

The [v2 requirements](../requirements.txt) pin [FastAPI 0.128.8](https://pypi.org/project/fastapi/0.128.8/) and [Pydantic 2.12.5](https://pypi.org/project/pydantic/2.12.5/). Both releases were checked on PyPI. These are the schema generators used in the tested Python 3.11 environment. Pinning them keeps exported schemas comparable without changing v1. Other dependencies use compatibility ranges. The [load record](v2-load.json) lists the tested transport and measurement versions. Use a private deployment assessment before any remote use.

## Preserve v1

Keep Python, FastAPI, asyncio, Filebeat and Elasticsearch. Keep the current dashboard, detector and API compatible. Separate B0 rules, B1 raw four-feature forest and a third legacy composite comparator so heuristic overrides do not contaminate attribution. Do not change ownership without agreement.

| Layer | Existing constraint or resolution | Decision |
|---|---|---|
| Infrastructure | Compose (archived) pins Elasticsearch, Kibana and Filebeat to 8.17.2. Cowrie uses latest. | Preserve this combination for isolated v1 comparison only. Resolve supported matching releases and immutable image digests before any deployment. |
| Python | [Requirements](../requirements.txt) use ranges. Runtime capture (archived) records the complete local package list including Python 3.11.9, Elasticsearch client 8.17.2, scikit-learn 1.8.0, FastAPI 0.162.0 and Pydantic 2.14.2. | Installed versions are observations. Preserve model and environment hashes for comparison. Validate a separate locked environment before adoption. |
| React | Current npm lock (archived) is the exhaustive resolution including transitives. Direct versions (archived) include React 19.2.8, Tailwind 4.3.3 and Vite 8.2.2 with Node 24.19.0 locally. | Existing lock has local changes. Keep it with the UI owner. Match its Vite engine range instead of assuming Node 18. |
| Flutter | [Stable release notes](https://docs.flutter.dev/release/release-notes), [installation](https://docs.flutter.dev/install/manual) and [migration guide](https://docs.flutter.dev/release/breaking-changes/material-ui-and-cupertino-ui) support the 3.50 family and standalone material_ui and cupertino_ui transition. [Riverpod versions](https://pub.dev/packages/flutter_riverpod/versions) list stable 3.x. | No new pins in Phase 0. Verify current stable patch, bundled Dart 3.x, release age of at least two weeks where possible, platform support and package compatibility immediately before locking. The exact release date in the prompt is not relied on. |

## Proposed contract and product choices

Use Pydantic as schema authority. Export OpenAPI and socket schemas, generate typed Dart clients and verify them against shared fixtures. Use sealed Dart messages, a Riverpod connection owner and deep-link routing. Start with Windows desktop and focused Android views. Treat WebAssembly as conditional on profiling. Leave iOS outside scope. Measure chart implementations before choosing.

Authenticate over HTTPS and WSS except loopback development. Scope bearer tokens, redact logs and mask addresses by default. Separate alert admission from ranking. Count first admission once per session per UTC day pending operator choice. Adjust thresholds for demand and enforce a separate hard ceiling. Treat decayed tail estimates as empirical ranks pending calibration evidence.

## Management access requires a choice

| Option | Benefit | Cost or constraint |
|---|---|---|
| Tailscale (recommended for the team) | Device enrollment and identity controls simplify laptop and mobile access | Requires acceptance of the coordination service and review of account terms |
| WireGuard | Self-managed peer and route policy | Team handles key rotation, routing and revocation |
| Allow-listed authenticated TLS proxy | Supports browser clients without a tunnel | Address churn and proxy exposure complicate isolation. Keep behind private access if public management is prohibited. |

Keep administrative services private with either overlay. No public exposure from home, hostel or college. Require separate approval for host, cost, collection, outbound controls and release. Keep secrets outside Git. Questions and proposed schedule (archived).

## Phase 6 reproducibility

The [evaluation lock](../research/baseline/requirements.lock) records the exact CPython 3.11.9 Windows environment used to reproduce the synthetic results. It constrains an isolated evaluation environment only. It includes the observed scientific stack and its runtime dependencies, excludes optional Django and external detector adapters, and leaves the operational requirements unchanged. The versioned PyPI records were checked on 19 December 2026. The reason to retain these versions is reproducibility of the archived experiment. See [the verification report](../research/baseline/verification.json).

## Consolidation

Athena now uses a single FastAPI backend and Flutter console. The [current manuscript](../research/Athena.tex) compiles independently. Older notes above describe the migration history.
