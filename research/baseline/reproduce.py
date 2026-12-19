"""Compare a clean synthetic replay with the paper without overwriting its evidence."""
import argparse
import importlib.metadata
import importlib.util
import json
import platform
import subprocess
import sys
from pathlib import Path

from results import ROOT, compare, read, check


def verify():
    expected=read()
    check(expected)
    differences=[]
    if platform.python_version()!=expected["environment"]["python"]:
        differences.append("Use Python "+expected["environment"]["python"])
    for line in (ROOT/"requirements.lock").read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        name,version=line.split("==")
        try:
            actual=importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            actual="missing"
        if actual!=version:
            differences.append(f"{name} expected {version}, found {actual}")
    if importlib.util.find_spec("django"):
        differences.append("Use an isolated environment without optional Django data")
    if differences:
        raise SystemExit("\n".join(differences))
    print("Archived environment versions match.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true")
    parser.add_argument("--compare",type=Path,help="Existing repeated run's paper directory")
    args=parser.parse_args()
    verify()
    if not args.check:
        output=ROOT.parents[1]/"eval"/"results-replication"
        output.mkdir(exist_ok=True,parents=True)
        replica=args.compare or output/"paper"
        if args.compare is None:
            subprocess.run([sys.executable,"-u","-m","eval.harness","--output",str(output/"run"),
                            "--paper",str(replica)],check=True,cwd=ROOT.parents[1])
        result=compare(replica)
        path=output/"verification.json"
        path.write_text(json.dumps(result,indent=2)+"\n")
        print("Statistical checks passed. Figure bytes match:", result["files"]["figures/triage.png"]["match"])
        print(path)
