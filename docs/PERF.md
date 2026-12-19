# Phase 2 acceptance record

Windows x64, 18 December 2026. The portable desktop application and web bundle built. Android and long-duration performance acceptance remain open.

## Evidence

| Check | Observation | Scope |
|---|---|---|
| [Flutter analyzer](console-analysis.txt) | Clean | Strict inference, casts, raw types and Flutter lints |
| [Test suite](console-tests.txt) | 20 passed | All views at 1366 × 900 and 390 × 844, contrast, endpoint policy, offline playback, golden comparisons and loopback transport |
| [Windows frame sample](console-frames.json) | 2,800 updates in 14.001 s. 661 frames reported during the 10 s observation window. P95 total span 8.537 ms. No reported span above 16 ms. | Hidden Windows release runner. One sample, Flutter timing batches, fixture session and event updates only. Does not establish visible display cadence. |
| [Startup and memory](console-frames.json) | 873 ms from Dart entry to first raster. The event list retained 500 records. | Excludes process and engine startup. RSS sampled every 200 updates. No two-hour soak. |
| [Windows package](console-builds.json) | 12,798,750 bytes zipped | Release executable started in a hidden window and remained responsive in the smoke check. No installer or code signing. |
| [Web package](console-builds.json) | 45,309,559 bytes unpacked and 15,292,624 bytes zipped | WebAssembly with local renderer resources and JS fallback. Secondary preview only. Browser frame times, private hosting and proxy integration unverified. |

The [probe](../app/test/probe.dart) exercises the dashboard with a synthetic record every five milliseconds. It includes Dart model construction, bounded insertion, scheduling and painting. It excludes JSON decoding, HTTP, WebSocket latency, backend scoring and actual network traffic. The probe ran before the final server queue-order handling adjustment. It used a three-second warm-up, a ten-second observation window and one final second. Reproduce with a separate release build targeting test/probe.dart in a writable working directory. The instrumented executable writes probe.json and exits. The distributed application uses lib/main.dart.

The loopback test launches the real Python Athena service with ephemeral credentials. It exercises a failed scope check, fixture insertion, budget changes, a 50× server replay, fresh snapshots, and rejection of an admin token at the read handshake. It does not exercise Elasticsearch or physical devices. The [desktop](../app/test/goldens/console-1366.png) and [phone](../app/test/goldens/console-390.png) images are widget-test renders.

## Outstanding acceptance

- Android SDK unavailable. A native notification channel and foreground alert handling are present but unverified. No APK was produced. The CI Android job is configured but has not run.
- Run full visible-window cold start, sustained UI and memory measurements on target hardware. Compare isolate decoding with synchronous decoding and the painter with a maintained chart package. No speedup claim.
- The connection uses a single ChangeNotifier and Flutter navigation. Riverpod, go_router and chart packages were unavailable in the offline cache. No external packages were simulated.
- The membership graph uses deterministic radial positions for up to six session labels with a full list below. Force-directed source and fingerprint links, stage inference, learned feature weights, rank agreement, PR/ROC curves, drift analysis, time-to-flag, real recordings and ASN/country data are outstanding. No invented metrics are displayed. Command playback uses retained event times. The service supplies hashed identifiers and does not expose a configurable IP display policy.
- Rehearse connection loss, keyboard navigation, screen-reader and projector use with the team. Keep the React dashboard until acceptance.
