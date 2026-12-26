"""Exercise this copy of the skill in a disposable directory. No accounts or network."""

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if not __debug__:
    raise SystemExit("Run without -O so checks remain active")


def execute(*extra):
    call = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            "-B",
            str(ROOT / "scripts/run.py"),
            "--demo",
            "--out",
            workspace,
            *extra,
        ],
        check=True,
        capture_output=True,
        encoding="utf8",
    )
    return json.loads(call.stdout)


with tempfile.TemporaryDirectory() as workspace:
    info = execute()
    out = Path(info["output"])
    assert info["mode"] == "written" and execute()["mode"] == "reused"
    files = json.loads((out / "manifest.json").read_text(encoding="utf8"))["outputs"]
    for name, expected in files.items():
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == expected
    result = json.loads((out / "result.json").read_text(encoding="utf8"))
    rows = result["records"]
    summary = result["summary"]
    assert rows[0]["unverified_specs"] == "750ml"
    assert "全网第一" not in rows[0]["draft"] and "500mL" in rows[0]["draft"]
    assert rows[-1]["status"] == "clear" and rows[2]["status"] == "review"
    print("ecom-listing-check OK")
