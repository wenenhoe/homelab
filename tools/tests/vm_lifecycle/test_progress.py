from __future__ import annotations

import logging

import pytest
from vm_lifecycle.progress import show_progress


def test_each_named_logger_prints_info_messages_with_the_time(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    first, second = logging.getLogger("progress_a"), logging.getLogger("progress_b")
    for logger in (first, second):
        monkeypatch.setattr(logger, "handlers", [])
        monkeypatch.setattr(logger, "level", logging.NOTSET)

    show_progress("progress_a", "progress_b")
    first.info("creating vm-1")
    second.info("deleted vm-1")

    lines = capsys.readouterr().err.splitlines()
    assert [line.split("  ", 1)[1] for line in lines] == ["creating vm-1", "deleted vm-1"]
    assert all(len(line.split("  ", 1)[0]) == 8 for line in lines)
