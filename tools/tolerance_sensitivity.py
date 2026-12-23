"""Find the smallest tolerance that would accept every check of the report.

Reads the CSV written by gom_tolerance_table.py, groups the checks by
property (position also by datum system, two-point size also by nominal
diameter) and prints, for each group, the smallest tolerance that all its
checks would meet and how many checks would pass at other tolerance values.

Usage:
    python tools/tolerance_sensitivity.py results/tolerance-table.csv
    python tools/tolerance_sensitivity.py results/tolerance-table.csv -t 0.05 0.10 0.20
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

NUM_RE = re.compile(r"[+-]\d+\.\d+")
DEFAULT_TOLERANCES = [Decimal(t) for t in ("0.05", "0.10", "0.15", "0.20", "0.25")]


@dataclass
class Group:
    name: str
    tolerance: Decimal
    symmetric: bool
    required: list[Decimal] = field(default_factory=list)

    @property
    def smallest(self) -> Decimal:
        """Smallest tolerance met by every check of the group."""
        return max(self.required)

    def passing(self, tolerance: Decimal) -> int:
        return sum(r <= tolerance for r in self.required)


def required_tolerance(row: dict[str, str]) -> tuple[Decimal, Decimal, bool]:
    """Return (required tolerance, tolerance in use, symmetric) for a CSV row.

    A band that starts at zero needs its upper limit at the largest deviation.
    A symmetric band needs its half width at the largest absolute deviation.
    """
    lower, upper = Decimal(row["tol_minus_mm"]), Decimal(row["tol_plus_mm"])
    deviations = [Decimal(v) for v in NUM_RE.findall(row["dev_mm"])]
    if not deviations:
        raise ValueError(f"row {row['row']}: no deviation")
    if lower == 0:
        if min(deviations) < 0:
            raise ValueError(f"row {row['row']}: negative deviation in a band that starts at zero")
        return max(deviations), upper, False
    if lower == -upper:
        return max(abs(d) for d in deviations), upper, True
    raise ValueError(f"row {row['row']}: band {lower}/{upper} is neither symmetric nor zero based")


def group_name(row: dict[str, str]) -> str:
    if row["property"] == "position":
        return f"position, {row['datum'].replace('|', ', ')}"
    if row["property"] == "two-point size":
        return f"two-point size, Ø{Decimal(row['nominal_mm']):.2f}"
    return row["property"]


def load_groups(csv_path: Path) -> list[Group]:
    groups: dict[str, Group] = {}
    with csv_path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            required, tolerance, symmetric = required_tolerance(row)
            name = group_name(row)
            group = groups.setdefault(name, Group(name, tolerance, symmetric))
            if (group.tolerance, group.symmetric) != (tolerance, symmetric):
                raise ValueError(f"{name}: checks with different tolerances")
            group.required.append(required)
    if not groups:
        raise ValueError(f"no checks in {csv_path}")
    return sorted(groups.values(), key=lambda g: (-g.smallest, g.name))


def format_report(groups: list[Group], tolerances: list[Decimal]) -> str:
    def shown(value: Decimal, symmetric: bool) -> str:
        return f"{'±' if symmetric else ''}{value:.2f}"

    width = max(len(g.name) for g in groups) + 2
    lines = [
        "smallest tolerance that accepts every check (mm)",
        "",
        f"{'group':<{width}}{'checks':>6}{'in use':>9}{'smallest':>10}",
    ]
    for g in groups:
        lines.append(
            f"{g.name:<{width}}{len(g.required):>6}"
            f"{shown(g.tolerance, g.symmetric):>9}{shown(g.smallest, g.symmetric):>10}"
        )
    lines += ["", "checks that pass at each tolerance (mm)", ""]
    lines.append(f"{'group':<{width}}" + "".join(f"{str(t):>9}" for t in tolerances))
    for g in groups:
        cells = "".join(f"{f'{g.passing(t)}/{len(g.required)}':>9}" for t in tolerances)
        lines.append(f"{g.name:<{width}}{cells}")
    total = sum(len(g.required) for g in groups)
    cells = "".join(f"{f'{sum(g.passing(t) for g in groups)}/{total}':>9}" for t in tolerances)
    lines.append(f"{'all checks':<{width}}{cells}")
    return "\n".join(lines)


def tolerance_argument(text: str) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from None
    if not value.is_finite() or value <= 0:
        raise argparse.ArgumentTypeError(f"tolerance must be positive: {text!r}")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("csv", type=Path, help="CSV written by gom_tolerance_table.py")
    parser.add_argument("-t", "--tolerances", type=tolerance_argument, nargs="+",
                        default=DEFAULT_TOLERANCES, metavar="MM",
                        help="tolerance values to try, in mm")
    args = parser.parse_args(argv)

    try:
        groups = load_groups(args.csv)
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(format_report(groups, args.tolerances))
    return 0


if __name__ == "__main__":
    sys.exit(main())
