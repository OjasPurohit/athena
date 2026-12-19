# Phase 4 evaluation · 19 December 2026

**The final ranking was useful on the generated data, but early admission missed both targets.** Across five held-out days the queue admitted 17 of 52 new families. Recurring families occupied the other 83 slots. The primary engineering concern is how the queue spends the daily budget as events arrive.

![Ranking and admission results](../research/baseline/figures/triage.png)

## Evidence and interpretation

Two local runs reproduced the ranking, ablation, drift and admission results. See the [comparison hashes](phase4-repeat.json). The [protocol](EXPERIMENTS.md) was locked in commit 637b731 after earlier exploratory work. [Phase 4 results](../research/baseline/tables/phase4.json) include the environment, seed, input digest, daily metrics, matched comparisons, bootstrap intervals and the engineered drift test. [Tests](phase4-tests.txt) were run on a clean export of the relevant tracked files.

| Question | Measured result | Interpretation |
| --- | --- | --- |
| H1. Does the expanded forest improve rankings? | D1 average precision 0.705 versus B1 0.148. Paired difference +0.557 with 95% interval [0.503, 0.605]. Precision at 20 rose from 0.15 to 0.47. | Mixed. Removing timing raised D1 AP to 0.815. Removing credential features reduced it to 0.508. Human identification remains untested. |
| H2. Did the right sessions enter early? | 16 of 100 eventual daily top-20 sessions entered before event 4. Daily mean 16%, 95% interval [11%, 21%]. Of 428 recurring sessions, 83 entered the queue (19.4%). | Failed the 50% early-share target and the 10% recurring-session ceiling. A recurring family is a synthetic negative, which has no necessary relationship to harmless activity. |
| H3. Does approximate grouping reproduce exact grouping? | On 180 generated sessions, ARI and NMI both equalled 1.0. The sketch peaked at 94,938 traced Python bytes. | Passed the engineering thresholds on the reused fixture. The reference uses the same tokens. The result establishes neither identity nor external agreement. |
| H4. Does the policy track the daily count during drift? | On eight artificial days, capped adaptive mean absolute error was 0.25 versus 3.125 fixed. The paired difference was −2.875 alerts/day, 95% interval [−5.00, −0.75]. | All days fell within two slots of 10 and none exceeded 10. Meeting the count target alone did not ensure good ranking at admission. |

### Ranking versus admission

The [ranking table](../research/baseline/tables/cross_validation.csv) shows D6 at 0.908 average precision, with a 95% interval of [0.836, 0.973]. The combined priority scored 0.840. [Removing campaign novelty](../research/baseline/tables/ablations.csv) reduced priority AP to 0.815. A final-only model scored almost perfectly on final sessions yet admitted only 10 of 52 new families. This is why final AP and early admission are reported separately.

| Admission policy | Slots used | New families caught | Recurring sessions admitted | Eventual top 20 admitted early across five days |
| --- | ---: | ---: | ---: | ---: |
| Full | 100 | 17 of 52 | 83 | 16 of 100 |
| Final-only training | 100 | 10 of 52 | 90 | 10 of 100 |
| Ceiling removed | 273 | 51 of 52 | 222 | 39 of 100 |

For admitted sessions the median first flag was event 3 at 1.82 seconds. We retained 380 misses in the denominator. At least one priority swing of 0.25 or greater occurred in 123 of 480 sessions. Removing the ceiling preserved threshold feedback. The [daily results](../research/baseline/tables/admissions.csv) show the extra cost, while the [drift test](../research/baseline/tables/budget_drift.csv) uses an independent score stream. The next experiment should test paced admission on fresh days with the same 20-slot ceiling. Avoid tuning against these test days.

### How the replay works

- The generator uses seed 19026, 960 sessions and seven observations per session. Membership of a newly assigned family defines a positive. The outcomes and family IDs stay outside the model. A negative denotes a recurring family.
- The five expanding training windows contain 424 through 808 sessions. Each reserves 48 validation sessions and a full 96-session test day. One-hour embargoes separate train, validation and test. The session feature context advances in event order, including observations outside model-fitting windows. The synthetic sessions do not overlap. This limits transfer to busy deployments.
- Detector fitting uses earlier prefixes. During each test day detector parameters and empirical tail references stay fixed. Campaign representatives expire by event time. Admission feedback starts fresh each day. Final ranking and partial-session admission are computed separately. The same full-model final ranking defines the early target for every policy.
- The [day scores](../research/baseline/tables/day_scores.csv) use non-interpolated average precision, chronological tie-breaking at k and whole-day bootstrap resampling with seed 42. Five test days and overlapping training histories limit inference. Ablations mask only the specified numeric inputs. Campaign tokens stay intact except for the campaign ablation.
- The separate online engine check processed 6,720 events at 624 events/s. Event latency was 1.44 ms at p50 and 2.67 ms at p95. Sampled peak process RSS and the median of the final ten samples were both 224,649,216 bytes. This includes the Python evaluation process and excludes transport, indexing and UI work. The [short soak](phase4-soak.json) processed 72,674 events in 120 seconds. Its final five RSS readings spanned 233,472 bytes. The reduced test limits were 64 sessions, 32 campaigns and 8,192 recent event IDs. The earlier two-hour checkpoint is incomplete.

### Offline label checks

After 100 warm-up sessions, five inert record patterns were scored in memory. Separate records used seeded run IDs and start/end times. The join requires a unique source, port and overlapping time in both directions. Unknown and ambiguous matches stay outside the labelled population. All five matched. Irregular timing and a fresh marker sequence were admitted on their first event. The reordered markers, long gaps and changed client were missed. A first-event flag cannot establish recognition of an entire sequence.

These checks cover event shape, correlation and latency only. They cannot reproduce an interactive operator, a live network or realistic background traffic. No live traffic generator is part of this evaluation.

## Reproduce

From the inner repository in a Python 3.11 environment, install requirements-eval.txt and requirements-test.txt. GNU Make uses GNUmakefile. The Windows run used NMake on that same file. Choose one of the following equivalent entry points.

```powershell
make eval
nmake /NOLOGO /F GNUmakefile eval
python -m eval.harness
```

The run regenerates the aggregate CSVs, JSON and figure in paper. Detailed synthetic fold outputs stay in the ignored evaluation results folder. For verification and the short soak, run the following separately.

```powershell
python -m pytest tests/eval tests/service tests/triage -q
python -m eval.harness.soak --seconds 120 --interval 10 --output docs/phase4-soak.json
```

## Data access and threats to validity

The [CyberLab honeynet dataset](https://zenodo.org/records/3687527) by Sedlar, Kren, Štefanič Južnič and Volk (2020) is listed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Record attribution and transformations before reuse. The local machine could not resolve Zenodo. No public archive was imported. The [Salty Seagull record](https://zenodo.org/records/18088113) remains on hold pending licence verification. See [related work](RELATED_WORK.md).

For a separately approved, chronological Cowrie JSONL or gzipped JSONL export, the passive reader accepts a local file and reports aggregate counts only. It checks timestamps and rejects reversed order. It does not establish classification accuracy. Confirm schema and data rights before using an archive. The reader has only been verified on fixtures.

```powershell
python -m eval.harness.passive <local-file.jsonl.gz>
```

External accuracy, field recall and human-operation detection are **NOT YET MEASURED**. The generator links fresh family identifiers and behavior, potentially making separation artificially easy. Unreviewed labels, clock mismatch, recognizable honeypot behavior, a single vantage point, changing traffic, time of day and geography can all change the measured result. No deployment or release of source records occurred.
