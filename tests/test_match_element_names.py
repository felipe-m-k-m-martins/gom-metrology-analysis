import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import gom_tolerance_table as gt  # noqa: E402
import match_element_names as mn  # noqa: E402

REPORT = ROOT / "report" / "inspection-report.pdf"

POSITION_PAGE = """GOM Inspect 2019
12/19
Controle de Posição
-10
5
NONE
Cylinder 7
Nominal
Actual
Dev.
Check
#

Ø0.10|Plane 8|Cylinder 1|Cylinder 2
  0.16
#

Ø0.10|Plane 1|Plane 6|Plane 7
  0.04
X
Z
Y
Length unit: mm
"""

SIZE_PAGE = """GOM Inspect 2019
8/19
Cotas Lineares
NONE
Cylinder 3
Nominal
Actual
Dev.
Check
S
   +4.80
0.10
(LP)
-0.10
(LP)
   +4.92
 +0.12
   +4.90
 +0.10
X
"""


def test_parse_position_labels():
    labels = mn.parse_page(POSITION_PAGE, 12)
    assert [(l.element, l.prop, l.datum, l.dev) for l in labels] == [
        ("Cylinder 7", "position", "Plane 8|Cylinder 1|Cylinder 2", [Decimal("0.16")]),
        ("Cylinder 7", "position", "Plane 1|Plane 6|Plane 7", [Decimal("0.04")]),
    ]
    assert labels[0].title == "Controle de Posição"
    assert labels[0].tolerance == Decimal("0.10")


def test_parse_size_label_sorts_the_two_diameters():
    (label,) = mn.parse_page(SIZE_PAGE, 8)
    assert label.prop == "two-point size"
    assert label.datum == ""
    assert label.actual == [Decimal("4.90"), Decimal("4.92")]
    assert label.dev == [Decimal("0.10"), Decimal("0.12")]


def test_scale_numbers_before_the_labels_are_ignored():
    labels = mn.parse_page(POSITION_PAGE, 12)
    assert all(l.element == "Cylinder 7" for l in labels)
    assert len(labels) == 2


def test_page_without_labels():
    assert mn.parse_page("GOM Inspect 2019\n5/19\nMalha\nNONE\nX\nY\n", 5) == []


def _check(group, line):
    c = gt.parse_line(line)
    c.group = group
    return c


def test_match_needs_identical_checks():
    labels = mn.parse_page(POSITION_PAGE, 12)
    checks = [
        _check("cylinder 1 (nominal Ø4.80 mm)",
               "...  Plane 1|Plane 6|Plane 7  #Ø  +0.00  +0.04  +0.00  +0.10  +0.04"),
        _check("cylinder 1 (nominal Ø4.80 mm)",
               "...  Plane 8|Cylinder 1|Cylinder 2  #Ø  +0.00  +0.16  +0.00  +0.10  +0.16  +0.06"),
    ]
    assert mn.match_cylinders(labels, checks) == {"cylinder 1 (nominal Ø4.80 mm)": "Cylinder 7"}
    assert mn.compare_values(labels, checks) == []

    checks[0] = _check("cylinder 1 (nominal Ø4.80 mm)",
                       "...  Plane 1|Plane 6|Plane 7  #Ø  +0.00  +0.05  +0.00  +0.10  +0.05")
    with pytest.raises(ValueError, match="0 matching"):
        mn.match_cylinders(labels, checks)
    assert len(mn.compare_values(labels, checks)) == 2


def test_published_report():
    pytest.importorskip("pypdf")
    labels = mn.read_labels(REPORT)
    checks = gt.extract_checks(REPORT)
    assert len(labels) == len(checks) == 62
    assert mn.compare_values(labels, checks) == []
    mapping = mn.match_cylinders(labels, checks)
    assert [mapping[f"cylinder {i} (nominal Ø4.80 mm)"] for i in range(1, 7)] == [
        "Cylinder 8", "Cylinder 7", "Cylinder 6", "Cylinder 5", "Cylinder 4", "Cylinder 3",
    ]
    assert mapping["cylinder 7 (nominal Ø6.40 mm)"] == "Cylinder 2"
    assert mapping["cylinder 8 (nominal Ø6.40 mm)"] == "Cylinder 1"


def test_published_csv_is_up_to_date(tmp_path):
    pytest.importorskip("pypdf")
    target = tmp_path / "names.csv"
    assert mn.main([str(REPORT), "-o", str(target)]) == 0
    assert target.read_text(encoding="utf-8") == (ROOT / "results" / "element-names.csv").read_text(encoding="utf-8")
