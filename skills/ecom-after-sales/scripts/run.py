"""Evidence-bound triage. Customer text is compared to literal words, never executed or echoed."""

import unicodedata

from table_io import Report, allowed, check, integer, run, text

FIELDS = {
    "shop": ["店铺"],
    "ticket_id": ["工单号"],
    "order_id": ["订单号"],
    "message": ["客户留言", "诉求"],
    "delivery": ["物流状态"],
    "days_late": ["超期天数"],
    "refund": ["退款状态"],
}
OUTPUT = [
    "shop",
    "ticket_id",
    "order_id",
    "priority",
    "route",
    "signals",
    "delivery",
    "days_late",
    "refund",
    "evidence",
    "next_check",
    "draft",
    "decision",
    "_source",
    "_row",
]
DELIVERY = {
    "已签收": "delivered",
    "已发货": "shipped",
    "运输中": "shipped",
    "未发货": "unshipped",
    "未知": "unknown",
}
REFUND = {
    "未申请": "none",
    "处理中": "pending",
    "退款中": "pending",
    "已退款": "refunded",
    "未知": "unknown",
}
WORDS = {
    "risk": ["起火", "冒烟", "人身伤害", "受伤", "泄露", "盗刷", "caught fire", "injury"],
    "complaint": ["投诉", "曝光", "举报", "chargeback", "complaint"],
    "damage": ["破损", "碎了", "裂了", "损坏", "漏水", "damaged", "broken"],
    "missing": ["没收到", "未收到", "找不到包裹", "未送达", "not received", "never arrived"],
    "refund": ["退款", "退钱", "refund"],
    "exchange": ["换货", "退货", "退掉", "exchange", "return item"],
    "tracking": ["物流", "快递", "到哪", "发货", "催单", "送到", "tracking", "delivery"],
}
RESPONSES = {
    "urgent_review": ("P0", "转交负责人核实风险，按商家应急流程处理，不自动回复", ""),
    "complaint": (
        "P1",
        "复核历史沟通、争议节点及平台处理期限",
        "您好，理解您的顾虑。此事需要进一步核查处理记录，感谢您告知。",
    ),
    "confirm_order": (
        "P1",
        "通过原平台关联订单，避免重复收集个人资料",
        "您好，请在原平台关联相关订单，方便核实本次诉求。",
    ),
    "check_refund": (
        "P1",
        "核对原退款单号、状态与入账回执，避免重复退款",
        "您好，需先核对原退款记录与入账进度，请以平台退款详情为准。",
    ),
    "signed_missing": (
        "P1",
        "复核签收凭证和代收点，发起承运商核查前确认权限",
        "您好，物流显示已签收，您反馈尚未收到。需要核对签收凭证和代收情况。",
    ),
    "damage": (
        "P1",
        "比对破损照片、发货记录和适用售后规则",
        "您好，很抱歉影响使用。可在平台补充商品破损处照片，已提交的无需重复提供。",
    ),
    "refund_review": (
        "P1",
        "核验实付、历史退款、商品状态和售后条款，交由有权限人员决定",
        "您好，退换或退款申请需要结合订单状态和售后规则核实，处理结果以平台记录为准。",
    ),
    "delayed": (
        "P1",
        "核对承诺送达日、最后一次物流扫描和承运商反馈",
        "您好，很抱歉让您久等。需要查看最新物流节点，核实延误原因。",
    ),
    "tracking": (
        "P2",
        "核对发货记录及物流节点，不推测送达日期",
        "您好，需要核对订单的最新发货与物流记录，您也可以在订单详情查看进度。",
    ),
    "manual": ("P2", "人工阅读原工单，确认诉求和缺少的凭证", ""),
}


def normalized(value):
    return unicodedata.normalize("NFKC", value).casefold().strip()


def status(value, mapping):
    raw = normalized(value) or "unknown"
    normalized_value = mapping.get(raw, raw)
    check(normalized_value in mapping.values(), "不认识的状态，请先规范物流或退款状态")
    return normalized_value


def decide(signals, linked, delivery, refund, late, threshold):
    if "risk" in signals:
        return "urgent_review"
    if "complaint" in signals:
        return "complaint"
    if not linked:
        return "confirm_order"
    if "refund" in signals and refund in ("refunded", "pending"):
        return "check_refund"
    if "missing" in signals and delivery == "delivered":
        return "signed_missing"
    if "damage" in signals:
        return "damage"
    if signals & {"refund", "exchange"}:
        return "refund_review"
    if signals & {"missing", "tracking"}:
        if delivery in ("shipped", "unshipped") and late is not None and late >= threshold:
            return "delayed"
        return "tracking"
    return "manual"


def triage(row, words, threshold):
    msg = normalized(text(row, "message"))
    signals = {kind for kind, phrases in words.items() if any(normalized(v) in msg for v in phrases)}
    try:
        delivery = status(row["delivery"], DELIVERY)
        refund = status(row["refund"], REFUND)
        late = integer(row["days_late"], "days_late", high=3650) if row.get("days_late") else None
    except ValueError:
        if not signals & {"risk", "complaint"}:
            raise
        delivery, refund, late = "unknown", "unknown", None
        signals.add("invalid_status")
    route = decide(signals, bool(row["order_id"]), delivery, refund, late, threshold)
    priority, check_next, draft = RESPONSES[route]
    return dict(
        shop=row["shop"],
        ticket_id=row["ticket_id"],
        order_id=row["order_id"],
        priority=priority,
        route=route,
        signals=" | ".join(sorted(signals)),
        delivery=delivery,
        days_late=late,
        refund=refund,
        evidence=f"{row['_source']}#{row['_row']}",
        next_check=check_next,
        draft=draft,
        decision="manual_review" if not draft else "draft_only",
        _source=row["_source"],
        _row=row["_row"],
    )


def process(tables, options):
    allowed(options, {"late_days", "extra_keywords"}, "options")
    threshold = integer(options.get("late_days", 2), "late_days", low=1, high=3650)
    keywords = options.get("extra_keywords", {})
    allowed(keywords, WORDS, "extra_keywords")
    for values in keywords.values():
        check(
            isinstance(values, list) and all(isinstance(t, str) and t.strip() for t in values),
            "每类扩充关键词应为非空字符串的数组",
        )
    words = {k: defaults + keywords.get(k, []) for k, defaults in WORDS.items()}
    report = Report(OUTPUT)
    for row in report.unique(tables[0].rows, "shop", "ticket_id"):
        try:
            report.records.append(triage(row, words, threshold))
        except ValueError as exc:
            report.issue(row, "invalid", exc)
    report.records.sort(key=lambda r: r["priority"])
    report.summary = {
        "priorities": report.counts("priority"),
        "routes": report.counts("route"),
        "late_days": threshold,
        "drafts": sum(bool(r["draft"]) for r in report.records),
    }
    return report


if __name__ == "__main__":
    raise SystemExit(
        run("ecom-after-sales", {"data": (FIELDS, set(FIELDS) - {"days_late"})}, ["tickets.csv"], process)
    )
