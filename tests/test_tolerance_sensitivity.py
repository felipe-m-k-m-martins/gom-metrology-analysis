import csv
import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import tolerance_sensitivity as ts  # noqa: E402

CSV = ROOT / "results" / "tolerance-table.csv"


def _row(**changes):
    row = {
        "row": "1", "property": "flatness", "datum": "", "nominal_mm": "+0.00",
        "tol_minus_mm": "+0.00", "tol_plus_mm": "+0.10", "dev_mm": "+0.03",
    }
    return {**row, **changes}


def _write(tmp_path, rows):
    path = tmp_path / "table.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(_row()))
        w.writeheader()
        w.writerows(rows)
    return path


def test_published_smallest_tolerances():
    smallest = {g.name: g.smallest for g in ts.load_groups(CSV)}
    assert smallest == {
        "position, Plane 1, Plane 2, Plane 3": Decimal("0.23"),
        "position, Plane 1, Plane 6, Plane 7": Decimal("0.14"),
        "position, Plane 8, Cylinder 1, Cylinder 2": Decimal("0.16"),
        "two-point size, Ø4.80": Decimal("0.12"),
        "two-point size, Ø6.40": Decimal("0.17"),
        "cylindricity": Decimal("0.04"),
        "surface profile": Decimal("0.04"),
        "flatness": Decimal("0.03"),
        "perpendicularity": Decimal("0.01"),
    }


def test_counts_at_the_tolerance_in_use_match_the_table():
    groups = ts.load_groups(CSV)
    with CSV.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for g in groups:
        expected = sum(r["within_tolerance"] == "yes" for r in rows if ts.group_name(r) == g.name)
        assert g.passing(g.tolerance) == expected
    assert sum(len(g.required) for g in groups) == len(rows) == 62


def test_every_check_passes_at_the_smallest_tolerance_and_not_below():
    for g in ts.load_groups(CSV):
        assert g.passing(g.smallest) == len(g.required)
        assert g.passing(g.smallest - Decimal("0.01")) < len(g.required)


def test_symmetric_band_uses_the_largest_absolute_deviation():
    row = _row(tol_minus_mm="-0.10", dev_mm="-0.15 / +0.02")
    assert ts.required_tolerance(row) == (Decimal("0.15"), Decimal("0.10"), True)


@pytest.mark.parametrize("changes", [
    {"tol_minus_mm": "-0.05"},
    {"dev_mm": "-0.01"},
    {"dev_mm": ""},
])
def test_unsupported_rows_are_rejected(changes):
    with pytest.raises(ValueError):
        ts.required_tolerance(_row(**changes))


def test_mixed_tolerances_in_a_group_are_rejected(tmp_path):
    path = _write(tmp_path, [_row(), _row(row="2", tol_plus_mm="+0.20")])
    with pytest.raises(ValueError, match="different tolerances"):
        ts.load_groups(path)


def test_empty_table_returns_an_error(tmp_path, capsys):
    assert ts.main([str(_write(tmp_path, []))]) == 1
    assert "no checks" in capsys.readouterr().err


def test_custom_tolerances(capsys):
    assert ts.main([str(CSV), "-t", "0.10", "0.23"]) == 0
    last = capsys.readouterr().out.splitlines()[-1]
    assert last.split() == ["all", "checks", "40/62", "62/62"]


@pytest.mark.parametrize("value", ["0", "-0.1", "abc", "nan"])
def test_invalid_tolerance_argument(value):
    with pytest.raises(SystemExit):
        ts.main([str(CSV), f"-t={value}"])
