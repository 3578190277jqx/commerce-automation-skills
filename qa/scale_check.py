"""Synthetic multi-store checks with controlled bad records. Does not access the network."""

import csv
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def execute(name, *args):
    before = time.perf_counter()
    cmd = [
        sys.executable,
        "-X",
        "utf8",
        "-B",
        str(ROOT / "skills" / name / "scripts" / "run.py"),
        *args,
        "--out",
        str(work / "out"),
    ]
    result = json.loads(subprocess.check_output(cmd, encoding="utf-8"))
    report = {
        "skill": name,
        "inputs": result["input_rows"],
        "output_rows": result["output_rows"],
        "isolated": result["issue_rows"],
        "mode": result["mode"],
        "seconds": round(time.perf_counter() - before, 3),
    }
    measurements.append(report)
    return result


with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    measurements = []
    origin = work / "input.csv"
    ledger = work / "ledger.csv"
    config = work / "rules.json"
    config.write_text(
        json.dumps({"options": {"keys": ["shop", "order_id", "currency"]}}), encoding="utf8"
    )
    with (
        origin.open("w", encoding="utf-8-sig", newline="") as a,
        ledger.open("w", encoding="utf-8-sig", newline="") as b,
    ):
        orders = csv.writer(a)
        txns = csv.writer(b)
        orders.writerow(["shop", "order_id", "currency", "expected"])
        txns.writerow(["shop", "order_id", "currency", "txn_id", "amount"])
        for shop, ccy in [("甲", "CNY"), ("乙", "USD")]:
            for i in range(5000):
                key = [shop, f"{i:06d}", ccy]
                orders.writerow([*key, "10.00"])
                if i % 100 == 0:
                    orders.writerow([*key, "10.00"])
                txns.writerow([*key, f"T{i}", "12.00"])
                txns.writerow([*key, f"F{i}", "-2.01" if i % 500 == 0 else "-2.00"])
                if i % 200 == 0:
                    txns.writerow([*key, f"T{i}", "12.00"])
    cleaned = execute("batch-table-clean", origin, "--config", config)
    assert cleaned["output_rows"] == 10000 and cleaned["issue_rows"] == 100
    orders_file = Path(cleaned["output"]) / "results.csv"
    receipts = execute("ecom-reconcile", orders_file, ledger)
    assert receipts["issue_rows"] == 50 and receipts["summary"]["duplicate_txns"] == 50
    assert receipts["summary"]["by_status"] == {"matched": 9980, "short": 20}
    for cur in ("CNY", "USD"):
        assert receipts["summary"]["paired_by_currency"][cur]["difference"] == "-0.10"
    repeated = execute("ecom-reconcile", orders_file, ledger)
    assert repeated["mode"] == "reused" and repeated["output"] == receipts["output"]
    report = json.dumps(
        {"simulated": True, "runs": measurements, "summary": receipts["summary"]},
        indent=2,
        ensure_ascii=False,
    )
    print(report)
