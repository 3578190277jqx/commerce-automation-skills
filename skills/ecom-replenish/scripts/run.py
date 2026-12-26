"""Warehouse-aware stock cover using exact fractions, a single dated arrival and pack rounding."""

from fractions import Fraction
from math import ceil, floor

from table_io import D, Report, allowed, check, integer, money, number, run, text

FIELDS = {
    "warehouse": ["仓库", "仓库编码"],
    "sku": ["货号", "商品编码"],
    "on_hand": ["在库量", "在库库存"],
    "reserved": ["已占用", "锁定量"],
    "sold": ["销量", "售出件数"],
    "selling_days": ["有货天数", "有效销售天数"],
    "lead_days": ["交期天数", "采购周期"],
    "review_days": ["复盘间隔天数", "补货间隔天数"],
    "safety_days": ["安全天数"],
    "inbound": ["确认在途", "在途量"],
    "eta_day": ["在途到货日序"],
    "pack": ["箱规", "每箱件数"],
    "moq": ["起订量"],
}
OUTPUT = [
    "warehouse",
    "sku",
    "status",
    "available",
    "daily_demand",
    "cover_days",
    "lead_days",
    "first_short_day",
    "gap_before_delivery",
    "eta_day",
    "gap_before_inbound",
    "peak_shortage",
    "gap_after_order",
    "inbound_counted",
    "inbound_excluded",
    "target_stock",
    "gap",
    "suggested_units",
    "cartons",
    "pack",
    "moq",
    "_source",
    "_row",
]


def plan(row, multiplier):
    current = integer(text(row, "on_hand"), "on_hand") - integer(text(row, "reserved"), "reserved")
    check(current >= 0, "占用超过在库，先核对欠单和库存口径")
    sold = integer(text(row, "sold"), "sold")
    days = integer(text(row, "selling_days"), "selling_days", low=1, high=3650)
    lead = integer(text(row, "lead_days"), "lead_days", high=3650)
    review = integer(text(row, "review_days"), "review_days", low=1, high=3650)
    safety = integer(text(row, "safety_days"), "safety_days", high=3650)
    inbound = integer(text(row, "inbound"), "inbound")
    eta = integer(text(row, "eta_day"), "eta_day", low=1, high=36500) if inbound else None
    pack = integer(text(row, "pack"), "pack", low=1)
    moq = integer(text(row, "moq"), "moq")
    demand = Fraction(sold, days) * Fraction(multiplier)
    horizon = lead + review
    counted = inbound if eta and eta <= horizon else 0

    # Day 1 is tomorrow. Existing inbound arrives at the start of its ETA day.
    def max_deficit(end):
        before = min(end, eta - 1) if eta else end
        received = inbound if eta and eta <= end else 0
        return max(0, ceil(before * demand) - current, ceil(end * demand) - current - received)

    first = None
    if demand:
        first = floor(current / demand) + 1
        if eta and eta <= first:
            first = floor((current + inbound) / demand) + 1
        if first > horizon:
            first = None
    urgent = max_deficit(lead)
    target = ceil(demand * (horizon + safety))
    gap = max(target - current - counted, 0)
    units = ((max(moq, gap) + pack - 1) // pack) * pack if gap else 0
    before_inbound = max_deficit(min(eta - 1, horizon)) if eta else None
    peak = max_deficit(horizon)
    uncovered = max(urgent, peak - units)
    if not demand:
        status = "no_sales"
    elif urgent:
        status = "expedite"
    elif uncovered:
        status = "timing_risk"
    else:
        status = "reorder" if units else "covered"
    return dict(
        warehouse=row["warehouse"],
        sku=row["sku"],
        status=status,
        available=current,
        daily_demand=money(D(demand.numerator) / demand.denominator, digits=4),
        cover_days=floor(current / demand) if demand else None,
        lead_days=lead,
        first_short_day=first,
        gap_before_delivery=urgent,
        eta_day=eta,
        gap_before_inbound=before_inbound,
        peak_shortage=peak,
        gap_after_order=uncovered,
        inbound_counted=counted,
        inbound_excluded=inbound - counted,
        target_stock=target,
        gap=gap,
        suggested_units=units,
        cartons=units // pack,
        pack=pack,
        moq=moq,
        _source=row["_source"],
        _row=row["_row"],
    )


def process(tables, options):
    allowed(options, {"demand_multiplier"}, "options")
    multiplier = number(
        options.get("demand_multiplier", 1), "demand_multiplier", low=D("0.0001"), high=100
    )
    report = Report(OUTPUT)
    for row in report.unique(tables[0].rows, "warehouse", "sku"):
        try:
            report.records.append(plan(row, multiplier))
        except ValueError as exc:
            report.issue(row, "invalid", exc)
    report.summary = {
        "by_status": report.counts(),
        "demand_multiplier": multiplier,
        "suggested_units": sum(r["suggested_units"] for r in report.records),
    }
    return report


if __name__ == "__main__":
    raise SystemExit(
        run("ecom-replenish", {"data": (FIELDS, set(FIELDS) - {"eta_day"})}, ["inventory.csv"], process)
    )
