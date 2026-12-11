import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import plot_position_by_datum as pp  # noqa: E402

CSV = ROOT / "results" / "tolerance-table.csv"
HEADER = (
    "row,group,property,datum,nominal_mm,actual_mm,tol_minus_mm,tol_plus_mm,"
    "dev_mm,out_reported_mm,within_tolerance,excess_mm\n"
)


def _write(tmp_path, rows):
    path = tmp_path / "table.csv"
    path.write_text(HEADER + "".join(r + "\n" for r in rows), encoding="utf-8")
    return path


def test_published_table_shape():
    t = pp.load_position_table(CSV)
    assert len(t.cylinders) == 8
    assert t.datums == [
        "Plane 1|Plane 2|Plane 3",
        "Plane 1|Plane 6|Plane 7",
        "Plane 8|Cylinder 1|Cylinder 2",
    ]
    assert t.tolerance == Decimal("0.10")


def test_published_counts_match_tolerance_column():
    t = pp.load_position_table(CSV)
    assert [t.within_count(d) for d in t.datums] == [1, 6, 3]


def test_value_lookup_does_not_depend_on_row_order():
    t = pp.load_position_table(CSV)
    cyl6 = "cylinder 6 (nominal Ø4.80 mm)"
    assert t.value(cyl6, "Plane 1|Plane 6|Plane 7") == Decimal("0.06")
    assert t.value(cyl6, "Plane 8|Cylinder 1|Cylinder 2") == Decimal("0.13")
    assert t.value("cylinder 7 (nominal Ø6.40 mm)", "Plane 1|Plane 2|Plane 3") == Decimal("0.23")


def test_value_on_the_limit_counts_as_within(tmp_path):
    path = _write(tmp_path, [
        "1,cylinder 1 (nominal Ø4.80 mm),position,A,+0.00,+0.10,+0.00,+0.10,+0.10,+0.00,yes,0.00",
    ])
    assert pp.load_position_table(path).within_count("A") == 1


def test_other_properties_are_ignored(tmp_path):
    path = _write(tmp_path, [
        "1,plane,flatness,,+0.00,+0.01,+0.00,+0.10,+0.01,,yes,0.00",
        "2,cylinder 1 (nominal Ø4.80 mm),position,A,+0.00,+0.05,+0.00,+0.10,+0.05,,yes,0.00",
    ])
    t = pp.load_position_table(path)
    assert t.cylinders == ["cylinder 1 (nominal Ø4.80 mm)"]


def test_missing_check_is_reported(tmp_path):
    path = _write(tmp_path, [
        "1,cylinder 1 (nominal Ø4.80 mm),position,A,+0.00,+0.05,+0.00,+0.10,+0.05,,yes,0.00",
        "2,cylinder 1 (nominal Ø4.80 mm),position,B,+0.00,+0.05,+0.00,+0.10,+0.05,,yes,0.00",
        "3,cylinder 2 (nominal Ø4.80 mm),position,A,+0.00,+0.05,+0.00,+0.10,+0.05,,yes,0.00",
    ])
    with pytest.raises(ValueError, match="missing"):
        pp.load_position_table(path)


def test_table_without_position_checks_is_rejected(tmp_path):
    path = _write(tmp_path, ["1,plane,flatness,,+0.00,+0.01,+0.00,+0.10,+0.01,,yes,0.00"])
    with pytest.raises(ValueError, match="no position"):
        pp.load_position_table(path)


def test_cylinder_label():
    assert pp.cylinder_label("cylinder 7 (nominal Ø6.40 mm)") == "cyl 7, Ø6.40"
    with pytest.raises(ValueError):
        pp.cylinder_label("plane")


def test_text_table_marks_values_outside(capsys):
    assert pp.main([str(CSV)]) == 0
    out = capsys.readouterr().out
    assert "cyl 7, Ø6.40             0.23*           0.12*           0.04" in out
    assert "1 of 8          6 of 8          3 of 8" in out


def test_plot_writes_png(tmp_path):
    pytest.importorskip("matplotlib")
    target = tmp_path / "chart.png"
    assert pp.main([str(CSV), "-o", str(target)]) == 0
    assert target.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
