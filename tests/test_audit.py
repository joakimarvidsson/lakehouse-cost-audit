import csv
from decimal import Decimal as D
from pathlib import Path

import duckdb
import pytest

from cost_audit.demo import generate
from cost_audit.engine import audit, compare
from cost_audit.ledger import clean
from cost_audit.report import write_report


@pytest.fixture
def scope(tmp_path: Path) -> Path:
    path = tmp_path / "month"
    generate(path)
    return path


def replace(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


def keep_jobs(scope: Path) -> None:
    p = scope / "usage.csv"
    p.write_text("\n".join(p.read_text().splitlines()[:5]) + "\n")


def test_golden(scope: Path) -> None:
    data = audit(scope)
    assert data["valid"]
    assert data["record_count"] == 8
    assert data["reconciliation"][0]["quantity"] == 1000
    assert data["reconciliation"][0]["delta"] == 0
    assert data["contract_totals"][0]["contract_cost"] == 1500
    t = data["totals"][0]
    assert (t["list_cost"], t["modeled_low"], t["modeled_high"]) == (2000, D("197.50"), D("592.50"))
    assert not t["complete"] and t["cost_per_success"] is None
    assert data["jobs"][0]["cost_per_success"] == 350
    assert data["jobs"][0]["cost_per_unit"] == D(".35")
    assert data["jobs"][0]["p95_seconds"] == 100
    assert {f["rule"] for f in data["findings"]} == {
        "retry",
        "oversized",
        "idle_warehouse",
        "interactive",
        "missing_tag",
        "expensive_run",
    }
    assert sum(f["high"] > 0 and f["run"] == "r4" for f in data["findings"]) == 1
    for rows in data["breakdowns"].values():
        assert sum(r["list_cost"] for r in rows) == 2000


def test_healthy(tmp_path: Path) -> None:
    d = tmp_path / "healthy"
    generate(d, True)
    data = audit(d)
    assert not data["findings"]
    assert data["totals"][0]["list_cost"] == 1080


def test_telemetry_gap(scope: Path) -> None:
    for name in ("nodes", "queries", "runs"):
        (scope / f"{name}.csv").unlink()
    assert audit(scope)["totals"][0]["modeled_high"] == 0


def test_reduced_coverage(scope: Path) -> None:
    replace(scope / "nodes.csv", ",1\n", ",0.8\n")
    assert not any(f["rule"] == "oversized" for f in audit(scope)["findings"])


def test_no_activity(scope: Path) -> None:
    p = scope / "usage.csv"
    p.write_text(p.read_text().splitlines()[0] + "\n")
    data = audit(scope)
    assert data["valid"] and not data["totals"] and not data["findings"]


def test_cancelled(scope: Path) -> None:
    p = scope / "usage.csv"
    rows = p.read_text().splitlines()
    p.write_text("\n".join([rows[0], rows[5], rows[6]]) + "\n")
    data = audit(scope)
    assert data["totals"][0]["list_cost"] == 0
    assert not data["allocations"] and not data["findings"]


@pytest.mark.parametrize(
    ("rate", "reason"), [("2", "duplicate"), ("3", "ambiguous"), ("", "missing")]
)
def test_bad_prices(scope: Path, rate: str, reason: str) -> None:
    p = scope / "list_prices.csv"
    if rate:
        p.write_text(p.read_text() + p.read_text().splitlines()[1][:-1] + rate + "\n")
    else:
        replace(p, "AWS", "AZURE")
    data = audit(scope)
    assert not data["valid"] and "totals" not in data
    assert {r["issue"] for r in data["pricing_issues"]} == {reason}


def test_dst_and_window(scope: Path) -> None:
    keep_jobs(scope)
    replace(scope / "usage.csv", "2026-01-10T06:00:00Z", "2026-11-01T01:30:00-05:00")
    p = scope / "usage.csv"
    p.write_text(p.read_text().replace("-05:00", "-04:00", 1))
    replace(
        scope / "list_prices.csv",
        ",,2",
        ",2026-11-01T06:30:00Z,2\nAWS,DEMO,DBU,USD,2026-11-01T06:30:00Z,,3",
    )
    assert audit(scope)["totals"][0]["list_cost"] == 2000


def test_currency(scope: Path) -> None:
    p = scope / "usage.csv"
    lines = p.read_text().splitlines()
    lines[-1] = lines[-1].replace("DEMO", "OTHER")
    p.write_text("\n".join(lines) + "\n")
    prices = scope / "list_prices.csv"
    prices.write_text(prices.read_text() + "AWS,OTHER,DBU,EUR,2026-01-01T00:00:00Z,,3\n")
    (scope / "contract_prices.csv").unlink()
    assert {r["currency"]: r["list_cost"] for r in audit(scope)["totals"]} == {
        "USD": 1800,
        "EUR": 300,
    }


def test_shared(scope: Path) -> None:
    replace(scope / "usage.csv", ",sql,", ",batch,")
    data = audit(scope)
    assert sum(r["list_cost"] for r in data["allocations"] if r["resource"] == "batch") == 1800
    assert data["jobs"][0]["list_cost"] == 1400


@pytest.mark.parametrize(
    ("old", "new"), [("2,ORIGINAL", "1,ORIGINAL"), ("-80", "80"), ("06:00:00Z", "06:00:00")]
)
def test_invalid_ledger(scope: Path, old: str, new: str) -> None:
    replace(scope / "usage.csv", old, new)
    with pytest.raises(ValueError):
        audit(scope)


def test_compare(scope: Path) -> None:
    keep_jobs(scope)
    before = audit(scope)
    replace(scope / "usage.csv", ",400,", ",100,")
    assert compare(before, audit(scope))[0]["list_cost_reduction"] == 600
    replace(scope / "runs.csv", ",100,", ",150,")
    assert compare(before, audit(scope))[0]["list_cost_reduction"] is None
    replace(scope / "list_prices.csv", ",,2", ",,1")
    assert "prices changed" in compare(before, audit(scope))[0]["reasons"]


def test_volume(scope: Path) -> None:
    keep_jobs(scope)
    before = audit(scope)
    replace(scope / "runs.csv", ",1000,", ",1100,")
    assert not compare(before, audit(scope))[0]["comparable"]


def test_parquet(scope: Path) -> None:
    before = audit(scope)
    p = scope / "usage.csv"
    with duckdb.connect() as con:
        con.read_csv(str(p), all_varchar=True).write_parquet(str(scope / "usage.parquet"))
    p.unlink()
    assert before == audit(scope)


def test_escaping(scope: Path, tmp_path: Path) -> None:
    replace(scope / "usage.csv", "team-a", "=<script>")
    out = tmp_path / "out"
    write_report(audit(scope), out)
    assert "=<script>" not in (out / "index.html").read_text()
    with (out / "findings.csv").open() as f:
        assert next(csv.DictReader(f))["owner"] == "'=<script>"
    with pytest.raises(FileExistsError):
        write_report(audit(scope), out)


def test_unmeasured_invoice(scope: Path) -> None:
    (scope / "totals.csv").write_text("currency_code,invoice,cloud_infrastructure\nUSD,1900,600\n")
    d = audit(scope)
    assert d["totals"][0]["list_cost"] == 2000 and d["external_totals"][0]["invoice"] == 1900
    assert not compare(d, d)[0]["comparable"]


def test_nonfinite() -> None:
    with pytest.raises(ValueError):
        clean("runs", {"coverage": "NaN"})
