import shutil
from decimal import Decimal as D
from pathlib import Path

import pytest

from cost_audit.demo import performance_demo
from cost_audit.reconcile import reconcile
from cost_audit.review import render_review, review


def test_history(tmp_path: Path) -> None:
    src = tmp_path / "in"
    performance_demo(src)
    result = review(src, D("0.1"))
    r = result["observations"]
    assert len(r) == 8
    assert all(x["baseline"] is None for x in r if x["period"] != "2026-04")
    assert r[3]["baseline"] == 420 and r[3]["scenario_cost"] == 720
    assert r[3]["unit_costs"] == {"per_million_tokens": 20, "per_thousand_requests": 4}
    assert len(r[3]["actions"]) == 2 and len(r[7]["actions"]) == 3
    assert r[7]["unit_costs"]["per_query"] == D("2.3")
    r[3]["resource"] = "<script>"
    assert "<script>" not in render_review(result)


@pytest.mark.parametrize("bad", ["1.1", "-0.5", "NaN"])
def test_limits(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ValueError):
        review(tmp_path, D(bad))


def test_gaps(tmp_path: Path) -> None:
    src = tmp_path / "in"
    performance_demo(src)
    p = src / "usage.csv"
    p.write_text("\n".join(x for x in p.read_text().splitlines() if "2026-02" not in x) + "\n")
    f = src / "performance.csv"
    f.write_text(f.read_text().replace(",USD,1,", ",USD,0.6,"))
    for x in review(src, D(0))["observations"]:
        assert x["unit_costs"] == {} and x["baseline"] is None and not x["actions"]
    f.write_text(f.read_text() + f.read_text().splitlines()[-1] + "\n")
    with pytest.raises(ValueError, match="duplicate"):
        review(src, D(0))


def test_reconciliation(tmp_path: Path) -> None:
    src = tmp_path / "in"
    shutil.copytree("examples/monthly", src)
    data = reconcile(src)
    assert data["reconciled"] and len(data["scopes"]) == 3
    assert data["scopes"][0]["detail"] == 800
    p = src / "statement.csv"
    p.write_text(p.read_text().replace("USD,800", "USD,800.01"))
    assert reconcile(src)["reconciled"]
    p.write_text(p.read_text().replace("800.01", "800.02"))
    assert not reconcile(src)["reconciled"]
    p.write_text(p.read_text().replace("AUD", "GBP"))
    assert sum(r["delta"] is None for r in reconcile(src)["scopes"]) == 2
    p.write_text(p.read_text() + p.read_text().splitlines()[-1] + "\n")
    with pytest.raises(ValueError, match="Duplicate"):
        reconcile(src)
