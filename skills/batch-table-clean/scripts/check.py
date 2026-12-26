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
    assert (result["input_rows"], len(rows), result["issue_rows"]) == (11, 7, 4)
    assert summary["conflict_groups"] == 1 and summary["duplicate_rows"] == 1
    assert sum(r["order_id"] == "00081" for r in rows) == 2
    assert not any(r["order_id"] == "00085" for r in rows)
    print("batch-table-clean OK")
