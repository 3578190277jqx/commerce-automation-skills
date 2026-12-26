"""Compare expected net amounts with signed ledger entries, never crossing shops or currencies."""

from collections import defaultdict

from table_io import D, Report, allowed, currency, integer, money, number, run, text

BASE = {"shop": ["店铺", "店铺名"], "order_id": ["订单号", "订单编号"], "currency": ["币种"]}
ORDERS = {**BASE, "expected": ["预计净回款", "应结净额"]}
LEDGER = {**BASE, "txn_id": ["流水号", "交易流水号"], "amount": ["流水净额", "带符号金额"]}
OUTPUT = [
    "shop",
    "order_id",
    "currency",
    "status",
    "expected",
    "settled",
    "difference",
    "order_rows",
    "ledger_rows",
    "accepted_txns",
    "note",
]


def key(row):
    return text(row, "shop"), text(row, "order_id"), currency(row)


def references(rows):
    return " | ".join(f"{r['_source']}#{r['_row']}" for r in rows)


def reconcile(tables, options):
    allowed(options, {"digits", "tolerance"}, "options")
    digits = integer(options.get("digits", 2), "digits", high=4)
    tolerance = number(options.get("tolerance", "0"), "tolerance", places=digits)
    report = Report(OUTPUT)
    expected_rows, ledger_rows = defaultdict(list), defaultdict(list)
    orders, payments = {}, defaultdict(list)
    transactions = defaultdict(list)
    blocked = set()
    unassigned = 0
    duplicates = 0
    counted_rows = set()

    for row in tables[0].rows:
        try:
            expected_rows[key(row)].append(row)
        except ValueError as exc:
            unassigned += 1
            report.issue(row, "unassigned_order", exc)
    for group, rows in expected_rows.items():
        if len(rows) != 1:
            blocked.add(group)
            for row in rows:
                report.issue(row, "duplicate_order", "同一订单有多行，请先按净回款口径汇总")
            continue
        try:
            orders[group] = number(text(rows[0], "expected"), "expected", low=None, places=digits)
        except ValueError as exc:
            blocked.add(group)
            report.issue(rows[0], "invalid_expected", exc)

    # Group the raw ledger before parsing any amount. An invalid replay cannot validate another row.
    for row in tables[1].rows:
        group = None
        try:
            group = key(row)
            ledger_rows[group].append(row)
        except ValueError as exc:
            unassigned += 1
            report.issue(row, "unassigned_txn", exc)
        if row["shop"] and row["txn_id"]:
            transactions[(row["shop"], row["txn_id"])].append((group, row))
        elif group is not None:
            blocked.add(group)
            report.issue(row, "missing_txn", "流水号缺失，不能可靠去重")

    for lines in transactions.values():
        values = set()
        malformed = False
        for group, row in lines:
            if group is None:
                malformed = True
                continue
            try:
                value = number(text(row, "amount"), "amount", low=None, places=digits)
                values.add((group, value))
            except ValueError:
                malformed = True
        if malformed or len(values) != 1:
            for group, row in lines:
                if group is not None:
                    blocked.add(group)
                    report.issue(
                        row,
                        "invalid_txn" if malformed else "conflicting_txn",
                        "同一流水含无效行" if malformed else "同一流水指向不同订单、币种或金额",
                    )
            continue
        ((group, value),) = values
        payments[group].append(value)
        counted_rows.add(lines[0][1]["_row"])
        for _, duplicate in lines[1:]:
            duplicates += 1
            report.issue(duplicate, "duplicate_txn", f"已计入 {references([lines[0][1]])}，重复项不计")

    order_ids = {k[:2] for k in expected_rows}
    ledger_ids = {k[:2] for k in ledger_rows}
    shared_ids = order_ids & ledger_ids
    currency_review = set()
    paired = defaultdict(lambda: {"expected": D(0), "settled": D(0), "difference": D(0), "orders": 0})
    for group in sorted(expected_rows.keys() | ledger_rows.keys()):
        shop, order_id, curr = group
        due = orders.get(group)
        paid = sum(payments[group], D(0)) if group in payments else None
        delta = None
        note = ""
        if group in blocked:
            status = "review"
            note = "关联行有冲突或错误，暂停核算，见 issues.csv"
            paid = None
        elif due is None or paid is None:
            if group[:2] in shared_ids:
                status = "currency_review"
                currency_review.add(group[:2])
                note = "同店订单两侧币种不一致，先核实结算口径"
            else:
                status = "missing_ledger" if paid is None else "missing_order"
                note = "先核对账期及导出范围，缺失侧不按零处理"
        else:
            delta = paid - due
            status = "matched" if abs(delta) <= tolerance else ("short" if delta < 0 else "over")
            bucket = paired[curr]
            for name, value in [("expected", due), ("settled", paid), ("difference", delta)]:
                bucket[name] += value
            bucket["orders"] += 1
        entries = [
            {
                "row": r["_row"],
                "txn_id": r["txn_id"],
                "amount": r["amount"],
                "counted_in_settled": group not in blocked and r["_row"] in counted_rows,
            }
            for r in ledger_rows[group]
        ]
        report.records.append(
            dict(
                shop=shop,
                order_id=order_id,
                currency=curr,
                status=status,
                expected=due,
                settled=paid,
                difference=delta,
                note=note,
                ledger_details=entries,
                order_rows=references(expected_rows[group]),
                ledger_rows=references(ledger_rows[group]),
                accepted_txns=len(payments.get(group, [])) if group not in blocked else 0,
            )
        )
    for bucket in paired.values():
        for k in ("expected", "settled", "difference"):
            bucket[k] = money(bucket[k], digits=digits)
    report.summary = {
        "by_status": report.counts(),
        "paired_by_currency": dict(paired),
        "unique_shop_orders": len(order_ids | ledger_ids),
        "currency_review_orders": len(currency_review),
        "duplicate_txns": duplicates,
        "unassigned_rows": unassigned,
        "tolerance": tolerance,
        "incomplete": bool(
            blocked
            or unassigned
            or any(r["status"] not in ("matched", "short", "over") for r in report.records)
        ),
    }
    return report


if __name__ == "__main__":
    raise SystemExit(
        run(
            "ecom-reconcile",
            {"orders": (ORDERS, ORDERS), "ledger": (LEDGER, LEDGER)},
            ["orders.csv", "ledger.csv"],
            reconcile,
        )
    )
