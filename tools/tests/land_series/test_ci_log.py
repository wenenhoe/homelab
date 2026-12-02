"""The excerpt of a failed job's log, over trimmed logs of real failed runs kept in `ci_logs/`.

Each file ends with the lines every job ends with (the runner removing credentials), which are what a plain tail of the log shows.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from land_series.ci_log import MAX_LINES, MAX_WIDTH, excerpt

LOGS = Path(__file__).parent / "ci_logs"


def read(name: str) -> str:
    return (LOGS / name).read_text()


@pytest.mark.parametrize(
    ("name", "kept"),
    [
        pytest.param(
            "pytest.txt",
            [
                "FAILED tools/tests/ci/test_layout.py::TestLayout::test_every_package_under_tools_triggers_the_unit_tests[review_criteria]",
                "1 failed, 5826 passed",
            ],
            id="pytest-summary",
        ),
        pytest.param(
            "bats.txt",
            ["not ok 168 the update runs on the node", "# expected : 0", "# actual   : 5", "not ok 170 an update that ends with a status"],
            id="bats-not-ok-with-its-diagnostics",
        ),
        pytest.param(
            "pre_commit.txt",
            ["ruff check...............................................................Failed", "E501 Line too long (164 > 160)", "ruff format"],
            id="pre-commit-failed-hooks",
        ),
        pytest.param(
            "docker_build.txt",
            ["ERROR: process", "sha256sum -c SHA256SUMS", "ERROR: failed to build"],
            id="docker-build-step",
        ),
        pytest.param(
            "molecule.txt",
            ["secondary > verify: Executed: Failed", "| bind9 | secondary | 138 | FAILED |", "FAILED: bind9"],
            id="molecule-failed-action-and-role",
        ),
        pytest.param(
            "project_scope.txt",
            ["docs/explorations/README.md: outside the allowed_paths of PROJ-integration-records", "Failed: check_project_scope."],
            id="step-output-before-the-error",
        ),
        pytest.param("release_checksums.txt", ["coderabbit-cli (tools/coderabbit-review/Dockerfile): the pin is"], id="error-message-carries-the-cause"),
        pytest.param("compose_boot.txt", ["bluemap is unhealthy", "AccessDeniedException: /app/config/packs"], id="compose-boot-error"),
        pytest.param("doc_site.txt", ["error: /decisions/0072-detecting-scheduled-jobs-that-stop-running/revision-000/ at 360px"], id="doc-site-layout"),
    ],
)
def test_the_excerpt_holds_what_failed(name: str, kept: list[str]) -> None:
    shown = "\n".join(excerpt(read(name)))
    assert [fragment for fragment in kept if fragment not in shown] == []


@pytest.mark.parametrize("name", sorted(path.name for path in LOGS.glob("*.txt")))
def test_the_excerpt_leaves_out_the_runner_noise_and_stays_short(name: str) -> None:
    shown = excerpt(read(name))
    leaked = [line for line in shown if line.startswith(("[command]", "Post job cleanup", "Cleaning up orphan", "##[")) or "\x1b[" in line]
    assert (leaked, len(shown) <= MAX_LINES, max(map(len, shown)) <= MAX_WIDTH) == ([], True, True)


def test_a_run_view_log_with_job_and_step_columns_reads_like_an_api_log() -> None:
    api = "\n".join(
        f"2026-11-20T08:56:3{n}.0000000Z {line}" for n, line in enumerate(["ok 1 a", "not ok 2 b", "# why", "##[error]Process completed with exit code 1."])
    )
    columns = "\n".join(f"shell-tests\tRun the shell tests\t{line}" for line in api.splitlines())
    assert excerpt(columns) == excerpt(api) == ["not ok 2 b", "# why"]


def test_a_tab_inside_the_text_is_not_taken_for_the_runner_columns() -> None:
    stamp = "2026-11-20T08:56:30.0000000Z"
    log = "\n".join(f"{stamp} {line}" for line in ["##[group]Run x", "##[endgroup]", "a\tb\tc", "##[error]bad"])
    assert excerpt(log) == ["a\tb\tc", "bad"]


def test_a_log_of_no_known_shape_is_cut_to_the_output_of_the_failed_step() -> None:
    log = "\n".join(
        [
            "##[group]Run first",
            "setup output",
            "##[endgroup]",
            "first step output",
            "##[group]Run second",
            "env: x",
            "##[endgroup]",
            "why it broke",
            "##[error]exit 3",
        ]
    )
    assert excerpt(log) == ["why it broke", "exit 3"]


def test_a_failure_that_only_has_the_exit_code_says_that() -> None:
    log = "##[group]Run x\n##[endgroup]\nsome output\n##[error]Process completed with exit code 2."
    assert excerpt(log) == ["some output", "Process completed with exit code 2."]


def test_a_log_with_no_error_line_is_cut_to_its_last_lines() -> None:
    assert excerpt("\n".join(f"line {n}" for n in range(100))) == [f"line {n}" for n in range(80, 100)]


def test_an_empty_log_has_no_excerpt() -> None:
    assert excerpt("") == []


def test_a_long_line_is_cut_and_a_long_excerpt_keeps_its_last_lines() -> None:
    log = "\n".join(["##[group]Run x", "##[endgroup]", "x" * 500, *[f"detail {n}" for n in range(100)], "##[error]exit 1"])
    shown = excerpt(log)
    assert (len(shown), shown[0], shown[-1]) == (MAX_LINES, "detail 61", "exit 1")


def test_a_long_line_ends_in_an_ellipsis() -> None:
    shown = excerpt("##[group]Run x\n##[endgroup]\n" + "x" * 500 + "\n##[error]exit 1")
    assert (len(shown[0]), shown[0][-1]) == (MAX_WIDTH, "…")
