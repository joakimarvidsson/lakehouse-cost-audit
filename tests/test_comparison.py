"""Cost reductions must survive the checks for every job in scope."""

import csv
import json
import sys
from pathlib import Path

import pytest

from cost_audit.cli import run
from cost_audit.demo import generate
from cost_audit.engine import audit, compare


def change(table: Path, index: int, **values: str) -> None:
    with table.open() as f:
        rows = list(csv.DictReader(f))
    rows[index].update(values)
    with table.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


@pytest.fixture
def jobs(tmp_path: Path) -> Path:
    root = tmp_path / "month"
    generate(root)
    usage = root / "usage.csv"
    usage.write_text("\n".join(usage.read_text().splitlines()[:5]) + "\n")
    for i in [2, 3]:
        change(usage, i, job="other")
        change(root / "runs.csv", i, job="other")
    change(root / "runs.csv", 3, duration_s="300")
    return root


def test_one_slow_job_is_not_hidden_by_account_p95(jobs: Path) -> None:
    before = audit(jobs)
    change(jobs / "usage.csv", 3, usage_quantity="100")
    assert compare(before, audit(jobs))[0]["list_cost_reduction"] == 600
    change(jobs / "runs.csv", 0, duration_s="280")
    result = compare(before, audit(jobs))[0]
    assert result["before_p95"] == result["after_p95"] == 300
    assert not result["comparable"]
    assert result["list_cost_reduction"] is None
    assert "service degraded" in result["reasons"]


def test_job_failure_cannot_be_offset_by_other_job_success(jobs: Path) -> None:
    runs = jobs / "runs.csv"
    change(runs, 2, success="0", units="0")
    before = audit(jobs)
    change(jobs / "usage.csv", 3, usage_quantity="100")
    change(runs, 0, units="2000")
    change(runs, 1, success="0", units="0")
    change(runs, 2, success="1", units="500")
    change(runs, 3, units="500")
    after = audit(jobs)
    assert before["totals"][0]["success_rate"] == after["totals"][0]["success_rate"]
    assert [j["units"] for j in before["jobs"]] == [j["units"] for j in after["jobs"]]
    result = compare(before, after)[0]
    assert result["list_cost_reduction"] is None
    assert "service degraded" in result["reasons"]


@pytest.mark.parametrize("workload", ["BI", ""])
def test_ambiguous_workload_mix_is_not_comparable(jobs: Path, workload: str) -> None:
    change(jobs / "usage.csv", 1, workload=workload)
    before = audit(jobs)
    change(jobs / "usage.csv", 3, usage_quantity="100")
    assert compare(before, audit(jobs))[0]["list_cost_reduction"] is None


def test_empty_job_output_cannot_hide_in_other_jobs(jobs: Path) -> None:
    for i in (0, 1):
        change(jobs / "runs.csv", i, units="0")
    before = audit(jobs)
    change(jobs / "usage.csv", 3, usage_quantity="100")
    assert compare(before, audit(jobs))[0]["list_cost_reduction"] is None


def test_mixed_currency_findings_link_to_the_right_allocation(jobs: Path) -> None:
    change(jobs / "usage.csv", 3, sku_name="other")
    with (jobs / "list_prices.csv").open("a") as f:
        f.write("AWS,other,DBU,EUR,2026-01-01T00:00:00Z,,2\n")
    (jobs / "contract_prices.csv").unlink()
    result = audit(jobs)
    assert {f["currency"] for f in result["findings"]} == {"USD", "EUR"}
    for finding in result["findings"]:
        allocation = result["allocations"][finding["allocation"]]
        assert (allocation["list_currency"], allocation["run"]) == (
            finding["currency"],
            finding["run"],
        )


def test_replaying_an_invalid_price_report_preserves_status_and_evidence(
    jobs: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    change(jobs / "list_prices.csv", 0, sku_name="missing")
    data = audit(jobs)
    assert not data["valid"]
    source = jobs / "audit.json"
    output = jobs / "replayed"
    source.write_text(json.dumps(data))
    monkeypatch.setattr(sys, "argv", ["audit", "report", str(source), "--out", str(output)])
    assert run() == 2
    assert json.loads((output / "audit.json").read_text()) == data
    assert not (output / "index.html").exists()
