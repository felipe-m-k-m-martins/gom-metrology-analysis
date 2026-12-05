import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import gom_tolerance_table as gt  # noqa: E402

REPORT = ROOT / "report" / "inspection-report.pdf"


def test_parse_position_row_with_out_value():
    line = "...  Plane 1|Plane 2|Plane 3   #Ø   +0.00   +0.12   +0.00   +0.10   +0.12   +0.02"
    c = gt.parse_line(line)
    assert c.prop_name == "position"
    assert c.datum == "Plane 1|Plane 2|Plane 3"
    assert c.dev == [Decimal("0.12")]
    assert c.out_reported == Decimal("0.02")
    assert not c.within
    assert c.excess == Decimal("0.02")


def test_parse_row_without_datum():
    c = gt.parse_line("...      [   +0.00   +0.01   +0.00   +0.10   +0.01")
    assert c.prop_name == "flatness"
    assert c.datum == ""
    assert c.out_reported is None
    assert c.within


def test_parse_size_row_with_range():
    line = "...    (I)   +4.80   +4.90 / +4.92   -0.10  +0.10   +0.10 / +0.12"
    c = gt.parse_line(line)
    assert c.prop_name == "two-point size"
    assert c.actual == [Decimal("4.90"), Decimal("4.92")]
    assert c.dev_min == Decimal("0.10")
    assert c.dev_max == Decimal("0.12")
    assert not c.within
    assert c.excess == Decimal("0.02")


def test_deviation_equal_to_limit_is_within():
    line = "...  Plane 8|Cylinder 1|Cylinder 2  #Ø  +0.00  +0.10  +0.00  +0.10  +0.10  +0.00"
    c = gt.parse_line(line)
    assert c.within
    assert c.excess == Decimal("0.00")


@pytest.mark.parametrize("line", [
    "",
    "Peça Metrologia",
    "E... Datum   Property   Nominal   Actual   Tol -   Tol +   Dev   Check   Out",
    "Prealignment          Length unit: mm",
])
def test_non_table_lines_are_ignored(line):
    assert gt.parse_line(line) is None


def test_groups_follow_size_rows():
    rows = [
        "...      [   +0.00   +0.01   +0.00   +0.10   +0.01",
        "...  Plane 1   &Ø   +0.00   +0.00   +0.00   +0.10   +0.00",
        "...    (I)   +6.40   +6.50 / +6.57   -0.10  +0.10   +0.10 / +0.17",
    ]
    checks = [gt.parse_line(r) for r in rows]
    gt.assign_groups(checks)
    assert checks[0].group == "plane"
    assert checks[1].group == checks[2].group == "cylinder 1 (nominal Ø6.40 mm)"


@pytest.fixture(scope="module")
def report_checks():
    pytest.importorskip("pypdf")
    return gt.extract_checks(REPORT)


def test_report_row_counts(report_checks):
    counts = {}
    for c in report_checks:
        counts[c.prop_name] = counts.get(c.prop_name, 0) + 1
    assert len(report_checks) == 62
    assert counts == {
        "flatness": 11,
        "surface profile": 3,
        "position": 24,
        "perpendicularity": 8,
        "cylindricity": 8,
        "two-point size": 8,
    }


def test_report_has_six_studs_and_two_tubes(report_checks):
    sizes = [c for c in report_checks if c.symbol == "(I)"]
    assert sum(c.nominal == Decimal("4.80") for c in sizes) == 6
    assert sum(c.nominal == Decimal("6.40") for c in sizes) == 2


def test_report_out_column_matches_computed_excess(report_checks):
    for c in report_checks:
        if c.out_reported is not None:
            assert c.out_reported == c.excess


def test_report_stud_positions_depend_on_datum(report_checks):
    studs = [c for c in report_checks
             if c.symbol == "#Ø" and "Ø4.80" in c.group]
    all_within = {d for d in {c.datum for c in studs}
                  if all(c.within for c in studs if c.datum == d)}
    assert all_within == {"Plane 1|Plane 6|Plane 7"}


def test_report_tube_positions_out_in_two_datum_systems(report_checks):
    tubes = [c for c in report_checks
             if c.symbol == "#Ø" and "Ø6.40" in c.group]
    failing = {c.datum for c in tubes if not c.within}
    assert len(failing) == 2


def test_csv_output(report_checks, tmp_path):
    out = tmp_path / "table.csv"
    gt.write_csv(report_checks, out)
    lines = out.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 63
    assert lines[0].startswith("row,group,property,datum")
