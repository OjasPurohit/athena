# Project Athena research paper

The [first-login study](field/README.md) extends this work with public honeypot traces. The paper below covers only the original synthetic experiment.

The direct LaTeX source is Athena.tex. It is in the research directory. The compiled reading copy is Athena.pdf.

## Typesetting

Use Athena.tex as the main file. It contains its own references, tables and figure. In a blank project the source uses a portable two-column 9 pt layout. Tectonic was used to compile that layout. For the exact class, put Athena.tex beside the original ieeeconf.cls v1.1 in the [IEEE SPS template](https://www.overleaf.com/latex/templates/ieee-signal-processing-society-conference-and-workshop-template/xdqvgfmfghwj). The source detects the local class. That class is not redistributed and its output has not been tested here. Confirm the final byline, author order, affiliation and venue rules before submission.

## Evidence and replication

All measurements are synthetic. The code runs offline after installing dependencies. Run commands from the repository root. Use a disposable copy when rerunning the experiments.

- Run `python research/check_results.py` for a standard-library audit of the included tables and paired uncertainty calculation.
- To regenerate the six runs, create a clean Python 3.11.9 environment and install the pinned dependencies with `python -m pip install -r research/baseline/requirements.lock`. Run `python research/pacing.py` followed by `python research/check_results.py`. The first command replaces research/pacing.csv and research/pacing.json. Each run reuses the same simulated calendar. Identify days by both seed and day.
- The original single-seed ranking, ablation and performance evidence is in research/baseline/tables/phase4.json. Recreate the complete original benchmark separately with `python -m eval.harness --output scratch/run --paper scratch/paper`. Timing and memory depend on the computer.
- The paper uses a fixed queue size of 20. The follow-up schedule allows five more places every six hours. No result here establishes effectiveness on production traffic.

## Table and figure provenance

Table 1 describes the code in ml/triage and eval/harness. Table 2 uses research/baseline/tables/cross_validation.csv and the precision fields in phase4.json. Tables 3 and 4 and Figure 1 use research/pacing.csv and the follow_up block in research/pacing.json. The original and follow-up runs are kept separate. The paired calculation uses all ordered resamples of five seed-level differences with replacement. It reports the nearest-rank 2.5th and 97.5th percentiles.
