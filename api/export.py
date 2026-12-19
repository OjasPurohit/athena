"""Generate standalone client contracts or check committed bytes."""
import argparse
import json
from pathlib import Path

from .main import app
from .models import protocol

ROOT = Path(__file__).resolve().parents[1] / "contracts"


def export(check):
    ROOT.mkdir(exist_ok=True)
    ws = protocol.json_schema()
    ws["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    for name, model in (("openapi.json", app.openapi()), ("ws_messages.schema.json", ws)):
        path = ROOT / name
        content = json.dumps(model, indent=2, sort_keys=True) + "\n"
        if check:
            if not path.exists() or path.read_text(encoding="utf8") != content:
                raise SystemExit(f"Contract drift in {name}. Run python -m api.export")
        else:
            path.write_text(content, encoding="utf8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    export(parser.parse_args().check)
