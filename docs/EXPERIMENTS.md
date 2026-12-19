# Athena-Triage preregistration • 18 December 2026

Recorded before baseline execution or model experiments. All outcomes are **NOT YET MEASURED**. The following hypotheses are copied from the master brief.

- **H1.** Timing and credential-list features improve separation of human-operated and novel sessions over the 4-feature baseline (PR-AUC, precision@k).
- **H2.** Prefix scoring flags a substantial share of eventual top-priority sessions before the k-th event with a bounded false-alert rate. (Choose the share and k **after** seeing baseline numbers; record the choice and when it was made.)
- **H3.** The sketch-based campaign index approaches exact clustering (ARI/NMI) within a stated memory budget.
- **H4.** Budget-controlled thresholds keep realized alerts/day within a stated tolerance of the target under drift, better than a fixed threshold.

## Lock before testing

Use chronological train, then validation, then untouched test windows. Keep whole sessions within windows, discard boundary overlaps and report recurring campaigns separately. Use at least five rolling folds, fixed seeds recorded before fitting, and report per-fold results, means and 95% day-block bootstrap intervals for paired differences. Freeze data hashes, clock policy, hardware, versions, seeds, and detector parameters with each run. If days are too sparse, report descriptive results only.

Use independently labelled, consented human sessions and deliberately held-out novel patterns as separate targets. Keep labels outside features and join after inference by unique source tuple and time. Exclude and count ambiguous joins. Unreviewed background remains unknown. Evaluate precision on adjudicated examples with coverage reported. Keep public data for external checks, separate from local and synthetic results.

| Test | Primary comparison and failure criterion |
|---|---|
| H1 | Compare expanded Isolation Forest with B1 on matched sessions. Remove timing and credential families individually and jointly. Report B0 separately. No improvement claim if either paired metric fails to improve for the claimed target. |
| H2 | Freeze final-session ranking independently of prefix scores. Count first queue entry in events and seconds, retaining misses as censored. Report early share, false alerts per reviewed negative and priority reversals, with and without prefix training. |
| H3 | Compare online assignments against exact all-pairs agglomeration on identical normalized inputs. Report ARI, NMI, time, evictions, peak and steady memory. Agreement measures approximation, not attacker identity. |
| H4 | Compare paired daily absolute deviations under fixed, percentile, EVT and adaptive policies before and after a predefined traffic-mix shift. Count unique first admissions per UTC day. Report uncapped demand, cap violations, unused slots and recall at budget separately. |

Before opening test data, append a dated validation-only decision for k, early share and false-alert ceiling, cluster agreement floors and memory limit, budget and tolerance, drift boundary, and sample sufficiency. No retrospective changes without marking analysis exploratory. Remove campaign novelty and budget control separately. Report throughput and median and p95 event cost. Planned reproduction via `make eval` in Phase 4. Risks include noisy labels, source leakage, recognizable deception, one vantage point, drift, geography and time of day.

## Phase 4 synthetic protocol lock, 19 December 2026

This amendment follows the Phase 3 pilot and the earlier 500-session calibration check. The following thresholds are exploratory engineering targets chosen before the new replay. They cannot confirm the human-operation hypothesis.

- Seed 19026. Generate 960 seven-event sessions spaced 15 minutes apart over ten UTC days. A 10% random draw selects unique families outside the recurring family range. No human labels. Use five expanding folds, one full test day per fold, 5% reserved validation sessions and a one-hour embargo on both sides of validation. No tuning on validation or test. Minimum 160 training sessions for the final-only model, at least five complete test days with both classes for paired summaries. Otherwise report descriptive results only.
- H1 uses non-interpolated average precision (AP) and precision at 20 for D1 versus B1. Compare the same test days with timing and credentials removed separately and jointly. Bootstrap matched whole test days 1,000 times with seed 42. Five days support exploratory intervals only.
- H2 uses the independently computed final full-priority top 20 each day. Require at least half to enter before event 4 with at most 10% of generated negatives admitted. Count misses in the denominator. Report sessions with score changes of at least 0.25. Compare prefix versus final-only training. Use a daily cap of 20 and measure removal of the cap on the identical score stream.
- H3 uses the existing 180-session agreement fixture. Target ARI and NMI of at least 0.90 with peak traced index allocations under 2 MiB. Measure RSS separately. H4 uses the existing eight-day synthetic shift after day four, with 200 observations per day and a target of 10. Require at least seven days within two slots, no ceiling violations and lower mean absolute error than the capped fixed threshold.
- The separate offline scenario fixtures test correlation and timing. They do not supply independent field labels. No results from these fixtures enter the five-fold ranking analysis.
