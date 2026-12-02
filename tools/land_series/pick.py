"""Choose the series files to land when the command line names none: the ones in the drop directory."""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from land_series.manifest import SeriesError
from land_series.settings import SERIES_SUFFIX, drop_dir, series_in

Ask = Callable[[str], str]


def choose(repo: Path, directory: Path | None, ask: Ask = input, interactive: bool | None = None) -> list[Path]:
    """The one series file in the directory, or those picked from several; with several and no terminal to ask on, an error that lists them."""
    directory = directory.expanduser() if directory else drop_dir(repo)
    if directory is None:
        raise SeriesError("name the series file, or set the directory they are downloaded to once with `git config --local land-series.dir <directory>`")
    if not directory.is_dir():
        raise SeriesError(f"{directory} is not a directory")
    found = series_in(directory)
    if not found:
        raise SeriesError(f"no {SERIES_SUFFIX} file in {directory}")
    if len(found) == 1:
        print(f"using {found[0]}", file=sys.stderr)
        return found
    if not (sys.stdin.isatty() if interactive is None else interactive):
        raise SeriesError(f"several series files in {directory}; name them: " + ", ".join(path.name for path in found))
    return _pick(found, ask)


def _pick(found: Sequence[Path], ask: Ask) -> list[Path]:
    for number, path in enumerate(found, 1):
        print(f"{number:>3}  {path.name}", file=sys.stderr)
    while True:
        answer = ask("series to land (numbers separated by commas, or 'all'): ").strip().lower()
        if answer == "all":
            return list(found)
        try:
            numbers = [int(part) for part in answer.split(",") if part.strip()]
        except ValueError:
            numbers = []
        if numbers and all(1 <= number <= len(found) for number in numbers) and len(set(numbers)) == len(numbers):
            return [found[number - 1] for number in numbers]
        print("not a list of the numbers above", file=sys.stderr)
