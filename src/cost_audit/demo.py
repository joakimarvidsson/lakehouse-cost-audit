"""Build fictional monthly exports with hand-checkable arithmetic."""

import csv
from pathlib import Path

from .ledger import COLUMNS


def generate(folder: Path, healthy: bool = False) -> None:
    folder.mkdir(parents=True, exist_ok=False)
    month = "02" if healthy else "01"
    stamp = f"2026-{month}-10T06:00:00Z"
    tables: dict[str, list[list[str]]] = {}
    for name, rate in (("list_prices", "2"), ("contract_prices", "1.50")):
        tables[name] = [["AWS", "DEMO", "DBU", "USD", "2026-01-01T00:00:00Z", "", rate]]
    tables["usage"] = []
    tables["runs"] = []
    for i in range(1, 5):
        run = f"r{i}"
        n = "100" if healthy or i < 4 else "400"
        tables["usage"].append(
            [
                str(i),
                "ORIGINAL",
                "west",
                "AWS",
                "DEMO",
                "DBU",
                stamp,
                n,
                "batch",
                "daily",
                run,
                "jobs",
                "core",
                "team-a",
            ]
        )
        tables["runs"].append(
            ["west", "daily", run, "1", "100", "1000", "0" if healthy or i < 4 else ".5", "1"]
        )
    tables["usage"] += [
        [
            "5",
            "ORIGINAL",
            "west",
            "AWS",
            "DEMO",
            "DBU",
            stamp,
            "80",
            "sql",
            "",
            "",
            "BI",
            "ops",
            "team-b",
        ],
        [
            "6",
            "RETRACTION",
            "west",
            "AWS",
            "DEMO",
            "DBU",
            stamp,
            "-80",
            "sql",
            "",
            "",
            "BI",
            "ops",
            "team-b",
        ],
        [
            "7",
            "RESTATEMENT",
            "west",
            "AWS",
            "DEMO",
            "DBU",
            stamp,
            "40" if healthy else "200",
            "sql",
            "",
            "",
            "BI",
            "ops",
            "team-b",
        ],
        [
            "8",
            "ORIGINAL",
            "west",
            "AWS",
            "DEMO",
            "DBU",
            stamp,
            "100",
            "lab",
            "",
            "",
            "interactive",
            "dev" if healthy else "",
            "team-c",
        ],
    ]
    tables["resources"] = [
        ["west", "lab", "interactive", "12" if healthy else "80"],
        ["west", "sql", "warehouse", "24"],
    ]
    tables["nodes"] = [["west", "batch", ".65" if healthy else ".12", ".26", "1"]]
    tables["warehouse_events"] = [["west", "sql", ".08" if healthy else ".60", "1"]]
    tables["queries"] = [["west", "sql", ".7" if healthy else ".06", "1"]]
    for name, rows in tables.items():
        with (folder / f"{name}.csv").open("x", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(COLUMNS[name].split())
            writer.writerows(rows)
