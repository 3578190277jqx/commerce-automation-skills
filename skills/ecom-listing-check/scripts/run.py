"""Offline listing checks against the merchant's own facts, with explicit review reasons."""

import re
import unicodedata
from collections import Counter

from table_io import D, Report, allowed, check, integer, run, text

FIELDS = {
    "shop": ["店铺"],
    "sku": ["商品编码", "货号"],
    "title": ["标题", "商品标题"],
    "product": ["品名", "基础品名"],
    "facts": ["核实规格", "已核实卖点"],
    "required_terms": ["标题必含词"],
    "max_chars": ["标题字数上限"],
}
OUTPUT = [
    "shop",
    "sku",
    "status",
    "title",
    "length",
    "max_chars",
    "missing_terms",
    "watch_hits",
    "unverified_specs",
    "problems",
    "draft",
    "_source",
    "_row",
]
UNITS = {
    "ml": ("volume", 1),
    "毫升": ("volume", 1),
    "l": ("volume", 1000),
    "升": ("volume", 1000),
    "kg": ("mass", 1000),
    "千克": ("mass", 1000),
    "g": ("mass", 1),
    "克": ("mass", 1),
    "mm": ("length", 1),
    "毫米": ("length", 1),
    "cm": ("length", 10),
    "厘米": ("length", 10),
}
SPEC = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*(" + "|".join(sorted(UNITS, key=len, reverse=True)) + r")(?![a-z])"
)
DEFAULT_WATCH = ["全网第一", "绝对", "永不", "100%", "全网最低", "国家级"]


def norm(value):
    return unicodedata.normalize("NFKC", value).casefold()


def specs(value):
    for match in SPEC.finditer(norm(value)):
        magnitude, unit = match.groups()
        dimension, factor = UNITS[unit]
        yield (dimension, D(magnitude) * factor), match.group().strip()


def terms(value):
    return list(dict.fromkeys(p.strip() for p in value.split("|") if p.strip()))


def contains(title, term):
    pattern = re.escape(norm(term)).replace(r"\ ", r"\s*")
    if norm(term)[0].isdigit():
        pattern = r"(?<![\d.])" + pattern
    if norm(term)[-1].isdigit():
        pattern += r"(?![\d.])"
    if re.search(pattern, norm(title)):
        return True
    if SPEC.fullmatch(norm(term)):
        return next(specs(term))[0] in {key for key, _ in specs(title)}
    return False


def audit(row, options):
    title = row["title"]
    product = text(row, "product")
    facts = terms(row["facts"])
    required = terms(row.get("required_terms", ""))
    limit = row.get("max_chars") or options.get("max_chars")
    if limit is not None:
        limit = integer(limit, "max_chars", low=1, high=100000)
    watch = options.get("watch_terms", DEFAULT_WATCH)
    flags = []
    missing = [term for term in required if not contains(title, term)]
    hits = [term for term in watch if contains(title, term)]
    trusted = " ".join([product] + facts)
    verified = {key for key, _ in specs(trusted)}
    unknown = list(dict.fromkeys(raw for key, raw in specs(title) if key not in verified))
    if not title:
        flags.append("empty_title")
    if limit and len(title) > limit:
        flags.append("too_long")
    if missing:
        flags.append("missing_terms")
    if hits:
        flags.append("watch_terms")
    if unknown:
        flags.append("unverified_specs")
    if not facts:
        flags.append("missing_facts")
    draft = ""
    if flags and facts and all(contains(trusted, t) for t in required):
        if (limit is None or len(trusted) <= limit) and not any(
            contains(trusted, term) for term in watch
        ):
            draft = trusted
    status = (
        "fix"
        if set(flags) & {"empty_title", "too_long", "missing_terms"}
        else ("review" if flags else "clear")
    )
    return dict(
        shop=row["shop"],
        sku=row["sku"],
        status=status,
        title=title,
        length=len(title),
        max_chars=limit,
        missing_terms=" | ".join(missing),
        watch_hits=" | ".join(hits),
        unverified_specs=" | ".join(unknown),
        problems=" | ".join(flags),
        draft=draft,
        _source=row["_source"],
        _row=row["_row"],
    )


def process(tables, options):
    allowed(options, {"max_chars", "watch_terms"}, "options")
    if "max_chars" in options:
        integer(options["max_chars"], "max_chars", low=1, high=100000)
    watch = options.get("watch_terms", DEFAULT_WATCH)
    check(
        isinstance(watch, list) and all(isinstance(t, str) and t.strip() for t in watch),
        "watch_terms 需要非空词组成的列表，可用空列表关闭",
    )
    report = Report(OUTPUT)
    for row in report.unique(tables[0].rows, "shop", "sku"):
        try:
            report.records.append(audit(row, options))
        except ValueError as exc:
            report.issue(row, "invalid", exc)
    issues = Counter(flag for r in report.records for flag in r["problems"].split(" | ") if flag)
    report.summary = {
        "by_status": report.counts(),
        "by_problem": dict(issues),
        "drafts": sum(bool(r["draft"]) for r in report.records),
    }
    return report


if __name__ == "__main__":
    raise SystemExit(
        run(
            "ecom-listing-check",
            {"data": (FIELDS, ("shop", "sku", "title", "product", "facts"))},
            ["listings.csv"],
            process,
        )
    )
