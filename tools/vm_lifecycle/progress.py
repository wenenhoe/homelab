"""Printing what the lifecycle logs while it runs."""

from __future__ import annotations

import logging


def show_progress(*logger_names: str) -> None:
    """Print each named logger's messages to stderr, stamped with the time. The package logs and adds no handler, so a caller chooses."""
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))
    for name in logger_names:
        logger = logging.getLogger(name)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
