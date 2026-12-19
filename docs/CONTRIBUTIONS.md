# Athena-Triage evidence review

Reviewed 19 December 2026. These four findings apply to the seeded, synthetic checks in [triage-checks.json](triage-checks.json). Each comparison uses a different test. None establishes performance on real people or internet traffic. The [implementation notes](TRIAGE.md) describe the models and how to reproduce the checks.

## 1. Early admission was common, and scores frequently moved

In 3,000 measured sessions, 599 were admitted across 30 simulated days with a ceiling of 20 per day. Of the 100 highest final priorities, 85 had been admitted with zero commands observed. The count includes sessions that never issued a command. It measures agreement with a later ranking produced by the same engine. It cannot establish precision or the fraction of actual threats caught early.

Among admitted sessions the median first flag occurred on event 1 at zero elapsed seconds. At least one priority change of 0.25 or more occurred in 1,481 sessions. Reweighting anomaly and campaign novelty produced 99% and 100% top-100 overlap on these fixtures. The [pilot](triage-pilot.json) exhausted the budget during warm-up. The reported rerun separates warm-up and advances the simulated day every 100 sessions.

TEASER [M] studies when to classify partial time series. This experiment measures admission under competition for daily queue slots and changes in prefix rank scores. It does not compare classifier accuracy with TEASER.

## 2. The campaign sketch reproduced one exact reference partition

Across 180 synthetic sessions, both banded MinHash and average-linkage clustering of all pairwise Jaccard distances on the same tokens returned 12 groups. Adjusted Rand index and normalized mutual information were both 1.0. A username-only comparison returned three groups, scoring 0.294 and 0.613 against that reference. Peak Python allocations were 130,394 bytes for the sketch and 1,339,232 for the exact method. These figures exclude much native memory.

NOD [B] examines username overlap. Here the fixture intentionally shares usernames between families. Richer tokens also include client information, ordered pairs, commands and timing. This comparison neither reproduces NOD in full nor isolates the value of ordering. Agreement with a reference using the same inputs does not identify real operators.

## 3. Feedback plus a hard cap tracked the target on one simulated shift

For eight days with 200 generated scores per day, the target was 10 admissions per day. The distribution changed halfway through. The adaptive policy admitted 10 on seven days and 8 on one. Compare mean absolute daily deviations under the same ceiling.

| Method | Mean absolute deviation in alerts |
| --- | ---: |
| Adaptive feedback | 0.250 |
| Fixed 0.50 | 3.125 |
| Historical percentile | 2.000 |
| Exponential excess approximation | 1.500 |

Without the cap the adaptive candidate count deviated by 1.125 on average. This is a count experiment. It says nothing about which alerts deserved attention. Adaptive conformal inference [J] addresses coverage. Athena instead adjusts a tail cutoff with admission feedback and imposes a separate daily limit. There is no coverage guarantee.

## 4. The D1 path heuristic beat a random replacement on average

On 300 sampled final feature vectors the mean absolute D1 score change after median replacement was 0.01101 for the highest-ranked feature and 0.00673 for a random eligible feature. The top replacement moved the score more in 63% of comparisons. The remaining cases limit the strength of individual explanations.

DIFFI [S] studies depth-based importance. Athena weights the loss of node mass along a path by depth. The test covers this heuristic on D1 only. It does not validate all detectors, prove causality or explain the entire priority function.

## Phase 4 follow-up

The [five-day replay](PHASE4.md) tested a stricter early-admission question. Only 16 of the 100 daily top-ranked sessions entered before event four. The 85 in the earlier check counted admissions with zero commands observed across a different population. Do not pool the results. The new experiment also found that removing timing improved D1 average precision on the generated sessions.

## Evidence still needed

The [standalone soak](triage-soak.json) verifies configured retention limits over a short run. The separate two-hour checkpoint was incomplete at review. A longer uninterrupted run, independent labels, chronological external validation, independent replication of the feature ablations and a review of data handling are still needed. Report generator-only results separately. Do not infer human-operation accuracy, field effectiveness, algorithmic novelty or permanent memory stability from these fixtures.

See [related work](RELATED_WORK.md) for the cited sources and [the test implementation](../ml/triage/checks.py) for the comparisons.
