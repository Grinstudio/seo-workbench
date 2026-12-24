"""Snapshot folders and file formats.

A snapshot is ``<data>/<site key>/<YYYY-MM-DD>/`` holding the raw pulls (CSV, JSON, JSONL)
and the reports computed from them.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import logging
from collections.abc import Iterable
from pathlib import Path

from .errors import WorkbenchError

log = logging.getLogger(__name__)

DATE_GLOB = "20??-??-??"
# Columns that stay strings; every other CSV column is read as a float (empty -> None).
TEXT_COLUMNS = frozenset(
    {"key", "query", "page", "country", "device", "appearance", "searchAppearance", "date"}
)


def snapshot_dates(site_dir: Path) -> list[str]:
    return sorted(p.name for p in site_dir.glob(DATE_GLOB) if p.is_dir())


def snapshot_dir(
    data_root: Path,
    site_key: str,
    date: str | None = None,
    *,
    create: bool = False,
    need: str | None = None,
) -> Path:
    """Return a snapshot folder.

    ``create`` makes today's (or ``date``'s) folder. Otherwise ``date`` picks one folder and
    no date picks the newest folder that contains ``need``: a crawl-only day must not hide the
    GSC files of the day before. Skipping a newer folder is logged.
    """
    site_dir = Path(data_root) / site_key
    if create:
        path = site_dir / (date or dt.date.today().isoformat())
        path.mkdir(parents=True, exist_ok=True)
        return path
    if date is not None:
        path = site_dir / date
        if not path.is_dir():
            raise WorkbenchError(f"no snapshot {path}")
        return path
    dates = snapshot_dates(site_dir)
    if not dates:
        raise WorkbenchError(f"no snapshot for {site_key} under {data_root}")
    usable = [d for d in dates if need is None or (site_dir / d / need).exists()]
    if not usable:
        raise WorkbenchError(f"no snapshot of {site_key} has {need}")
    if usable[-1] != dates[-1]:
        log.warning("note: newest folder %s has no %s; using %s", dates[-1], need, usable[-1])
    return site_dir / usable[-1]


def previous_snapshot_dir(current: Path) -> Path | None:
    """The newest snapshot of the same site that is older than ``current``."""
    older = [d for d in snapshot_dates(current.parent) if d < current.name]
    return current.parent / older[-1] if older else None


def write_csv(path: Path, rows: Iterable[dict], fields: list[str]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _parse_cell(column: str, value: str | None):
    if column in TEXT_COLUMNS:
        return value
    if value in ("", None):
        return None
    try:
        return float(value)
    except ValueError:
        return value


def read_csv(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as handle:
        return [
            {column: _parse_cell(column, value) for column, value in row.items()}
            for row in csv.DictReader(handle)
        ]


def write_json(path: Path, obj: object) -> None:
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def read_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def require(path: Path, hint: str) -> Path:
    """Fail with a hint on how to produce a missing input file."""
    if not path.exists():
        raise WorkbenchError(f"missing {path.name} in {path.parent}; {hint}")
    return path
