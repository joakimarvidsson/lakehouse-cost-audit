"""Console entry point for a local, read-only audit."""

import argparse
import json
import subprocess
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from .demo import generate, performance_demo
from .engine import audit, compare
from .reconcile import reconcile
from .report import write_report
from .review import publish_review, review


def run() -> int:
    parser = argparse.ArgumentParser(prog="lakehouse-cost-audit")
    sub = parser.add_subparsers(dest="command", required=True)
    other = sub.add_parser("reconcile")
    other.add_argument("input", type=Path)
    inspect = sub.add_parser("review")
    inspect.add_argument("input", type=Path, nargs="?")
    inspect.add_argument("--out", required=True, type=Path)
    inspect.add_argument("--reduction", default="0.10")
    inspect.add_argument("--pdf", action="store_true")
    for command in ("validate", "audit", "compare", "report", "demo"):
        cmd = sub.add_parser(command)
        if command != "demo":
            cmd.add_argument("input", type=Path)
        if command == "compare":
            cmd.add_argument("after", type=Path)
        if command != "validate":
            cmd.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.command == "reconcile":
        report = reconcile(args.input)
        print(json.dumps(report, default=str, indent=2))
        return 0 if report["reconciled"] else 2
    if args.command == "review":
        with TemporaryDirectory() as temp:
            folder = args.input or Path(temp) / "inputs"
            if args.input is None:
                performance_demo(folder)
            data = review(folder, D(args.reduction), args.input is None)
            publish_review(data, args.out, args.pdf)
            if args.input is None:
                performance_demo(args.out / "inputs")
        print(args.out / "index.html")
        return 0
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
    except (
        subprocess.SubprocessError,
        OSError,
        ValueError,
        KeyError,
        duckdb.Error,
        ArithmeticError,
    ) as e:
        raise SystemExit(f"Audit stopped: {e}") from e
