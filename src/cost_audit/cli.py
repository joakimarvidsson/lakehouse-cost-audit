"""Console entry point for a local, read-only audit."""

import argparse
import json
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from .demo import generate
from .engine import audit, compare
from .report import write_report


def run() -> int:
    parser = argparse.ArgumentParser(prog="lakehouse-cost-audit")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("validate", "audit", "compare", "report", "demo"):
        cmd = sub.add_parser(command)
        if command != "demo":
            cmd.add_argument("input", type=Path)
        if command == "compare":
            cmd.add_argument("after", type=Path)
        if command != "validate":
            cmd.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.command == "demo":
        with TemporaryDirectory() as d:
            root = Path(d)
            generate(root / "before")
            generate(root / "after", True)
            before, after = [audit(root / n, True) for n in ("before", "after")]
            write_report(before, args.out)
            write_report(after, args.out / "healthy")
            (args.out / "comparison.json").write_text(
                json.dumps(compare(before, after), default=str, indent=2) + "\n"
            )
            generate(args.out / "inputs")
            generate(args.out / "healthy" / "inputs", True)
        print(args.out / "index.html")
        return 0
    if args.command == "compare":
        result = compare(audit(args.input), audit(args.after))
        with args.out.open("x") as stream:
            json.dump(result, stream, default=str, indent=2)
            stream.write("\n")
        return 0
    if args.command == "report":
        data = json.loads(args.input.read_text(), parse_float=D)
        if not isinstance(data, dict):
            raise ValueError("Expected an audit object")
        if data.get("valid") is False and data.get("pricing_issues"):
            write_report(data, args.out)
            print(args.out / "audit.json")
            return 2
        for row in data["totals"] + data["findings"]:
            for field in ("low", "high", "coverage", "list_cost", "modeled_low", "modeled_high"):
                if field in row:
                    row[field] = D(row[field])
    else:
        data = audit(args.input)
    if args.command == "validate":
        print(
            json.dumps(
                {
                    k: data[k]
                    for k in ("valid", "record_count", "pricing_issues", "reconciliation")
                    if k in data
                },
                default=str,
            )
        )
    else:
        write_report(data, args.out)
        print(args.out / ("index.html" if data["valid"] else "audit.json"))
    return 0 if data["valid"] else 2


def main() -> None:
    try:
        raise SystemExit(run())
    except (OSError, ValueError, KeyError, duckdb.Error, ArithmeticError) as e:
        raise SystemExit(f"Audit stopped: {e}") from e
