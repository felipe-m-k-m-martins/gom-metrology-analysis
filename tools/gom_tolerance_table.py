"""Extract the tolerance summary table from the GOM Inspect report.

The last two pages of report/inspection-report.pdf hold the summary table
"Tolerâncias da Peça de Lego Real". This script reads that table, writes
every check to a CSV file and prints how many checks fall inside or outside
their tolerance, by property and by datum system.

Usage:
    python tools/gom_tolerance_table.py report/inspection-report.pdf
    python tools/gom_tolerance_table.py report/inspection-report.pdf -o results/tolerance-table.csv
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

TABLE_TITLE = "Tolerâncias da Peça"

# Symbols printed by the report font, matched against the titled pages of the
# report (flatness, profile, position, perpendicularity, cylindricity, size).
PROPERTIES = {
    "[": "flatness",
    "~": "surface profile",
    "#Ø": "position",
    "&Ø": "perpendicularity",
    "}Ø": "cylindricity",
    "(I)": "two-point size",
}

NUM = r"[+-]\d+\.\d+"
ROW_RE = re.compile(
    rf"^\s*\.\.\.\s+(?P<datum>.*?)\s*(?P<prop>\(I\)|#Ø|&Ø|}}Ø|\[|~)\s+"
    rf"(?P<nominal>{NUM})\s+"
    rf"(?P<actual>{NUM}(?:\s*/\s*{NUM})?)\s+"
    rf"(?P<tol_minus>{NUM})\s+(?P<tol_plus>{NUM})\s+"
    rf"(?P<dev>{NUM}(?:\s*/\s*{NUM})?)"
    rf"(?:\s+(?P<out>{NUM}))?\s*$"
)


def _values(text: str) -> list[Decimal]:
    return [Decimal(v) for v in re.findall(NUM, text)]


@dataclass
class Check:
    datum: str
    symbol: str
    nominal: Decimal
    actual: list[Decimal]
    tol_minus: Decimal
    tol_plus: Decimal
    dev: list[Decimal]
    out_reported: Decimal | None
    group: str = field(default="")

    @property
    def prop_name(self) -> str:
        return PROPERTIES[self.symbol]

    @property
    def dev_min(self) -> Decimal:
        return min(self.dev)

    @property
    def dev_max(self) -> Decimal:
        return max(self.dev)

    @property
    def within(self) -> bool:
        """True when every deviation lies inside [tol_minus, tol_plus]."""
        return self.tol_minus <= self.dev_min and self.dev_max <= self.tol_plus

    @property
    def excess(self) -> Decimal:
        """Largest amount by which a deviation leaves the tolerance band."""
        above = self.dev_max - self.tol_plus
        below = self.tol_minus - self.dev_min
        return max(above, below, Decimal("0.00"))


def parse_line(line: str) -> Check | None:
    """Parse one table row. Returns None for lines that are not table rows."""
    m = ROW_RE.match(line)
    if not m:
        return None
    out = m.group("out")
    return Check(
        datum=" ".join(m.group("datum").split()),
        symbol=m.group("prop"),
        nominal=Decimal(m.group("nominal")),
        actual=_values(m.group("actual")),
        tol_minus=Decimal(m.group("tol_minus")),
        tol_plus=Decimal(m.group("tol_plus")),
        dev=_values(m.group("dev")),
        out_reported=Decimal(out) if out else None,
    )


def assign_groups(checks: list[Check]) -> None:
    """Label the checks that belong to the same fitted cylinder.

    In the table each cylinder appears as a block of position,
    perpendicularity and cylindricity rows closed by its two-point size row.
    The element names are truncated in the report, so blocks are numbered in
    table order and named after the nominal diameter. Rows outside a block
    (the flatness and surface profile checks) keep the plane label.
    """
    block: list[Check] = []
    index = 0
    cylinder_symbols = {"#Ø", "&Ø", "}Ø", "(I)"}
    for check in checks:
        if check.symbol in cylinder_symbols:
            block.append(check)
            if check.symbol == "(I)":
                index += 1
                label = f"cylinder {index} (nominal Ø{check.nominal} mm)"
                for c in block:
                    c.group = label
                block = []
        else:
            check.group = "plane"
    for c in block:
        c.group = "cylinder (incomplete block)"


def read_pdf_lines(pdf_path: Path) -> list[str]:
    from pypdf import PdfReader

    reader = PdfReader(str(pdf_path))
    lines: list[str] = []
    for page in reader.pages:
        text = page.extract_text(extraction_mode="layout")
        if TABLE_TITLE in text:
            lines.extend(text.splitlines())
    return lines


def extract_checks(pdf_path: Path) -> list[Check]:
    checks = [c for c in map(parse_line, read_pdf_lines(pdf_path)) if c]
    assign_groups(checks)
    return checks


def _fmt(values: list[Decimal]) -> str:
    return " / ".join(f"{v:+.2f}" for v in values)


def write_csv(checks: list[Check], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "row", "group", "property", "datum", "nominal_mm", "actual_mm",
            "tol_minus_mm", "tol_plus_mm", "dev_mm", "out_reported_mm",
            "within_tolerance", "excess_mm",
        ])
        for i, c in enumerate(checks, start=1):
            w.writerow([
                i, c.group, c.prop_name, c.datum, f"{c.nominal:+.2f}",
                _fmt(c.actual), f"{c.tol_minus:+.2f}", f"{c.tol_plus:+.2f}",
                _fmt(c.dev),
                "" if c.out_reported is None else f"{c.out_reported:+.2f}",
                "yes" if c.within else "no", f"{c.excess:.2f}",
            ])


def summarize(checks: list[Check]) -> str:
    lines = [f"{len(checks)} checks read from the tolerance table", ""]

    by_prop: dict[str, list[Check]] = defaultdict(list)
    for c in checks:
        by_prop[c.prop_name].append(c)
    lines.append(f"{'property':<18}{'checks':>7}{'within':>8}{'outside':>9}{'max excess':>12}")
    for name in PROPERTIES.values():
        group = by_prop.get(name, [])
        if not group:
            continue
        inside = sum(c.within for c in group)
        worst = max(c.excess for c in group)
        lines.append(f"{name:<18}{len(group):>7}{inside:>8}{len(group) - inside:>9}{worst:>12.2f}")

    lines.append("")
    lines.append("position checks by datum system:")
    by_datum: dict[str, list[Check]] = defaultdict(list)
    for c in by_prop.get("position", []):
        by_datum[c.datum].append(c)
    for datum, group in sorted(by_datum.items()):
        inside = sum(c.within for c in group)
        lines.append(f"  {datum:<32} {inside} of {len(group)} within tolerance")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pdf", type=Path, help="GOM Inspect report (PDF)")
    parser.add_argument("-o", "--output", type=Path, help="CSV file to write")
    args = parser.parse_args(argv)

    checks = extract_checks(args.pdf)
    if not checks:
        print(f"no tolerance table found in {args.pdf}", file=sys.stderr)
        return 1
    if args.output:
        write_csv(checks, args.output)
    print(summarize(checks))
    return 0


if __name__ == "__main__":
    sys.exit(main())
