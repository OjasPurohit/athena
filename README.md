# Athena

Athena is a self-hosted honeypot investigation platform. A Python engine scores sessions as events arrive. FastAPI serves a local monitor and a Flutter analyst console. The default demo uses synthetic records and listens on loopback.

## Run locally

On Windows, double-click START_ATHENA.bat. The first run may download Python dependencies. Open http://127.0.0.1:8001/ after startup. Stop with Ctrl+C. The demo needs no Docker account, cloud host or external sensor.

For a manual run, activate a Python 3.11 virtual environment in this repository and run

~~~sh
python -m pip install -r requirements.txt
python -m deploy demo
~~~

For a self-contained demonstration, run `python -m deploy preview` and open dist/Athena-Local-Demo.html. For private replay, credentials and the optional isolated sensor see [local operations](docs/LOCAL_OPERATIONS.md).

## Machine learning and research

The session engine combines anomaly detectors and campaign evidence. The first-login study adds an adaptive predictor and a portable classifier trained on 200,000 simulated sessions. Both run alongside the live queue. See **First-login predictions** in the demo or **Detector comparison** in the Flutter console. A score predicts follow-up activity in the next minute. It does not establish malicious intent.

Read the [real-data comparison](research/field/README.md) for three public honeypot datasets, the [training record](research/field/training.json) and [reproduction commands](research/field/README.md#reproduction). The adaptive rule improved on taking the first arrivals in each dataset. Other baselines won some comparisons. The original [research paper](research/Athena.pdf) covers the earlier synthetic study separately.

~~~sh
python -m eval.train --count 200000 --holdout 25000
~~~

Training runs locally and writes to scratch/training. The checked-in JSON model stays unchanged until deliberately replaced. No paid service is required.

## Directory guide

| Directory | Purpose |
| --- | --- |
| [app](app/README.md) | Flutter console for desktop, web and Android |
| [api](docs/API.md) and [contracts](contracts) | FastAPI routes, WebSocket messages and schemas |
| [ml/triage](docs/TRIAGE.md) | Prefix features, detectors, campaigns and admission logic |
| [deploy](deploy) | Loopback monitor, replay and optional isolated Compose profile |
| [eval](eval) | Offline experiments |
| [research](research/README.md) | Manuscript, archived synthetic baseline and follow-up studies |
| [tests](tests) | Python regression tests. Flutter tests live under app/test |

Athena has one application stack. The /v2 API path and ATHENA_V2 environment keys remain compatible with existing clients. Earlier phase reports describe historical experiments, not separate installations.

## Verification

~~~sh
python -m pip install -r requirements-test.txt
python -m api.export --check
python app/tool/generate.py --check
python -m pytest tests -q
python research/check_results.py
python -m eval.field.verify
~~~

See [the console guide](app/README.md) for Flutter checks. Hosted CI is manual to keep the local workflow free of automatic build charges. Keep tokens, raw recordings, private state and downloaded datasets out of version control.
