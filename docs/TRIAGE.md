# Running Athena-Triage locally

Use the Athena repository. Follow [service setup](API.md) to create the virtual environment and local token file. Keep the tokens private. Install the additional dependencies and launch a single local worker in PowerShell.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
$env:ATHENA_TRIAGE = "1"
$env:ATHENA_V2_SOURCE = "offline"
& $py -m uvicorn api.main:app --env-file .env --host 127.0.0.1 --port 8001 --workers 1
```

Extract the Windows archive and run Athena.exe beside its data directory. The web archive is a secondary offline preview. Serve its extracted directory with `python -m http.server 8080 --bind 127.0.0.1` and open http://127.0.0.1:8080. A browser connection to the API across origins has not been verified. In the Windows app's Settings, connect to http://127.0.0.1:8001 with the read token. Use the admin scope for replay controls. Inspect session details and Model Lab. The bundled classroom recording is static. The short offline replay alone cannot train the full detector bank. For warm-model measurements use the offline checks below.

The default ATHENA_TRIAGE=0 retains the compatibility scoring path. Restarting the worker resets its models, identifiers and budget. Do not combine independent workers for a shared daily budget. The optional Elasticsearch adapter polls the newest 1,000 raw records. A burst can overflow this window. This path was tested with a mock. No live completeness claim is warranted.

## Decision path

1. Update counters and timing statistics for each event. Keep up to 64 recent gaps and cap per-session sets at 128. Use keyed digests for identifiers, pair order and normalized command sequences. Estimate client rarity and smoothed bigram surprisal with decaying Count-Min counters. Missing timing and common-password evidence is represented by -1 where applicable. Command stage tags are heuristics.
2. Score before learning. Ordinary updates within 50 ms reuse the previous decision. Event counts 1, 2, 4, 8, 16, 32, 64 and closure bypass this limit. Prefix training also samples crossings of 1, 5, 15 and 60 seconds. Batch models freeze after 128 training prefixes. Streaming models continue learning.
3. For each detector, compare its score with up to 512 prior values weighted with a 128-observation half-life. This is an exact bounded window. It lacks distributed sketch merging and has no formal coverage guarantee.
4. Match closed-session representatives using 48 MinHash coordinates in 16 bands of three. Verify candidate agreement at 0.55. Active prefixes can query the index. The default limit is 512 campaigns with a one-day inactivity timeout and 64 HyperLogLog registers per campaign. Source address is excluded from matching. The default engine retains 256 sessions for up to one hour of inactivity and 16,384 deduplication keys.
5. Priority is 50% anomaly, 25% campaign novelty, 10% typed fraction and 15% stage evidence. A new campaign receives novelty 1. Existing campaign novelty combines dissimilarity, age decay and inverse size. The fixed weights are design choices. B0 supplies anomaly until D6 has 32 reference scores. The admission threshold begins at 0.65, then uses adaptive tail feedback with a separate UTC daily ceiling. The default is 20 admissions. Budget persistence across restarts remains open.

## Detector coverage

| ID | Tested local model |
| --- | --- |
| B0 and B1 | Two rule baseline and a 150-tree forest refit on the four original features. Saved v1 weights are not loaded. |
| D1 | Full-feature Isolation Forest. A prior synthetic window selected 48 trees by rank agreement with a 96-tree model. |
| D2 | Local random hyperplane isolation forest |
| D3 and D3b | Local half-space trees and streaming standardized distance |
| D4 | Scikit-learn novelty LOF |
| D6 | Fixed mean of the five component anomaly ranks. No claim of optimal subset selection. |

Optional external adapters for isotree, River and PyOD were unavailable for testing. The optional autoencoder was omitted. B1 and D1 use depth-weighted path mass reduction. Other model-specific explanations use median replacement. The live explanation uses B0 or D1 evidence alongside priority components. Direction for numeric features indicates relative position against the training median. These are partial indicators of the decision.

The optional common-password lookup uses the [Django validator resource](https://docs.djangoproject.com/en/3.2/_modules/django/contrib/auth/password_validation/) credited to Royce Williams. Only keyed membership digests are retained. [Django software licence](https://github.com/django/django/blob/main/LICENSE) is BSD 3-Clause. Independent data redistribution rights remain unverified. No list is bundled here. The local checks ran without Django.

## Reproduce the offline checks

```powershell
& $py -m api.export --check
& $py app/tool/generate.py --check
& $py -m unittest discover -s tests/triage -v
& $py -m unittest discover -s tests/service -v
& $py -m ml.triage.checks
& $py -m ml.triage.soak
```

See [test results](triage-tests.txt), [Flutter verification](triage-flutter.txt), [package checksums](triage-builds.json) and [evidence review](CONTRIBUTIONS.md). The [socket load run](triage-v2-load.json) exercises the compatibility path. The [timing check](triage-checks.json) isolates engine processing after warm-up and excludes network and UI time. Retention limits bound application state, while process memory also includes allocator and library effects.

## Local evaluation cross-check

The separate working-tree evaluation harness was checked with 500 synthetic sessions, five chronological folds and seed 42. Earlier fold runs fitted detectors without recording rank references, leaving D6 constant. The corrected training loop scores each training prefix before learning. Held-out scoring does not update detector parameters or tail references. Feature context advances chronologically. Campaign expiry still follows the event clock.

The [corrected replay](triage-replay.json) measures final session rankings. The generator defines positives by introducing a fresh family. Campaign novelty therefore has a direct advantage. Perfect priority average precision here measures recovery of this fixture design. It provides no human-operation or real-world accuracy estimate. Early flags and budget behavior were tested separately. The first two no-prefix folds have fewer than 128 training sessions, so their batch models stay cold. Exclude this comparison from conclusions about prefix training.

The separate two-hour checkpoint stopped reporting after about 95 minutes. A completed [35,000-event check](triage-soak.json) is available. Longer continuous stability, labelled evaluation and field validation remain open.
