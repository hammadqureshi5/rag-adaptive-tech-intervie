"""Shared command-line handling, input checks and CSV/LaTeX/JSON output."""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.settings import ROOT, Settings, load_settings

RESULTS = ROOT / "backend" / "eval" / "results"
SAMPLES = ROOT / "data" / "sample_eval"
SYNTHETIC_NOTE = "SYNTHETIC SAMPLE DATA: these numbers test the software and must not be reported."


class DataError(SystemExit):
    """Stops the script with a readable message instead of a traceback."""


def arguments(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--seed", type=int, default=None, help="default: the seed in settings.yaml")
    parser.add_argument("--out", type=Path, default=None, help="output folder")
    parser.add_argument("--bootstrap", type=int, default=2000, help="number of bootstrap resamples")
    return parser


def split_cell(cell: str) -> list[str]:
    return [part.strip() for part in cell.split("|") if part.strip()]


def read_csv(path: Path, required: list[str]) -> list[dict[str, str]]:
    if not path.exists():
        raise DataError(f"File not found: {path}")
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            missing = [c for c in required if c not in (reader.fieldnames or [])]
            rows = [{k: (v or "").strip() for k, v in row.items() if k} for row in reader]
    except UnicodeDecodeError:
        raise DataError(f"{path.name} must be saved as UTF-8.") from None
    if missing:
        raise DataError(f"{path.name} is missing column(s): {', '.join(missing)}")
    if not rows:
        raise DataError(f"{path.name} has no rows.")
    return rows


def number(row: dict[str, str], column: str, line: int, low: float, high: float) -> float:
    try:
        value = float(row[column])
    except ValueError:
        raise DataError(f"Row {line}: {column} is not a number ({row[column]!r}).") from None
    if not low <= value <= high:
        raise DataError(f"Row {line}: {column} = {value:g} is outside {low:g} to {high:g}.")
    return value


def is_synthetic(rows: list[dict[str, str]]) -> bool:
    """Sample files carry a `synthetic` column, so generated data can never pass as real."""
    return any(r.get("synthetic", "") not in ("", "0") for r in rows)


def _text(value: Any) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    return f"{value:.4f}" if isinstance(value, float) else str(value)


def _latex(value: Any, column: str) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "--"
    if isinstance(value, float):
        if column.startswith("p"):
            return "$<$0.001" if value < 0.001 else f"{value:.3f}"
        return f"{value:.3f}"
    text = str(value)
    for char, safe in (("\\", r"\textbackslash "), ("&", r"\&"), ("%", r"\%"), ("_", r"\_"), ("#", r"\#"), ("$", r"\$"),
                       ("{", r"\{"), ("}", r"\}"), ("<", r"$<$"), (">", r"$>$")):
        text = text.replace(char, safe) if char != "\\" else text.replace("\\", "")
    return text


@dataclass
class Results:
    """Collects tables and plots, then writes CSV, LaTeX and one summary.json for the UI."""
    script: str
    out: Path
    seed: int
    synthetic: bool = False
    notes: list[str] = field(default_factory=list)
    tables: list[dict] = field(default_factory=list)
    plots: list[dict] = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    def table(self, name: str, title: str, columns: list[str], rows: list[list], note: str = "") -> None:
        self.tables.append({"name": name, "title": title, "columns": columns, "rows": rows, "note": note})

    def plot(self, title: str, rows: list[dict], note: str = "") -> None:
        """rows: {label, value, low, high}"""
        self.plots.append({"title": title, "rows": rows, "note": note})

    def write(self) -> None:
        self.out.mkdir(parents=True, exist_ok=True)
        for t in self.tables:
            with (self.out / f"{t['name']}.csv").open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(t["columns"])
                writer.writerows([_text(v) for v in row] for row in t["rows"])
            caption = t["title"] + (". " + SYNTHETIC_NOTE if self.synthetic else "")
            lines = ["\\begin{table}[t]", "\\centering", f"\\caption{{{_latex(caption, '')}}}",
                     f"\\label{{tab:{t['name'].replace('_', '-')}}}",
                     "\\begin{tabular}{l" + "r" * (len(t["columns"]) - 1) + "}", "\\toprule",
                     " & ".join(_latex(c, "") for c in t["columns"]) + r" \\", "\\midrule"]
            lines += [" & ".join(_latex(v, c) for v, c in zip(row, t["columns"])) + r" \\" for row in t["rows"]]
            lines += ["\\bottomrule", "\\end{tabular}", "\\end{table}", ""]
            (self.out / f"{t['name']}.tex").write_text("\n".join(lines), "utf-8")
        summary = {"script": self.script, "seed": self.seed, "synthetic": self.synthetic, "notes": self.notes,
                   "created_at": datetime.now(timezone.utc).isoformat(), "tables": self.tables, "plots": self.plots,
                   "meta": self.meta}
        clean = json.loads(json.dumps(summary, default=float), parse_constant=lambda _: None)  # NaN -> null
        (self.out / "summary.json").write_text(json.dumps(clean, indent=1), "utf-8")
        self._print()

    def _print(self) -> None:
        if self.synthetic:
            print(f"\n*** {SYNTHETIC_NOTE} ***")
        for t in self.tables:
            cells = [[*map(str, t["columns"])], *([_text(v)[:46] for v in row] for row in t["rows"])]
            widths = [max(len(r[i]) for r in cells) for i in range(len(t["columns"]))]
            print(f"\n{t['title']}")
            for row in cells:
                print("  " + "  ".join(v.ljust(w) for v, w in zip(row, widths)).rstrip())
        for note in self.notes:
            print(f"\nNote: {note}")
        print(f"\nWrote {self.out}")


def start(script: str, args: argparse.Namespace) -> tuple[Settings, Results]:
    sys.stdout.reconfigure(encoding="utf-8")
    settings = load_settings()
    seed = settings.seed if args.seed is None else args.seed
    return settings, Results(script, args.out or RESULTS / script, seed)
