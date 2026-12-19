"""Offline synthetic evaluation only. No credentials or network access required."""
import argparse
from pathlib import Path

from .prequential import build_synthetic_sessions
from .runner import EvaluationRunner
from .reporting import export


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("eval/results-phase4"))
    parser.add_argument("--paper", type=Path, default=Path("research/baseline"))
    args = parser.parse_args()
    seed = 19026
    sessions = build_synthetic_sessions(960, seed)
    runner = EvaluationRunner(args.output, sessions, seed=seed, n_folds=5)
    results = runner.run_full_evaluation()
    report = export(results, sessions, args.output, args.paper)
    print("Synthetic summary", args.paper/"tables"/"phase4.json")
    print("Early admission share", report["admissions"]["full"]["early_share"])


if __name__ == "__main__":
    main()
