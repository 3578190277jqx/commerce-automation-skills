"""Replay the six skills against the fictional store shown in the film."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

SKILLS = Path(__file__).resolve().parent / "skills"


def run(name: str, output: Path, *inputs: Path, config: Path | None = None):
    """Use only the standalone CLI contract. Do not import any business logic."""
    args = [sys.executable, "-X", "utf8", "-B", str(SKILLS / name / "scripts/run.py")]
    args += [str(path) for path in inputs] or ["--demo"]
    if config is not None:
        args += ["--config", str(config)]
    args += ["--out", str(output)]
    result = subprocess.run(args, capture_output=True, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"{name} 运行失败\n{result.stderr.strip()}")
    folder = Path(json.loads(result.stdout)["output"])
    return folder, json.loads((folder / "result.json").read_text(encoding="utf-8"))


def select(report: dict, **match) -> dict:
    rows = [r for r in report["records"] if all(r[k] == v for k, v in match.items())]
    if len(rows) != 1:
        raise ValueError(f"{report['skill']} 样例应有一条匹配记录，实际 {len(rows)} 条。匹配条件 {match}")
    return rows[0]


def replay(out: Path) -> dict:
    item = {"shop": "云间", "sku": "CUP-01"}
    order = {"shop": "云间", "order_id": "00081", "currency": "CNY"}
    _, listing = run("ecom-listing-check", out)
    _, prices = run("ecom-unit-profit", out)
    _, alternate = run("ecom-unit-profit", out, config=SKILLS / "ecom-unit-profit/assets/scenario.json")
    _, inventory = run("ecom-replenish", out)
    folder, clean = run("batch-table-clean", out)
    _, balance = run(
        "ecom-reconcile", out, folder / "results.csv", SKILLS / "ecom-reconcile/assets/ledger.csv"
    )
    _, tickets = run("ecom-after-sales", out)
    return {
        "simulated": True,
        "listing": select(listing, **item),
        "price": select(prices, **item),
        "scenario": select(alternate, **item),
        "stock": select(inventory, warehouse="华东", sku=item["sku"]),
        "clean": {
            "input": clean["input_rows"],
            "accepted": clean["output_rows"],
            "issues": dict(Counter(row["code"] for row in clean["issues"])),
        },
        "settlement": select(balance, **order),
        "ticket": select(tickets, shop=order["shop"], order_id=order["order_id"]),
    }


def describe(data: dict):
    product, price, alt = data["listing"], data["price"], data["scenario"]
    stock, clean, bill, ticket = data["stock"], data["clean"], data["settlement"], data["ticket"]
    print(
        f"模拟店铺 · {price['shop']}    商品 {price['sku']}    订单 {bill['order_id']} {bill['currency']}"
    )
    print(f"商品    待核实规格 {product['unverified_specs']}    标题草稿 {product['draft']}")
    print(f"定价    成交 {price['net_price']} 元    保本成交价 {price['break_even_net']} 元")
    print(
        f"试算    投放占比 {price['ad_pct']}% → {alt['ad_pct']}%    "
        f"单件贡献 {price['contribution']} → {alt['contribution']} 元"
    )
    print(
        f"库存    第 {stock['first_short_day']} 天缺 {stock['gap_after_order']} 件    "
        f"建议补 {stock['cartons']} 箱，共 {stock['suggested_units']} 件"
    )
    print(
        f"清洗    {clean['input']} 行 → {clean['accepted']} 行    隔离 {sum(clean['issues'].values())} 行"
    )
    print(
        f"对账    应结 {bill['expected']} 元    实结 {bill['settled']} 元    差额 {bill['difference']} 元"
    )
    for entry in bill["ledger_details"]:
        state = "计入" if entry["counted_in_settled"] else "排除"
        print(
            f"        ledger.csv 第 {entry['row']} 行    {entry['txn_id']}    {entry['amount']:>7}    {state}"
        )
    print(f"售后    {ticket['ticket_id']}    {ticket['priority']}    {ticket['next_check']}")
    print("草稿    " + ticket["draft"])


def main():
    parser = argparse.ArgumentParser(description="用自带模拟数据复现视频中的 6 个技能。")
    parser.add_argument("--out", type=Path, help="保留 7 次运行的完整报表，默认使用临时目录")
    parser.add_argument("--json", action="store_true", help="只打印所选案例的结构化结果")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="commerce-demo-") as temp:
        try:
            data = replay(args.out or Path(temp))
        except (ValueError, RuntimeError, OSError) as error:
            parser.exit(2, f"{error}\n")
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        describe(data)
        if args.out:
            print("报表目录    " + str(args.out.resolve()))


if __name__ == "__main__":
    main()
