"""tokest: estimate token counts across a documentation tree."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

from heuristics import TokenEstimate, available, count_words, get_heuristic

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "dist", "build"}
MAX_BYTES = 2 * 1024 * 1024


@dataclass
class Report:
    """Aggregated estimates for one scan."""

    model: str
    files: list[TokenEstimate]

    @property
    def total_tokens(self) -> int:
        return sum(item.tokens for item in self.files)

    def by_extension(self) -> dict[str, int]:
        """Token totals keyed by suffix, largest bucket first."""
        totals: dict[str, int] = {}
        for item in self.files:
            suffix = Path(item.path).suffix or "<none>"
            totals[suffix] = totals.get(suffix, 0) + item.tokens
        return dict(sorted(totals.items(), key=lambda pair: pair[1], reverse=True))

    def to_dict(self) -> dict:
        return {
            "model": self.model,
            "total_tokens": self.total_tokens,
            "files": [
                {
                    "path": item.path,
                    "characters": item.characters,
                    "words": item.words,
                    "tokens": item.tokens,
                    "heuristic": item.heuristic,
                }
                for item in self.files
            ],
        }


def iter_files(targets: list[str]):
    """Yield candidate files, skipping noise directories."""
    for target in targets:
        path = Path(target)
        if path.is_file():
            yield path
        elif path.is_dir():
            for child in sorted(path.rglob("*")):
                if child.is_file() and not SKIP_DIRS.intersection(child.parts):
                    yield child


def read_text(path: Path) -> str | None:
    """Read a text file, returning None for binaries and oversized files."""
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data:
        return None
    return data.decode("utf-8", errors="replace")


def estimate_file(path: Path, model: str, root: Path | None) -> TokenEstimate | None:
    text = read_text(path)
    if text is None:
        return None
    heuristic = get_heuristic(model)
    label = str(path.relative_to(root)) if root is not None else str(path)
    return TokenEstimate(label, len(text), count_words(text), heuristic(text), heuristic.name)


def build_report(targets: list[str], model: str) -> Report:
    """Scan every target and return estimates sorted by token count."""
    get_heuristic(model)
    estimates: list[TokenEstimate] = []
    for target in targets:
        root = Path(target) if Path(target).is_dir() else None
        for path in iter_files([target]):
            item = estimate_file(path, model, root)
            if item is not None:
                estimates.append(item)
    estimates.sort(key=lambda item: item.tokens, reverse=True)
    return Report(model, estimates)


def store(report: Report, db_path: Path) -> None:
    """Persist one run and its per-file totals in SQLite."""
    conn = sqlite3.connect(db_path)
    with conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS runs ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "model TEXT NOT NULL, "
            "total_tokens INTEGER NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS file_totals ("
            "run_id INTEGER NOT NULL, "
            "path TEXT NOT NULL, "
            "tokens INTEGER NOT NULL)"
        )
        cursor = conn.execute(
            "INSERT INTO runs (model, total_tokens) VALUES (?, ?)",
            (report.model, report.total_tokens),
        )
        run_id = cursor.lastrowid
        conn.executemany(
            "INSERT INTO file_totals (run_id, path, tokens) VALUES (?, ?, ?)",
            [(run_id, item.path, item.tokens) for item in report.files],
        )
    conn.close()


def render(report: Report, top: int = 0) -> str:
    """Render a plain-text report with an optional per-file limit."""
    lines = [
        f"model: {report.model}",
        f"files: {len(report.files)}",
        f"total tokens: {report.total_tokens}",
    ]
    shown = report.files[:top] if top else report.files
    for item in shown:
        lines.append(f"{item.tokens:>8}  {item.path}")
    for suffix, total in report.by_extension().items():
        lines.append(f"{total:>8}  {suffix}")
    return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="tokest",
        description="Estimate token counts for files and directories.",
    )
    parser.add_argument("paths", nargs="+", help="files or directories to scan")
    parser.add_argument("--model", default="heuristic-v1", choices=available())
    parser.add_argument("--top", type=int, default=0, help="show only the N largest files")
    parser.add_argument("--json", action="store_true", dest="as_json")
    parser.add_argument("--db", type=Path, default=None, help="SQLite file for run history")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.top < 0:
        print("--top must be zero or positive", file=sys.stderr)
        return 2
    report = build_report(args.paths, args.model)
    if args.db is not None:
        store(report, args.db)
    if args.as_json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(render(report, args.top))
    return 0 if report.files else 1


if __name__ == "__main__":
    raise SystemExit(main())
