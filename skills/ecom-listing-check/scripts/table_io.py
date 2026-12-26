"""Portable file boundary shared as a vendored module by the independent skills."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP, ROUND_CEILING, localcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
D = Decimal


def check(condition, message):
    if not condition:
        raise ValueError(message)


def allowed(obj, keys, label):
    check(isinstance(obj, dict), f"{label} 需要 JSON 对象")
    extra = set(obj) - set(keys)
    check(not extra, f"{label} 不认识这些设置 {sorted(extra)}")


def distinct(items):
    seen = {}
    for key, value in items:
        check(key not in seen, f"JSON 重复键 {key}")
        seen[key] = value
    return seen


def number(value, label, *, low=0, high=None, places=4):
    text = str(value).strip()
    check(re.fullmatch(r"[+-]?[0-9]{1,15}(?:\.[0-9]+)?", text), f"{label} 需要普通十进制数")
    result = D(text)
    check(-result.as_tuple().exponent <= places, f"{label} 最多 {places} 位小数")
    if low is not None:
        check(result >= low, f"{label} 不能小于 {low}")
    if high is not None:
        check(result <= high, f"{label} 不能大于 {high}")
    return result


def integer(value, label, *, low=0, high=10**12):
    return int(number(value, label, low=low, high=high, places=0))


def text(row, key):
    value = row.get(key, "").strip()
    check(value, f"{key} 缺失")
    return value


def currency(row):
    code = text(row, "currency").upper()
    check(re.fullmatch(r"[A-Z]{3}", code), "currency 需要三位币种代码")
    return code


def money(value, *, up=False, digits=2):
    unit = D(1).scaleb(-digits)
    out = value.quantize(unit, rounding=ROUND_CEILING if up else ROUND_HALF_UP)
    return out.copy_abs() if out == 0 else out


def identifier(row, *keys):
    return tuple(row.get(k, "") for k in keys)


@dataclass
class Report:
    fields: list
    records: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    summary: dict = field(default_factory=dict)

    def issue(self, row, code, reason):
        refs = ("shop", "warehouse", "sku", "order_id", "ticket_id", "txn_id")
        identifiers = {k: row[k] for k in refs if k in row}
        self.issues.append(
            dict(identifiers, _source=row["_source"], _row=row["_row"], code=code, reason=str(reason))
        )

    def unique(self, rows, *keys):
        buckets = defaultdict(list)
        for row in rows:
            key = identifier(row, *keys)
            if not all(key):
                self.issue(row, "missing_key", "主键缺失 " + ", ".join(keys))
            else:
                buckets[key].append(row)
        for group in buckets.values():
            if len(group) == 1:
                yield group[0]
            else:
                for row in group:
                    self.issue(row, "duplicate_key", "同一主键出现多次，整组隔离")

    def counts(self, field_name="status"):
        return dict(sorted(Counter(r[field_name] for r in self.records).items()))


@dataclass
class Table:
    columns: list
    rows: list


def sheet_rows(blob, sheet):
    try:
        import openpyxl
    except ImportError as exc:
        raise ValueError("XLSX 需要 openpyxl，可改用 UTF-8 CSV") from exc
    from zipfile import BadZipFile

    try:
        book = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=False)
    except (BadZipFile, KeyError, OSError, ValueError) as exc:
        raise ValueError("无法打开 XLSX，请检查文件格式") from exc
    try:
        check(sheet is None or isinstance(sheet, str), "sheet 需要工作表名称")
        check(sheet or len(book.sheetnames) == 1, f"工作簿有多张表，请指定 sheet {book.sheetnames}")
        name = sheet or book.sheetnames[0]
        check(name in book.sheetnames, f"找不到工作表 {name}")
        ws = book[name]
        if hasattr(ws, "reset_dimensions"):
            ws.reset_dimensions()
        for index, cells in enumerate(ws.iter_rows(), 1):
            values = []
            for cell in cells:
                value = cell.value
                if cell.data_type in ("f", "e"):
                    raise ValueError(f"第 {index} 行含公式或错误值，请先另存为纯值")
                if value is None:
                    value = ""
                elif type(value) in (float, int) and abs(value) >= 10**15:
                    raise ValueError(f"第 {index} 行数值过长，请在源系统导出文本格式的编号")
                elif type(value) in (float, int) and "%" in (cell.number_format or ""):
                    value = format((D(str(value)) * 100).normalize(), "f") + "%"
                elif type(value) is int and re.fullmatch(r"0{2,}", cell.number_format or ""):
                    value = str(value).zfill(len(cell.number_format))
                elif isinstance(value, float):
                    value = format(D(str(value)), "f")
                values.append(str(value).strip())
            yield index, values
    finally:
        book.close()


def csv_rows(blob, encoding, delimiter):
    stream = io.StringIO(blob.decode(encoding), newline="")
    reader = csv.reader(stream, delimiter=delimiter, strict=True)
    previous = 0
    for cells in reader:
        yield previous + 1, [s.strip() for s in cells]
        previous = reader.line_num


def read_table(path, blob, profile, aliases, required):
    allowed(profile, ("columns", "constants", "sheet", "encoding", "delimiter", "skip_rows"), path.name)
    mapping = profile.get("columns", {})
    constants = profile.get("constants", {})
    check(
        isinstance(constants, dict)
        and all(isinstance(v, str) and k.strip() and v.strip() for k, v in constants.items()),
        "constants 需要非空字符串值",
    )
    check(not mapping or isinstance(mapping, dict), "columns 需要对象")
    check(
        isinstance(mapping, dict)
        and all(isinstance(v, str) and k.strip() and v.strip() for k, v in mapping.items()),
        "columns 应写为标准列名到原始列名的映射",
    )
    skip = integer(profile.get("skip_rows", 0), "skip_rows", high=10000)
    xlsx = path.suffix.lower() == ".xlsx"
    if xlsx:
        check("encoding" not in profile and "delimiter" not in profile, "XLSX 无需设置编码或分隔符")
        source = sheet_rows(blob, profile.get("sheet"))
    else:
        ext = path.suffix.lower()
        check(ext in (".csv", ".tsv"), "只接受 CSV、TSV、XLSX 文件")
        check("sheet" not in profile, "文本文件没有工作表，请去掉 sheet")
        enc = profile.get("encoding", "utf-8-sig")
        sep = profile.get("delimiter", "\t" if ext == ".tsv" else ",")
        check(enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16"), "不支持的编码")
        check(sep in (",", "\t", ";", "|"), "不支持的分隔符")
        source = csv_rows(blob, enc, sep)
    with_source = iter((i, r) for i, r in source if i > skip and any(r))
    header = next(with_source, (0, []))[1]
    if header:
        header[0] = header[0].lstrip("\ufeff")
    if xlsx:
        while header and not header[-1]:
            header.pop()
    check(header and all(header), f"{path.name} 缺表头或表头含空列")
    lookup = {col.casefold(): i for i, col in enumerate(header)}
    check(len(lookup) == len(header), f"{path.name} 含重复表头")
    if aliases is None:
        aliases = {col: () for col in (list(mapping) or header) + list(constants)}
    allowed(mapping, aliases, "columns")
    allowed(constants, aliases, "constants")
    check(not set(mapping) & set(constants), "常量与列映射不能同名")
    indices = {}
    for key, variants in aliases.items():
        names = [mapping[key]] if key in mapping else [key, *variants]
        matches = {lookup[n.strip().casefold()] for n in names if n.strip().casefold() in lookup}
        check(len(matches) <= 1, f"{path.name} 有多列可以匹配 {key}，请显式映射")
        if key in constants:
            check(not matches, f"已存在 {key} 列，请勿用常量覆盖")
        elif matches:
            indices[key] = next(iter(matches))
        elif key in required or key in mapping:
            raise ValueError(f"{path.name} 找不到列 {key}")
    check(len(set(indices.values())) == len(indices), "多个字段指向同一源列")
    columns = list(indices) + list(constants)
    check(len({c.casefold() for c in columns}) == len(columns), "标准列名重复")
    check(
        not {"_source", "_row"}.intersection(c.casefold() for c in columns),
        "_source 和 _row 为保留字段，请映射到其他名称",
    )
    result = []
    for position, cells in with_source:
        if xlsx and len(cells) < len(header):
            cells += [""] * (len(header) - len(cells))
        check(
            (xlsx and not any(cells[len(header) :])) or len(cells) == len(header),
            f"{path.name} 第 {position} 行列数与表头不符",
        )
        row = {key: cells[idx] for key, idx in indices.items()}
        row.update({k: v.strip() for k, v in constants.items()})
        result.append(dict(row, _source=path.name, _row=position))
    return Table(columns, result)


def encoded(value):
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, default=str, allow_nan=False)
        + "\n"
    ).encode("utf-8")


def safe_cell(value):
    if isinstance(value, str) and re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", value):
        return value
    if isinstance(value, str) and value.lstrip(" \t\r\n\ufeff").startswith(
        ("=", "+", "-", "@", "＝", "＋", "－", "＠")
    ):
        return "'" + value
    return value


def as_csv(fields, rows):
    target = io.StringIO(newline="")
    writer = csv.writer(target, lineterminator="\r\n")
    writer.writerow([safe_cell(k) for k in fields])
    for row in rows:
        writer.writerow([safe_cell(row.get(k, "")) for k in fields])
    return target.getvalue().encode("utf-8-sig")


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def publish(base, name, signature, report, info):
    identifiers = [
        k
        for k in ("shop", "warehouse", "sku", "order_id", "ticket_id", "txn_id")
        if any(k in row for row in report.issues)
    ]
    files = {
        "result.json": encoded(dict(info, records=report.records, issues=report.issues)),
        "results.csv": as_csv(report.fields, report.records),
        "issues.csv": as_csv(["_source", "_row", *identifiers, "code", "reason"], report.issues),
    }
    manifest = {"inputs": signature, "outputs": {n: digest(b) for n, b in files.items()}}
    files["manifest.json"] = encoded(manifest)
    base.mkdir(parents=True, exist_ok=True)
    final = base / (name + "-" + digest(encoded(signature))[:16])

    def reuse():
        for filename, contents in files.items():
            actual = final / filename
            check(
                actual.is_file() and actual.read_bytes() == contents,
                f"结果已修改或不完整，保留原文件，请换 --out 目录 {final}",
            )
        return str(final.resolve()), "reused"

    if final.exists():
        return reuse()
    with tempfile.TemporaryDirectory(dir=base, prefix=".preparing-") as folder:
        ready = Path(folder) / "output"
        ready.mkdir()
        for filename, contents in files.items():
            (ready / filename).write_bytes(contents)
        try:
            ready.rename(final)
        except OSError:
            if not final.is_dir():
                raise
            return reuse()
    return str(final.resolve()), "written"


def run(name, schema, samples, process, *, multiple=False, demo_config=None):
    """Schema maps positional roles to (aliases, required columns)."""
    parser = argparse.ArgumentParser(prog=name, description="默认预览。给出 --out 后写入独立的结果目录。")
    parser.add_argument("files", nargs="*", type=Path, help="按顺序传入 " + ", ".join(schema))
    parser.add_argument("--demo", action="store_true", help="使用技能自带的模拟数据")
    parser.add_argument("--out", type=Path, help="输出根目录，重复运行按内容校验复用")
    parser.add_argument("--config", type=Path, help="中文列名映射和业务规则 JSON")
    parser.add_argument("--strict", action="store_true", help="有隔离行时返回退出码 3")
    args = parser.parse_args()
    try:
        check(not (args.demo and args.files), "--demo 与真实输入不能混用")
        paths = [ROOT / "assets" / p for p in samples] if args.demo else args.files
        check(
            paths and (multiple or len(paths) == len(schema)),
            "请按顺序指定输入表或用 --demo。详见 --help",
        )
        check(len({p.name.casefold() for p in paths}) == len(paths), "为便于追溯，请使用不同的文件名")
        config_path = args.config or (
            ROOT / "assets" / demo_config if args.demo and demo_config else None
        )
        config = (
            json.loads(
                config_path.read_text(encoding="utf-8-sig"),
                object_pairs_hook=distinct,
                parse_constant=lambda v: number(v, "JSON"),
            )
            if config_path
            else {}
        )
        allowed(config, ("tables", "options"), "配置")
        profiles = config.get("tables", {})
        allowed(profiles, set(schema) | {p.name for p in paths}, "tables")
        options = config.get("options", {})
        check(isinstance(options, dict), "options 需要 JSON 对象")
        signature = {
            "skill": name,
            "config_sha256": digest(encoded(config)),
            "demo": args.demo,
            "code": {p: digest((ROOT / "scripts" / p).read_bytes()) for p in ("run.py", "table_io.py")},
            "files": [],
        }
        sources = []
        for path, role in zip(paths, list(schema) * (len(paths) if multiple else 1)):
            blob = path.read_bytes()
            signature["files"].append({"name": path.name, "role": role, "sha256": digest(blob)})
            profile = profiles.get(path.name, profiles.get(role, {}))
            sources.append(read_table(path, blob, profile, *schema[role]))
        with localcontext() as ctx:
            ctx.prec = 50
            report = process(sources, options)
        count = sum(len(t.rows) for t in sources)
        info = {
            "skill": name,
            "demo": args.demo,
            "input_rows": count,
            "output_rows": len(report.records),
            "issue_rows": len(report.issues),
            "summary": report.summary,
        }
        if args.out:
            info["output"], info["mode"] = publish(args.out, name, signature, report, info)
        else:
            info["mode"] = "preview"
        print(encoded(info).decode("utf-8"), end="")
        return 3 if args.strict and report.issues else 0
    except (OSError, UnicodeError, ValueError, csv.Error, ArithmeticError) as exc:
        print(json.dumps({"skill": name, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit("请运行同目录下的 run.py")
