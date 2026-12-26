"""Merge selected columns. Never choose a winner when one key has distinct values."""

from collections import defaultdict

from table_io import Report, allowed, check, identifier, run


def clean(tables, options):
    allowed(options, {"keys", "required"}, "options")
    fields = tables[0].columns
    check(
        all(set(table.columns) == set(fields) for table in tables),
        "各表字段不同，请用 tables 为每个文件指定相同的一组标准列",
    )
    keys = options.get("keys", [])
    required = options.get("required", [])
    for group in (keys, required):
        check(
            isinstance(group, list) and all(isinstance(k, str) and k in fields for k in group),
            "keys 和 required 必须是已有标准列名组成的数组",
        )
        check(len(group) == len(set(group)), "keys 或 required 含重复字段")
    report = Report(fields + ["_source", "_row"])
    groups = defaultdict(list)
    for table in tables:
        for row in table.rows:
            key = identifier(row, *keys) if keys else (row["_source"], row["_row"])
            if not all(key):
                report.issue(row, "missing_key", "主键缺失 " + ", ".join(k for k in keys if not row[k]))
            else:
                groups[key].append(row)
    repeats = conflicts = 0
    for group in groups.values():
        first = group[0]
        changed = [k for k in fields if any(r[k] != first[k] for r in group[1:])]
        if changed:
            conflicts += 1
            for row in group:
                report.issue(row, "conflict", "同键不同值，整组隔离。差异列 " + ", ".join(changed))
            continue
        missing = [k for k in required if not first[k]]
        if missing:
            for row in group:
                report.issue(row, "missing_value", "缺值 " + ", ".join(missing))
            continue
        report.records.append(first)
        for duplicate in group[1:]:
            repeats += 1
            report.issue(
                duplicate, "duplicate", f"相同记录已保留于 {first['_source']} 第 {first['_row']} 行"
            )
    report.summary = {
        "keys": keys,
        "columns": fields,
        "files": len(tables),
        "duplicate_rows": repeats,
        "conflict_groups": conflicts,
        "other_rejected": sum(i["code"].startswith("missing") for i in report.issues),
    }
    return report


if __name__ == "__main__":
    raise SystemExit(
        run(
            "batch-table-clean",
            {"data": (None, ())},
            ["早班.csv", "晚班.csv"],
            clean,
            multiple=True,
            demo_config="mapping.json",
        )
    )
