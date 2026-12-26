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
    assert (rows[0]["first_short_day"], rows[0]["gap_before_delivery"]) == (5, 5)
    assert (rows[0]["suggested_units"], rows[0]["cartons"]) == (48, 4)
    assert rows[2]["suggested_units"] == 24 and rows[2]["inbound_excluded"] == 10
    assert rows[3]["status"] == "no_sales" and rows[4]["gap_after_order"] == 2
    print("ecom-replenish OK")
