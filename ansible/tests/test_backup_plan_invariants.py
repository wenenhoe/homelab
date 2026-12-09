"""Invariants of ADR 0068 that no single role's tests would notice breaking.

Only `backup_plan` applies a backup default or decides that an app is backed up,
so no role, template or playbook reads an app's `backup` block or
`backup_defaults`; the Molecule stand-in that computes the plan from them, and the
bucket role's lock window, are the places that name `backup_defaults`.

Run via `uv run pytest ansible/tests/ -v`.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ANSIBLE_DIR = Path(__file__).resolve().parent.parent

# Code that runs a task or renders a template. Scenario data files are not here:
# they define the blocks and defaults, they don't consume the result.
CONSUMER_GLOBS = (
    "roles/*/tasks/**/*.yaml",
    "roles/*/handlers/**/*.yaml",
    "roles/*/defaults/**/*.yaml",
    "roles/*/templates/**/*.j2",
    "playbooks/*.yaml",
)

# Matched in the text: Jinja inside YAML and templates has no parser here that lists the variables a file reads.
# Reading an app's own `backup` block, in any of the ways Jinja offers, or the defaults it would fall back to.
BACKUP_BLOCK_READ = re.compile(r"\.backup\b|\[['\"]backup['\"]\]|selectattr\(['\"]backup|attribute=['\"]backup|\bbackup_defaults\b")
# The Molecule stand-in computes the plan from the defaults. seaweedfs_bucket reads `backup_defaults.retention_days` as the
# bucket's lock window, which belongs to no app and so is in no plan (ADR 0081).
BACKUP_DEFAULTS_ALLOWED = {"roles/molecule_helpers/tasks/resolve_backup_plan.yaml", "roles/seaweedfs_bucket/tasks/main.yaml"}


def _consumer_files() -> list[Path]:
    return sorted({path for pattern in CONSUMER_GLOBS for path in ANSIBLE_DIR.glob(pattern) if path.is_file()})


def _rel(path: Path) -> str:
    return path.relative_to(ANSIBLE_DIR).as_posix()


def test_the_scan_finds_the_files_it_is_meant_to_guard():
    assert len(_consumer_files()) > 50


def test_no_consumer_reads_an_apps_backup_block_or_the_defaults():
    offenders = []
    for path in _consumer_files():
        if _rel(path) in BACKUP_DEFAULTS_ALLOWED:
            continue
        for number, line in enumerate(path.read_text().splitlines(), 1):
            if not line.lstrip().startswith("#") and BACKUP_BLOCK_READ.search(line):
                offenders.append(f"{_rel(path)}:{number}")
    assert offenders == [], "read backup_plan instead"


@pytest.mark.parametrize(
    "line",
    [
        "{{ item.backup.volumes | default([]) }}",
        "{% if app.backup is defined %}",
        "{{ app['backup'] }}",
        "{{ apps | selectattr('backup') | list }}",
        "{{ apps | map(attribute='backup') | list }}",
        "{{ backup_defaults.cron }}",
    ],
)
def test_the_pattern_catches_each_way_of_reading_a_backup_block(line):
    assert BACKUP_BLOCK_READ.search(line)


@pytest.mark.parametrize("line", ['test: [ "CMD", "pgrep", "backup" ]', "{{ backup_plan | length }}", "{{ hostvars[h].backup_plan }}", "{{ backup_hosts }}"])
def test_the_pattern_leaves_the_plan_and_unrelated_words_alone(line):
    assert not BACKUP_BLOCK_READ.search(line)
