# Athena first-login study

The question is whether Athena can spend a daily review allowance on sessions that will show more activity within the next minute. No dataset supplies an analyst's judgement of investigation value. We use subsequent events as a proxy. A repeat login alone can be routine automation. No metric below measures compromise, confirmed attacks, human attribution or analyst time saved.

## Findings

The adaptive score captured more sessions with follow-up activity than first-come-first-served on all three corpora. It did not beat every comparator. In particular, logistic regression found 23 more on Salty Seagull while consuming 63 more reviews. On CyberLab, a simpler source-based score found two more with the same budget. The model trained solely on simulated records transferred poorly to CyberLab. It remains a research comparison.

Each cell below is the number of selected sessions with later activity divided by reviews consumed. All online policies may spend at most 20 places per active day. Unused places expire.

| Online selection | Boiko–Niiakyi SSH | Salty Seagull Telnet | CyberLab SSH |
| --- | ---: | ---: | ---: |
| First arrivals | 5 / 111 | 261 / 2,432 | 10 / 80 |
| Isolation Forest | 6 / 72 | 538 / 2,025 | 66 / 80 |
| Logistic regression | 7 / 72 | 878 / 1,887 | 73 / 80 |
| Random forest | 7 / 71 | 824 / 1,957 | 69 / 80 |
| Smoothed source rate | 8 / 73 | 839 / 1,821 | 80 / 80 |
| Synthetic ML | 8 / 98 | 564 / 2,080 | 7 / 80 |
| **Adaptive** | **8 / 74** | **855 / 1,824** | **78 / 80** |

The adaptive queue saw 86, 4,173 and 46,609 eligible positives, respectively. High precision at a tight budget can coexist with extremely low recall. Against first arrivals, daily wins, ties and losses were 2/5/0, 106/9/8 and 4/0/0. Effects vary by day and source. We did not pool the datasets or assume independent sessions.

A separate ranking check selects the top 20 after seeing each day's first-login scores. This needs hindsight. With equal review counts, adaptive selection captured 6, 985 and 80 positives. Logistic regression captured 7, 976 and 74. The difference between this comparison and the online table illustrates why the decision time matters.

## Protocol

- We examined 938,497 grouped sessions, including 718,236 eligible first logins. The first event must be a connection. We score the first authentication observation only if it occurs by raw event four and no recorded command, forwarding request or file transfer precedes it. Sorting uses event time. A missing source gets a session-specific code.
- Primary engagement means a later login, command, forwarding request, upload or download strictly after the decision and within 60 seconds. A separate downstream endpoint excludes repeat logins. It had only six positives on the Boiko test partition. Salty Seagull had no recorded downstream positives, so we omit that comparison. The downstream adaptive queue found 5/6 on Boiko and 74/39,208 on CyberLab while spending 62 and 80 places. Synthetic ML was trained for primary engagement only.
- The first 30% of active dates rounded up, with a minimum of two days, supply initial model fitting. We exclude training decisions whose outcome window touches the first test day. The initial and test days are 4/7, 54/123 and 3/4. This gives 481,436 held-out first-login decisions across the primary tasks. Naive timestamps are treated as UTC. Each corpus and outcome starts with fresh state.
- First-login features include elapsed time, event position, explicit Cowrie success and time of day. We never use names, credential text, command content or raw source IDs as numeric model inputs. A temporary source code links history. Follow-up is available to the learner only after the entire 60-second window, including for unselected sessions. This assumes complete passive observation. Missing events and end-of-record censoring can produce apparent negatives.
- The adaptive rule combines decayed prior, context, source and source-with-context rates. Each rate borrows evidence from its parent when observations are sparse. Recent source history gets more weight when supported by many observations and when it disagrees with longer history. The implementation gives exact half-lives, shrinkage and capacity in [adaptive.py](../../ml/triage/adaptive.py). This is a project-specific design. No claim of literature priority has been established.
- Supervised comparison models and Isolation Forest see the same first-login and delayed history features. They fit once on the early dates. The source-rate comparison removes joint context and short-term weighting, retaining the contextual prior. The synthetic classifier uses only the five immediate features. Score-based methods share a gate using the last five observed days' score distribution, a running arrival-rate estimate and the remaining allowance. Training-period scores can be in-sample during initial gate calibration. Fixed-seed random tie breaks are shared. FIFO takes the first 20 eligible sessions. Random ordering is a retrospective reference only.
- Daily AP is averaged over days containing a positive, with coverage recorded. Daily results are descriptive. The two SSH sensors differ in event semantics and Seagull supplies a separate Telnet setting. Sources may recur across dates. These are exploratory replays with observed outcomes, without independent analyst labels or a prospective deployment.

## Trained model and deployment

The [portable classifier](../../ml/triage/first_login.json) is a logistic model fitted with streaming stochastic gradient descent on 200,000 synthetic sessions. It uses a second pass over the same seed for fitting after scaling. Its intercept is calibrated on 10,000 additional generated records, followed by 25,000 held-out records with a separate seed and fresh history. Earlier development runs exposed poor calibration and sensitivity to source history. We removed history inputs from the portable model and calibrated the intercept before the final synthetic evaluation. See [training.json](training.json). Synthetic holdout AP was 0.230 at 0.139 prevalence. The Brier score was 0.1165 versus 0.1199 for the holdout prevalence reference.

The local monitor and the Flutter detector comparison show both scores for qualifying connections. The demo supplies simulated connection delays for its three login scenarios. Its historical detector replay remains unchanged. Predictions run alongside the existing queue with no effect on admission or blocking. The live adapter skips late events in the shadow scorer, limits retained history, and can lose records during bursts. Treat both scores as experimental.

## Reproduction

Use Python 3.11 and [the pinned environment](../baseline/requirements.lock) in a virtual environment from the repository root.

~~~sh
python -m eval.train --count 200000 --holdout 25000 --out scratch/training
python -m eval.field --download --out scratch/field-results
python -m pytest tests/triage/test_adaptive.py -q
~~~

Training writes JSON coefficients and a holdout record. Compare the output with the committed model before replacing it. The field run uses the committed classifier. The download option fetches the exact files in [sources.json](../../eval/field/sources.json) and verifies published byte counts and checksums. Cached files remain in the ignored scratch/field folder. Omit the option for offline reruns. These are untrusted logs. The parser reads records as data and never extracts or executes captured commands. Keep raw records private. [daily.csv](daily.csv) and [results.json](results.json) contain aggregate metrics only.

## Attribution

The three published datasets use [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Transformations include filtering event categories, ordering and grouping records, deriving first-login features and computing aggregate outcomes. The source authors have not endorsed Athena.

- Viktor Boiko and Oleksandr Niiakyi, [A 6-Month Dataset of SSH Botnet Interactions and Command Payloads](https://doi.org/10.5281/zenodo.19731615). We read the CSV archive only.
- Georgios Michail Makrakis, [Salty Seagull Dataset](https://doi.org/10.5281/zenodo.18088113). We used the anonymised Cowrie tar archive for May through December 2025.
- Urban Sedlar, Matej Kren, Leon Štefanič Južnič and Mojca Volk, [CyberLab honeynet dataset](https://doi.org/10.5281/zenodo.3687527). We used the seven daily files for 1–7 September 2019 and retained SSH sessions.
