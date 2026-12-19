# Athena synthetic replay datasheet

## Purpose and unit of analysis

The bundled evaluator measures ranking and admission for generated Cowrie-shaped session records. Its unit is one session. It is suitable for offline engineering comparisons and instruction. Do not use these data to identify people, attribute intent, estimate human prevalence or claim operational detection accuracy.

## Origin, composition and labels

The generator in [prequential.py](../../eval/harness/prequential.py) calls the inert record series in [checks.py](../../ml/triage/checks.py). No live requests, human subjects, private captures or public archives enter this dataset. The committed [snapshot](tables/phase4.json) records 960 sessions, 99 generated positives and 480 held-out sessions with 52 positives. Each of the five held-out days contains 96 sessions. Earlier days become training history in later folds.

A seeded draw assigns a unique family or chooses a recurring family. The separate family and label fields never enter the feature dictionary directly. The generated observable values still encode family membership. Some evidence channels, including detailed typing, are absent from this main workload. The five extra event-shape checks have their own labels, do not enter the main ranking comparison and are not evidence about real operators.

## Processing and limitations

Training uses prefix features at selected event counts or closure. Test model parameters and detector rank references stay fixed. Session features use chronological context. A new admission policy begins each held-out day. The last hour of training and the gap before testing are excluded from the selected model windows by a chronological embargo. No tuning occurs on the reserved validation portion.

Intervals resample whole simulated days with replacement. Shared training history, regular event timing, few days, label construction and missing concurrent sessions limit generalization. The drift and clustering checks reuse small engineering fixtures. The performance run measures the Python process on one host. A five-day bootstrap interval is descriptive.

## Storage and access

Generate the sessions from the included code. No raw event file is required. The shared tables are aggregates, while the detailed run directory is local and ignored. Keep operational archives, candidates, keys, credentials, raw service logs and per-session exports outside the package. See [the release plan](DATA_RELEASE.md) for the separate policy governing any future collection.
