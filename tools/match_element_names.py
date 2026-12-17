"""Match the cylinders of the tolerance table to their GOM Inspect names.

The summary table at the end of report/inspection-report.pdf cuts the element
names short ("..."), so gom_tolerance_table.py numbers the cylinders in table
order. Pages 8 to 17 of the report show the same checks as labels next to each
element, with the full name (for example "Cylinder 7"). This script reads those
labels, compares them with the summary table and finds which element name
belongs to each numbered cylinder of the table.

A table cylinder is matched to an element only when all of its checks
(position in every datum system, perpendicularity, cylindricity and two-point
size) have the same values, and only when that element is the single one that
fits. The script also checks that the labels and the summary table hold the
same set of values for every property and datum system.

Usage:
    python tools/match_element_names.py report/inspection-report.pdf
    python tools/match_element_names.py report/inspection-report.pdf -o results/element-names.csv
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gom_tolerance_table as gt  # noqa: E402

# Symbols printed on the element labels.
LABEL_PROPERTIES = {
    "S": "two-point size",
    "}": "cylindricity",
    "#": "position",
    "&": "perpendicularity",
    "[": "flatness",
    "~": "surface profile",
}

ELEMENT_RE = re.compile(r"^(?:Cylinder|Plane) \d+$")
PAGE_RE = re.compile(r"^\d+/\d+$")
SPEC_RE = re.compile(r"^Ø?(?P<tol>\d+\.\d+)(?:\|(?P<datum>.+))?$")
NUMBER_RE = re.compile(r"^[+-]?\d+\.\d+$")


@dataclass
class Label:
    page: int
    title: str
    element: str
    prop: str
    datum: str
    tolerance: Decimal
    actual: list[Decimal]
    dev: list[Decimal]


def _parse_size(element: str, tokens: list[str], page: int, title: str) -> Label:
    """Two-point size label: nominal, +tol, (LP), -tol, (LP), then actual/dev pairs."""
    numbers = [Decimal(t) for t in tokens if NUMBER_RE.match(t)]
    if len(numbers) != 7:
        raise ValueError(f"page {page}: unexpected size label for {element}: {tokens}")
    tol_plus = numbers[1]
    pairs = sorted(zip(numbers[3::2], numbers[4::2]))
    return Label(
        page=page, title=title, element=element, prop="two-point size", datum="",
        tolerance=tol_plus, actual=[a for a, _ in pairs], dev=[d for _, d in pairs],
    )


def _parse_simple(element: str, prop: str, tokens: list[str], page: int, title: str) -> Label:
    """Form, orientation or position label: tolerance spec, then one deviation."""
    if len(tokens) != 2:
        raise ValueError(f"page {page}: unexpected {prop} label for {element}: {tokens}")
    spec = SPEC_RE.match(tokens[0])
    if not spec or not NUMBER_RE.match(tokens[1]):
        raise ValueError(f"page {page}: unexpected {prop} label for {element}: {tokens}")
    value = Decimal(tokens[1])
    return Label(
        page=page, title=title, element=element, prop=prop,
        datum=spec.group("datum") or "", tolerance=Decimal(spec.group("tol")),
        actual=[value], dev=[value],
    )


def parse_page(text: str, page: int) -> list[Label]:
    """Read every element label of one report page."""
    lines = [line.strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    if len(lines) < 3 or not PAGE_RE.match(lines[1]):
        return []
    title = lines[2]
    if "NONE" not in lines:
        return []
    body = lines[lines.index("NONE") + 1:]

    labels: list[Label] = []
    element: str | None = None
    prop_symbol: str | None = None
    tokens: list[str] = []

    def close() -> None:
        nonlocal prop_symbol, tokens
        if element and prop_symbol:
            if prop_symbol == "S":
                labels.append(_parse_size(element, tokens, page, title))
            else:
                prop = LABEL_PROPERTIES[prop_symbol]
                labels.append(_parse_simple(element, prop, tokens, page, title))
        prop_symbol, tokens = None, []

    for line in body:
        if ELEMENT_RE.match(line):
            close()
            element = line
        elif line in LABEL_PROPERTIES and element:
            close()
            prop_symbol = line
        elif prop_symbol and (NUMBER_RE.match(line) or SPEC_RE.match(line) or line == "(LP)"):
            tokens.append(line)
        elif prop_symbol:
            close()
    close()
    return labels


def read_labels(pdf_path: Path) -> list[Label]:
    from pypdf import PdfReader

    reader = PdfReader(str(pdf_path))
    labels: list[Label] = []
    for number, page in enumerate(reader.pages, start=1):
        text = page.extract_text()
        if gt.TABLE_TITLE in text:
            continue
        labels.extend(parse_page(text, number))
    return labels


def _key(prop: str, datum: str, dev: list[Decimal]) -> tuple[str, str, tuple[Decimal, ...]]:
    return prop, datum, tuple(sorted(dev))


def compare_values(labels: list[Label], checks: list[gt.Check]) -> list[str]:
    """Differences between the label values and the table values, per property and datum."""
    from_labels = Counter(_key(l.prop, l.datum, l.dev) for l in labels)
    from_table = Counter(_key(c.prop_name, c.datum, c.dev) for c in checks)
    problems = []
    for key, count in sorted((from_table - from_labels).items()):
        problems.append(f"only in the table ({count}x): {key}")
    for key, count in sorted((from_labels - from_table).items()):
        problems.append(f"only on the labels ({count}x): {key}")
    return problems


def _signature(items) -> frozenset:
    return frozenset(Counter(items).items())


def match_cylinders(labels: list[Label], checks: list[gt.Check]) -> dict[str, str]:
    """Map each table cylinder group to the single element whose checks are identical."""
    by_element: dict[str, list] = defaultdict(list)
    for l in labels:
        if l.element.startswith("Cylinder"):
            by_element[l.element].append(_key(l.prop, l.datum, l.dev))
    by_group: dict[str, list] = defaultdict(list)
    for c in checks:
        if c.group.startswith("cylinder "):
            by_group[c.group].append(_key(c.prop_name, c.datum, c.dev))

    element_sigs = {e: _signature(keys) for e, keys in by_element.items()}
    mapping: dict[str, str] = {}
    for group, keys in by_group.items():
        sig = _signature(keys)
        candidates = [e for e, s in element_sigs.items() if s == sig]
        if len(candidates) != 1:
            raise ValueError(f"{group}: {len(candidates)} matching elements {candidates}")
        mapping[group] = candidates[0]
    used = Counter(mapping.values())
    repeated = [e for e, n in used.items() if n > 1]
    if repeated:
        raise ValueError(f"elements matched more than once: {repeated}")
    return mapping


def _group_index(group: str) -> int:
    return int(group.split()[1])


def format_report(labels: list[Label], checks: list[gt.Check],
                  mapping: dict[str, str], problems: list[str]) -> str:
    pages = sorted({l.page for l in labels})
    lines = [
        f"{len(labels)} checks read from the element labels (pages {pages[0]} to {pages[-1]})",
        f"{len(checks)} checks read from the tolerance table",
    ]
    if problems:
        lines.append("labels and table differ:")
        lines += [f"  {p}" for p in problems]
    else:
        lines.append("same values for every property and datum system")
    lines += ["", f"{'table cylinder':<32}element"]
    for group in sorted(mapping, key=_group_index):
        lines.append(f"{group:<32}{mapping[group]}")
    return "\n".join(lines)


def write_csv(mapping: dict[str, str], labels: list[Label], path: Path) -> None:
    pages: dict[str, set[int]] = defaultdict(set)
    for l in labels:
        pages[l.element].add(l.page)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["table_group", "element", "label_pages"])
        for group in sorted(mapping, key=_group_index):
            element = mapping[group]
            w.writerow([group, element, " ".join(str(p) for p in sorted(pages[element]))])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pdf", type=Path, help="GOM Inspect report (PDF)")
    parser.add_argument("-o", "--output", type=Path, help="CSV file to write")
    args = parser.parse_args(argv)

    try:
        labels = read_labels(args.pdf)
        checks = gt.extract_checks(args.pdf)
        if not labels or not checks:
            raise ValueError(f"no element labels or tolerance table found in {args.pdf}")
        problems = compare_values(labels, checks)
        mapping = match_cylinders(labels, checks)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(format_report(labels, checks, mapping, problems))
    if args.output:
        write_csv(mapping, labels, args.output)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
