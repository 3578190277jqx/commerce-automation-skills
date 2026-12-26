"""Per-unit contribution and price floors. Monetary arithmetic stays decimal."""

from table_io import D, Report, allowed, check, currency, integer, money, number, run, text

FIELDS = {
    "shop": ["店铺", "店铺名"],
    "sku": ["商品编码", "货号"],
    "currency": ["币种"],
    "price": ["标价", "原价"],
    "discount": ["单件优惠", "优惠额"],
    "purchase": ["采购成本", "单件采购成本"],
    "shipping": ["履约成本", "物流成本"],
    "other": ["其他成本"],
    "return_loss": ["预期退货损失", "退货损失摊销"],
    "fee_pct": ["平台费率%", "佣金率%"],
    "ad_pct": ["投放费率%", "广告占比%"],
    "target_pct": ["目标贡献率%"],
}
REQUIRED = set(FIELDS) - {"target_pct"}
OUTPUT = [
    "shop",
    "sku",
    "currency",
    "status",
    "price",
    "discount",
    "net_price",
    "purchase",
    "shipping",
    "other",
    "return_loss",
    "fixed_cost",
    "fee_pct",
    "ad_pct",
    "variable_cost",
    "contribution",
    "margin_pct",
    "break_even_net",
    "break_even_list",
    "target_pct",
    "target_net",
    "target_list",
    "max_discount",
    "target_state",
    "rate_warning",
    "_source",
    "_row",
]


def pct(value, label, unit="percent"):
    raw = str(value).strip().replace("％", "%")
    if unit == "fraction" and not raw.endswith("%"):
        return number(raw, label, high=1, places=6) * 100
    return number(raw.removesuffix("%").strip(), label, high=100)


def calculate(row, options):
    digits = integer(options.get("digits", 2), "digits", high=4)
    amounts = {
        key: number(text(row, key), key, places=digits)
        for key in ("price", "discount", "purchase", "shipping", "other", "return_loss")
    }
    price = amounts["price"]
    discount = amounts["discount"] + number(
        options.get("discount_delta", 0), "discount_delta", low=None, places=digits
    )
    check(0 <= discount < price, "优惠调整后须非负且小于标价")
    net = price - discount
    fixed = sum(amounts[k] for k in ("purchase", "shipping", "other", "return_loss"))
    rate_unit = options.get("rate_unit", "percent")
    fee = pct(text(row, "fee_pct"), "fee_pct", rate_unit)
    ads = pct(text(row, "ad_pct"), "ad_pct", rate_unit) + number(
        options.get("ad_delta_pp", 0), "ad_delta_pp", low=-100, high=100
    )
    check(0 <= ads <= 100, "调整后的广告占比超出 0 至 100")
    rate = (fee + ads) / 100
    check(rate < 1, "两项费率合计达到或超过 100%，无法按常规公式定价")
    target = options.get("target_pct", row.get("target_pct", ""))
    target = (
        pct(target, "target_pct", "percent" if "target_pct" in options else rate_unit)
        if target != ""
        else None
    )
    checked = ["fee_pct", "ad_pct"] + ([] if "target_pct" in options else ["target_pct"])
    ambiguous = [
        k
        for k in checked
        if "rate_unit" not in options
        and row.get(k)
        and not row[k].endswith(("%", "％"))
        and 0 < D(row[k]) < 1
    ]
    warning = "请确认按百分数读取 " + ", ".join(ambiguous) if ambiguous else ""
    unit = D(1).scaleb(-digits)
    variable = net * rate
    contribution = net - fixed - variable
    margin = contribution / net
    floor = max(unit, money(fixed / (1 - rate), up=True, digits=digits))
    target_net = target_list = None
    if target is None:
        target_state = "unspecified"
    elif rate + target / 100 > 1 or (rate + target / 100 == 1 and fixed > 0):
        target_state = "unreachable"
    else:
        target_net = (
            unit
            if not fixed
            else max(unit, money(fixed / (1 - rate - target / 100), up=True, digits=digits))
        )
        target_list = target_net + discount
        target_state = "met" if margin * 100 >= target else "below"
    status = "loss" if contribution < 0 else ("break_even" if contribution == 0 else "positive")
    return dict(
        amounts,
        shop=row["shop"],
        sku=row["sku"],
        currency=currency(row),
        status=status,
        discount=discount,
        net_price=net,
        fixed_cost=fixed,
        fee_pct=fee,
        ad_pct=ads,
        variable_cost=money(variable, digits=digits),
        contribution=money(contribution, digits=digits),
        margin_pct=money(margin * 100),
        break_even_net=floor,
        break_even_list=floor + discount,
        target_pct=target,
        target_net=target_net,
        target_list=target_list,
        max_discount=(price - floor if price >= floor else None),
        target_state=target_state,
        rate_warning=warning,
        _source=row["_source"],
        _row=row["_row"],
    )


def process(tables, options):
    allowed(options, {"digits", "target_pct", "discount_delta", "ad_delta_pp", "rate_unit"}, "options")
    check(
        options.get("rate_unit", "percent") in ("percent", "fraction"),
        "rate_unit 只能是 percent 或 fraction",
    )
    integer(options.get("digits", 2), "digits", high=4)
    if "target_pct" in options:
        pct(options["target_pct"], "target_pct")
    number(
        options.get("discount_delta", 0), "discount_delta", low=None, places=int(options.get("digits", 2))
    )
    number(options.get("ad_delta_pp", 0), "ad_delta_pp", low=-100, high=100)
    report = Report(OUTPUT)
    for row in report.unique(tables[0].rows, "shop", "sku"):
        try:
            report.records.append(calculate(row, options))
        except ValueError as exc:
            report.issue(row, "invalid", exc)
    report.summary = {
        "by_contribution": report.counts(),
        "by_target": report.counts("target_state"),
        "rate_warnings": sum(bool(r["rate_warning"]) for r in report.records),
        "scenario": options,
    }
    return report


if __name__ == "__main__":
    raise SystemExit(run("ecom-unit-profit", {"data": (FIELDS, REQUIRED)}, ["pricing.csv"], process))
