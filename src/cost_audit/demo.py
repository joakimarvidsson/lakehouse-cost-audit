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


def performance_demo(folder: Path) -> None:
    from .review import FIELDS

    folder.mkdir(parents=True, exist_ok=False)
    with (folder / "list_prices.csv").open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(COLUMNS["list_prices"].split())
        w.writerow(["AWS", "DEMO", "DBU", "USD", "2026-01-01T00:00:00Z", "", "2"])
    with (folder / "usage.csv").open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(COLUMNS["usage"].split())
        for resource, workload, values in [
            ("forecast", "inference", [200, 220, 210, 400]),
            ("reporting", "sql", [100, 105, 110, 115]),
        ]:
            for m, v in enumerate(values, 1):
                w.writerow(
                    [
                        resource + str(m),
                        "ORIGINAL",
                        "west",
                        "AWS",
                        "DEMO",
                        "DBU",
                        f"2026-{m:02}-15T12:00:00Z",
                        v,
                        resource,
                        "",
                        "",
                        workload,
                        "core",
                        "team-a",
                    ]
                )
    with (folder / "performance.csv").open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(FIELDS)
        w.writerow(
            [
                "2026-04",
                "west",
                "forecast",
                "inference",
                "USD",
                "1",
                "",
                "",
                "",
                "",
                "0.18",
                "40000000",
                "200000",
            ]
        )
        w.writerow(
            [
                "2026-04",
                "west",
                "reporting",
                "sql",
                "USD",
                "1",
                "100",
                "1600",
                "12",
                "0.25",
                "",
                "",
                "",
            ]
        )
