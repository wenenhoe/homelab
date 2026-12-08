"""How a run reads on the terminal: progress grouped under the commit or pull request it concerns, each check with its time, and a summary table.

The progress messages that `replay` and `land` send are one line of text each; this module only decides how they look. Colour is used when the
stream is a terminal and `NO_COLOR` is unset, so a pipe or a log file receives the same words without escape codes.
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable, Sequence
from typing import TextIO

RESET, BOLD, DIM, RED, GREEN, YELLOW, CYAN = "\x1b[0m", "\x1b[1m", "\x1b[2m", "\x1b[31m", "\x1b[32m", "\x1b[33m", "\x1b[36m"

OK, FAILED, SKIPPED, NOTE = "✓", "✗", "-", "•"

SUBJECT = re.compile(r"^((?:commit|pull request) \S+|#\d+): (.*)$")
RUNNING = re.compile(r"^running `(.+?)`(?: (on the pull request's last commit))?$")
SKIPPED_CHECK = re.compile(r"^`(.+?)` skipped, (.*)$")
REMEMBERED_CHECK = re.compile(r"^`(.+?)` remembered, (.*)$")
FULL_SHA = re.compile(r"\b([0-9a-f]{10})[0-9a-f]{30}\b")
COMMAND_PREFIXES = ("uv run python -m ", "uv run ")


def styled(stream: TextIO) -> bool:
    """Whether `stream` takes colour: a terminal that is not `dumb`, with `NO_COLOR` unset."""
    return stream.isatty() and os.environ.get("TERM") != "dumb" and "NO_COLOR" not in os.environ


def duration(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes}m{rest:02d}s"


def short_command(command: str) -> str:
    """A command as a person reads it: no `uv run`, and a commit written out in full cut to ten characters."""
    for prefix in COMMAND_PREFIXES:
        if command.startswith(prefix):
            command = command.removeprefix(prefix)
            break
    return FULL_SHA.sub(r"\1", command)


class Console:
    """Writes progress to `stream`. A check that is running is written when it ends, with its time and whether it passed."""

    def __init__(self, stream: TextIO, clock: Callable[[], float] = time.monotonic) -> None:
        self._stream = stream
        self._clock = clock
        self._colour = styled(stream)
        self._started = clock()
        self._subject = ""
        self._pending: tuple[str, float] | None = None

    @property
    def colour(self) -> bool:
        """Whether this console paints, so a caller can add marks only where colour tells them apart."""
        return self._colour

    def paint(self, text: str, *codes: str) -> str:
        return f"{''.join(codes)}{text}{RESET}" if self._colour else text

    def _write(self, line: str = "") -> None:
        self._stream.write(line + "\n")
        self._stream.flush()

    def _row(self, mark: str, colour: str, text: str, note: str = "") -> None:
        self._write(f"  {self.paint(mark, colour)} {text}" + (f"  {self.paint(note, DIM)}" if note else ""))

    def _finish(self, mark: str, colour: str) -> None:
        if self._pending is not None:
            text, began = self._pending
            self._pending = None
            self._row(mark, colour, text, duration(self._clock() - began))

    def say(self, message: str) -> None:
        """Take one progress message. A job that reports itself not run replaces its own running line, as it did not pass."""
        if not SUBJECT.sub(r"\2", message).startswith("not run: "):
            self._finish(OK, GREEN)
        else:
            self._pending = None
        match = SUBJECT.match(message)
        if match is None:
            self._subject = ""
            self._write(self.paint(message, BOLD))
            return
        subject, text = match.groups()
        if subject != self._subject:
            self._subject = subject
            self._write()
            self._write(self.paint(subject, BOLD, CYAN))
        if running := RUNNING.match(text):
            command, where = running.groups()
            self._pending = (short_command(command) + (f"  {self.paint(f'({where})', DIM)}" if where else ""), self._clock())
        elif skipped := SKIPPED_CHECK.match(text):
            self._row(SKIPPED, YELLOW, short_command(skipped.group(1)), skipped.group(2))
        elif remembered := REMEMBERED_CHECK.match(text):
            self._row(OK, GREEN, short_command(remembered.group(1)), "remembered: " + remembered.group(2))
        elif text.startswith("not run: "):
            self._row("!", YELLOW, text.removeprefix("not run: "), "not run")
        else:
            self._row(NOTE, DIM, text)

    def fail(self) -> None:
        """The run stopped on an error: the check that was running is the one that failed."""
        self._finish(FAILED, RED)

    def say_done(self, message: str) -> None:
        """A closing line after the last progress message."""
        self._finish(OK, GREEN)
        self._subject = ""
        self._write()
        self._write(self.paint(message, DIM))

    def elapsed(self) -> str:
        return duration(self._clock() - self._started)

    def table(self, rows: Sequence[tuple[str, str, str]]) -> list[str]:
        """Rows of (id, what happened, subject) as lines; padded and coloured only on a terminal, so a log keeps the words in one order."""
        if not self._colour:
            return [f"{first}  {second}  {third}" for first, second, third in rows]
        width = [max(len(row[column]) for row in rows) for column in (0, 1)] if rows else [0, 0]
        return [f"{self.paint(OK, GREEN)} {self.paint(first, BOLD)}  {second:<{width[1]}}  {self.paint(third, DIM)}" for first, second, third in rows]
