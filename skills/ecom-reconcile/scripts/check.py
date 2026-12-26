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
    assert summary["paired_by_currency"]["CNY"]["difference"] == "8.00"
    assert summary["paired_by_currency"]["USD"]["difference"] == "0.00"
    assert summary["duplicate_txns"] == 1 and summary["incomplete"]
    item = next(r for r in rows if r["order_id"] == "00081" and r["currency"] == "CNY")
    assert item["difference"] == "-2.00" and item["accepted_txns"] == 3
    assert [r["counted_in_settled"] for r in item["ledger_details"]] == [True, True, False, True]
    assert next(r for r in rows if r["order_id"] == "00086")["settled"] is None
    print("ecom-reconcile OK")
