"""Compare the position deviation of each cylinder across the datum systems.

Reads the CSV written by gom_tolerance_table.py, prints the position
deviation of every fitted cylinder in each of the three datum systems and,
optionally, draws a grouped bar chart with the position tolerance as a
reference line.

Usage:
    python tools/plot_position_by_datum.py results/tolerance-table.csv
    python tools/plot_position_by_datum.py results/tolerance-table.csv -o images/position-by-datum.png
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

GROUP_RE = re.compile(r"^cylinder (?P<index>\d+) \(nominal Ø(?P<nominal>[\d.]+) mm\)$")

# Categorical colors in fixed order, one per datum system.
SERIES_COLORS = ["#257de0", "#f47230", "#00b894"]


@dataclass
class PositionTable:
    cylinders: list[str]
    datums: list[str]
    deviation: dict[tuple[str, str], Decimal]
    tolerance: Decimal

    def value(self, cylinder: str, datum: str) -> Decimal:
        return self.deviation[(cylinder, datum)]

    def within_count(self, datum: str) -> int:
        return sum(self.value(c, datum) <= self.tolerance for c in self.cylinders)


def cylinder_label(group: str) -> str:
    """Short label such as 'cyl 7, Ø6.40' for a group name of the CSV."""
    m = GROUP_RE.match(group)
    if not m:
        raise ValueError(f"not a cylinder group: {group!r}")
    return f"cyl {m.group('index')}, Ø{m.group('nominal')}"


def load_position_table(csv_path: Path) -> PositionTable:
    cylinders: list[str] = []
    datums: list[str] = []
    deviation: dict[tuple[str, str], Decimal] = {}
    tolerances: set[Decimal] = set()
    with csv_path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["property"] != "position":
                continue
            group, datum = row["group"], row["datum"]
            if group not in cylinders:
                cylinders.append(group)
            if datum not in datums:
                datums.append(datum)
            if (group, datum) in deviation:
                raise ValueError(f"duplicate position check for {group} in {datum}")
            deviation[(group, datum)] = Decimal(row["dev_mm"])
            tolerances.add(Decimal(row["tol_plus_mm"]))
    if not deviation:
        raise ValueError(f"no position checks in {csv_path}")
    if len(tolerances) != 1:
        raise ValueError(f"position tolerance is not unique: {sorted(tolerances)}")
    datums.sort()
    missing = [(c, d) for c in cylinders for d in datums if (c, d) not in deviation]
    if missing:
        raise ValueError(f"missing position checks: {missing}")
    return PositionTable(cylinders, datums, deviation, tolerances.pop())


def format_table(table: PositionTable) -> str:
    width = 16
    header = f"{'cylinder':<14}" + "".join(f"{'datum ' + chr(65 + i):>{width}}" for i in range(len(table.datums)))
    lines = [f"position deviation in mm (tolerance {table.tolerance:.2f} mm, * = outside)", ""]
    for i, d in enumerate(table.datums):
        lines.append(f"  datum {chr(65 + i)}: {d.replace('|', ', ')}")
    lines += ["", header]
    for c in table.cylinders:
        cells = ""
        for d in table.datums:
            v = table.value(c, d)
            mark = "*" if v > table.tolerance else " "
            cells += f"{f'{v:.2f}{mark}':>{width}}"
        lines.append(f"{cylinder_label(c):<14}{cells}")
    counts = "".join(
        f"{f'{table.within_count(d)} of {len(table.cylinders)}':>{width}}" for d in table.datums
    )
    lines.append(f"{'within':<14}{counts}")
    return "\n".join(lines)


def plot(table: PositionTable, output: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ink, muted, grid = "#1f1f1f", "#6b6b6b", "#e4e4e4"
    n_datums = len(table.datums)
    bar_w = 0.8 / n_datums
    fig, ax = plt.subplots(figsize=(10, 4.6), dpi=150)

    for j, datum in enumerate(table.datums):
        xs = [i + (j - (n_datums - 1) / 2) * bar_w for i in range(len(table.cylinders))]
        ys = [float(table.value(c, datum)) for c in table.cylinders]
        ax.bar(
            xs, ys, width=bar_w, color=SERIES_COLORS[j % len(SERIES_COLORS)],
            edgecolor="white", linewidth=1.5, zorder=3,
            label=f"{datum.replace('|', ', ')}  ({table.within_count(datum)} of {len(table.cylinders)} within)",
        )

    tol = float(table.tolerance)
    ax.axhline(tol, color=ink, linestyle=(0, (4, 3)), linewidth=1.2, zorder=4)
    ax.text(len(table.cylinders) - 0.5, tol + 0.004, f"tolerance Ø{tol:.2f} mm",
            ha="right", va="bottom", color=ink, fontsize=9)

    ax.set_xticks(range(len(table.cylinders)))
    ax.set_xticklabels([cylinder_label(c) for c in table.cylinders], fontsize=9, color=ink)
    ax.set_ylabel("position deviation (mm)", color=muted)
    ax.set_ylim(0, max(float(v) for v in table.deviation.values()) * 1.15)
    ax.yaxis.grid(True, color=grid, linewidth=0.8, zorder=0)
    ax.tick_params(axis="y", colors=muted, labelsize=9)
    ax.tick_params(axis="x", length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(muted)
    ax.set_title("Position of the fitted cylinders in each datum system",
                 loc="left", color=ink, fontsize=12)
    legend = ax.legend(title="datum system", frameon=False, fontsize=9,
                       title_fontsize=9, loc="upper left")
    legend._legend_box.align = "left"

    output.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(output, metadata={"Software": None})
    plt.close(fig)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("csv", type=Path, help="CSV written by gom_tolerance_table.py")
    parser.add_argument("-o", "--output", type=Path, help="PNG file to write")
    args = parser.parse_args(argv)

    try:
        table = load_position_table(args.csv)
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(format_table(table))
    if args.output:
        plot(table, args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
