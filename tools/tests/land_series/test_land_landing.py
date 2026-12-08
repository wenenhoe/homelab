"""Landing kept branches as pull requests: the push, the pull request, the checks, the review and the merge."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest
from _series_github import FakeGitHub
from _series_repo import Author, Repo, git, series_file
from land_series import __main__ as cli
from land_series import land as land_module
from land_series import lock as lock_module
from land_series.kept import KeptError, keep, kept_tip, leftovers, rebase
from land_series.land import BaseMoved, Landed, LandError, fetch, land
from land_series.lock import landing_lock
from land_series.manifest import Layer, Pull, SeriesError, order_layers, parse_series
from land_series.replay import PULL_BASE, Check, ReplayError, replay

DEFAULT_PUSH_CHECKS = cli.default_push_checks


@pytest.fixture(autouse=True)
def no_pre_commit_on_push(monkeypatch: pytest.MonkeyPatch) -> None:
    """The command line lands with `pre-commit` hooks, which the throwaway repositories here have no configuration for."""
    monkeypatch.setattr(cli, "default_push_checks", list)


class Reviews:
    """Answers the review prompt from a list of replies, then refuses, and remembers what it was asked."""

    def __init__(self, *answers: bool) -> None:
        self.answers = list(answers)
        self.asked: list[tuple[str, str]] = []

    def __call__(self, pull: Pull, url: str) -> bool:
        self.asked.append((pull.number, url))
        return self.answers.pop(0) if self.answers else False


def layers_of(*layers: tuple[str, str, bytes]) -> list[Layer]:
    return order_layers(parse_series(series_file([(f"{layer_id} {slug}", patch) for layer_id, slug, patch in layers])))


def kept(repo: Repo, layers: list[Layer]) -> None:
    """What a run without --land does: replay on a scratch worktree, then leave a branch per layer."""
    keep(repo.path, replay(repo.path, layers, [], lambda stops: False))


def two_layers(author: Author) -> list[Layer]:
    return layers_of(
        ("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})),
        ("0002a", "write-two", author.patch("docs: write two", {"b.txt": "two\n"})),
    )


def test_each_kept_layer_becomes_a_pull_request_merged_in_order_showing_only_its_own_commit(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = two_layers(author)
    kept(repo, layers)
    reviews = Reviews(True, True)

    landed = land(repo.path, layers, reviews, sleep=lambda _: None)

    assert [(item.pull.number, item.merged) for item in landed] == [("0001", True), ("0002", True)]
    assert [pr["title"] for pr in github.state()["prs"]] == ["docs: write one", "docs: write two"]
    assert [merge["ahead"] for merge in github.state()["merges"]] == [1, 1]
    assert github.merges_on_main() == ["Merge pull request #2", "Merge pull request #1"]
    assert (github.file_on_main("a.txt"), github.file_on_main("b.txt")) == ("one", "two")
    assert github.branches() == ["main"]
    assert git(repo.path, "branch", "--list", "series/*") == ""
    assert reviews.asked == [("0001", "https://example.test/pull/1"), ("0002", "https://example.test/pull/2")]


def test_the_push_runs_no_hook_of_the_clone_it_is_run_from(github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path) -> None:
    marker = tmp_path / "hook-ran"
    repo.install_hook("pre-push", f"touch {marker}\nexit 1\n")
    layers = two_layers(author)
    kept(repo, layers)

    landed = land(repo.path, layers, Reviews(True, True), sleep=lambda _: None)

    assert [item.merged for item in landed] == [True, True]
    assert not marker.exists()
    # Control: an ordinary push from the same clone runs the hook, so the marker above would have shown.
    refused = subprocess.run(["git", "-C", str(repo.path), "push", "-q", "origin", "main:elsewhere"], capture_output=True, check=False)
    assert refused.returncode != 0
    assert marker.exists()


# Appends "<tip commit>:<the files the pull request changes from its base>" to the log, as run in the worktree the check is given.
RECORD_PUSH = (
    "import os, subprocess, sys\n"
    "def git(*a): return subprocess.run(['git', *a], capture_output=True, text=True).stdout.split()\n"
    "open(os.environ['LAND_LOG'], 'a').write(git('rev-parse', 'HEAD')[0] + ':' + ','.join(git('diff', '--name-only', sys.argv[1], 'HEAD')) + chr(10))\n"
)


@pytest.fixture
def push_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "push.log"
    monkeypatch.setenv("LAND_LOG", str(path))
    return path


def recording_push_check(script: str = RECORD_PUSH) -> Check:
    return Check((sys.executable, "-c", script, PULL_BASE))


def test_the_pre_push_checks_run_on_the_commit_that_is_pushed_against_the_base_the_merges_before_it_made(
    github: FakeGitHub, repo: Repo, author: Author, push_log: Path
) -> None:
    layers = two_layers(author)
    kept(repo, layers)

    land(repo.path, layers, Reviews(True, True), sleep=lambda _: None, push_checks=[recording_push_check()])

    first, second = (git(github.remote, "rev-parse", f"main^{{/docs: write {name}}}") for name in ("one", "two"))
    assert push_log.read_text().splitlines() == [f"{first}:a.txt", f"{second}:b.txt"]


def test_a_pre_push_check_that_fails_stops_before_the_push_and_leaves_the_layers_before_it_merged(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path
) -> None:
    layers = two_layers(author)
    kept(repo, layers)
    only_the_second = (
        "import subprocess, sys\nfiles = subprocess.run(['git', 'ls-files'], capture_output=True, text=True).stdout.split()\nsys.exit('b.txt' in files)\n"
    )

    with pytest.raises(LandError, match=r"(?s)pull request 0002 fails `.*` before its push") as stopped:
        land(repo.path, layers, Reviews(True, True), sleep=lambda _: None, push_checks=[Check((sys.executable, "-c", only_the_second))])

    assert [item.pull.number for item in stopped.value.landed] == ["0001"]
    assert github.branches() == ["main"]
    assert len(github.merges_on_main()) == 1


def test_a_remote_branch_already_at_the_commit_runs_no_pre_push_check(github: FakeGitHub, repo: Repo, author: Author, push_log: Path) -> None:
    layers = two_layers(author)
    kept(repo, layers)
    land(repo.path, layers, Reviews(False), sleep=lambda _: None, push_checks=[recording_push_check()])
    push_log.unlink()

    land(repo.path, layers, Reviews(False), sleep=lambda _: None, push_checks=[recording_push_check()])

    assert not push_log.exists()


def test_the_command_line_lands_with_the_pre_push_hooks_as_a_push_check() -> None:
    (check,) = DEFAULT_PUSH_CHECKS()

    assert check.argv == (
        "env",
        f"CHECK_DOC_CHANGE_BASE={PULL_BASE}",
        "pre-commit",
        "run",
        "--hook-stage",
        "pre-push",
        "--from-ref",
        PULL_BASE,
        "--to-ref",
        "HEAD",
    )


def test_a_checked_out_branch_is_not_rebuilt_and_nothing_else_is_changed(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = two_layers(author)
    kept(repo, layers)
    before = {branch: git(repo.path, "rev-parse", branch) for branch in ("series/write-one", "series/write-two")}
    git(repo.path, "switch", "-q", "series/write-two")

    with pytest.raises(KeptError, match="series/write-two is checked out; switch to another branch"):
        kept(repo, layers)

    assert {branch: git(repo.path, "rev-parse", branch) for branch in before} == before


def test_a_fetch_that_collides_with_another_process_is_retried(github: FakeGitHub, repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    real_run = subprocess.run
    attempts: list[int] = []

    def flaky(argv, **kwargs):
        if "fetch" in argv:
            attempts.append(1)
            if len(attempts) == 1:
                return subprocess.CompletedProcess(argv, 1, b"", b"error: fetching ref refs/remotes/origin/main failed: incorrect old value provided")
        return real_run(argv, **kwargs)

    monkeypatch.setattr(subprocess, "run", flaky)
    waits: list[float] = []

    fetch(repo.path, "origin/main", waits.append)

    assert len(attempts) == 2
    assert len(waits) == 1


def test_a_fetch_that_keeps_failing_is_reported(repo: Repo) -> None:
    waits: list[float] = []
    with pytest.raises(ReplayError, match="cannot fetch nowhere/main"):
        fetch(repo.path, "nowhere/main", waits.append)
    assert len(waits) == 2


def test_a_merge_is_reported_even_when_the_fetch_after_it_fails(github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch) -> None:
    layers = two_layers(author)
    kept(repo, layers)
    monkeypatch.setattr(land_module, "FETCH_ATTEMPTS", 1)
    real_fetch = land_module.fetch
    calls: list[int] = []

    def fetch_fails_after_the_first_merge(repo_path, base, sleep=None):
        calls.append(1)
        if len(calls) == 2:
            raise ReplayError("cannot fetch origin/main: collision")
        return real_fetch(repo_path, base, lambda _: None)

    monkeypatch.setattr(land_module, "fetch", fetch_fails_after_the_first_merge)

    with pytest.raises(LandError, match="cannot fetch origin/main") as raised:
        land(repo.path, layers, Reviews(True, True), sleep=lambda _: None)

    assert [item.pull.number for item in raised.value.landed] == ["0001"]
    assert raised.value.landed[0].merged


def three_commits_in_two_pull_requests(author: Author) -> list[Layer]:
    return layers_of(
        ("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})),
        ("0001b", "write-one", author.patch("docs: tidy one", {"a.txt": "one\ntidy\n"})),
        ("0002a", "write-two", author.patch("docs: write two", {"b.txt": "two\n"})),
    )


def test_a_pull_request_of_several_commits_is_one_branch_one_title_and_one_merge(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = three_commits_in_two_pull_requests(author)
    kept(repo, layers)

    assert git(repo.path, "rev-list", "--count", "main..series/write-one") == "2"
    assert git(repo.path, "rev-list", "--count", "series/write-one..series/write-two") == "1"

    landed = land(repo.path, layers, Reviews(True, True), sleep=lambda _: None)

    assert [(item.pull.number, item.merged) for item in landed] == [("0001", True), ("0002", True)]
    first_pr = github.state()["prs"][0]
    assert first_pr["title"] == "docs: write one"
    assert first_pr["body"] == "- docs: write one\n- docs: tidy one"
    assert github.state()["merges"][0]["ahead"] == 2
    assert github.merges_on_main() == ["Merge pull request #2", "Merge pull request #1"]
    assert github.file_on_main("a.txt") == "one\ntidy"
    subjects = git(repo.path, "log", "--format=%s", "origin/main", "-8")
    assert "docs: write one" in subjects
    assert "docs: tidy one" in subjects


def test_the_commits_of_a_later_pull_request_are_moved_together_onto_the_previous_merge(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = layers_of(
        ("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})),
        ("0002a", "write-two", author.patch("docs: write two", {"b.txt": "two\n"})),
        ("0002b", "write-two", author.patch("docs: tidy two", {"b.txt": "two\ntidy\n"})),
    )
    kept(repo, layers)
    seen: list[tuple[str, str, str, str]] = []

    def review(pull: Pull, url: str) -> bool:
        seen.append(
            (
                pull.number,
                git(github.remote, "rev-parse", f"{pull.slug}^"),
                git(github.remote, "rev-parse", f"{pull.slug}~{len(pull.layers) - 1}^"),
                git(github.remote, "rev-parse", "main"),
            )
        )
        return True

    land(repo.path, layers, review, sleep=lambda _: None)

    assert seen[1][3] == seen[1][2]
    assert git(repo.path, "log", "-1", "--format=%s", "origin/main^2") == "docs: tidy two"
    assert git(repo.path, "log", "-1", "--format=%s", "origin/main^2^") == "docs: write two"
    assert git(repo.path, "rev-parse", "origin/main^2^^") == git(repo.path, "rev-parse", "origin/main^")


def test_a_pull_request_with_some_commits_already_in_the_base_is_not_landed(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = three_commits_in_two_pull_requests(author)
    kept(repo, layers)
    git(repo.path, "am", "--quiet", stdin=layers[0].patch)
    git(repo.path, "push", "-q", "origin", "main")

    with pytest.raises(LandError, match="pull request 0001 is partly in origin/main"):
        land(repo.path, layers, Reviews(True), sleep=lambda _: None)

    assert github.calls("pr") == []


def test_a_record_from_an_older_version_is_rebuilt_not_landed(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    record = repo.path / ".git" / "land-series" / "write-one.json"
    record.write_text(json.dumps({"tip": git(repo.path, "rev-parse", "series/write-one"), "patch": "x"}))

    with pytest.raises(LandError, match="kept by an older version of this tool"):
        land(repo.path, layers, Reviews(True), sleep=lambda _: None)


def test_the_steps_are_reported_as_they_happen(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = two_layers(author)
    kept(repo, layers)
    said: list[str] = []

    land(repo.path, layers, Reviews(True, True), sleep=lambda _: None, progress=said.append)

    assert [line for line in said if line.startswith("pull request 0001")] == [
        "pull request 0001: pushing write-one",
        "pull request 0001: opening or updating its pull request into main",
        "pull request 0001: waiting for the required checks on https://example.test/pull/1 (this is CI, it can take several minutes)",
        "pull request 0001: all 1 required checks passed",
        "pull request 0001: merging",
    ]
    assert len(said) == 10


def test_a_merged_layers_branch_that_is_checked_out_is_kept_and_reported(
    github: FakeGitHub, repo: Repo, author: Author, capsys: pytest.CaptureFixture[str]
) -> None:
    layers = two_layers(author)
    kept(repo, layers)
    git(repo.path, "checkout", "series/write-two")

    landed = land(repo.path, layers, Reviews(True, True), sleep=lambda _: None)

    assert [item.kept_branch for item in landed] == [None, "series/write-two"]
    assert git(repo.path, "branch", "--list", "series/*").strip().lstrip("*").strip() == "series/write-two"
    assert cli.report(landed) == 0
    assert "series/write-two is checked out here, so it was kept" in capsys.readouterr().out


def test_a_declined_review_leaves_the_pull_request_and_the_kept_branches_in_place(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = two_layers(author)
    kept(repo, layers)

    landed = land(repo.path, layers, Reviews(False), sleep=lambda _: None)

    assert [(item.pull.number, item.merged, item.url) for item in landed] == [("0001", False, "https://example.test/pull/1")]
    assert github.merges_on_main() == []
    assert github.branches() == ["main", "write-one"]
    assert git(repo.path, "branch", "--list", "series/*").split() == ["series/write-one", "series/write-two"]
    assert len(github.calls("pr", "create")) == 1


def test_running_again_reuses_the_open_pull_request_without_pushing_it_again(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    land(repo.path, layers, Reviews(False), sleep=lambda _: None)
    pushed = git(github.remote, "rev-parse", "write-one")

    landed = land(repo.path, layers, Reviews(True), sleep=lambda _: None)

    assert [item.merged for item in landed] == [True]
    assert pushed == git(github.remote, "rev-parse", "main^2")
    assert len(github.calls("pr", "create")) == 1
    assert github.calls("pr", "edit") == []


def titled_layers(author: Author) -> list[Layer]:
    patches = [
        ("0001a write-one", author.patch("docs: prepare one", {"a.txt": "one\n"})),
        ("0001b write-one", author.patch("docs: write one", {"a.txt": "one\ntidy\n"})),
    ]
    return order_layers(parse_series(b"# title 0001: docs(notes): say what one is for\n" + series_file(patches)))


def test_the_title_a_manifest_names_is_the_pull_requests_title_and_its_body_still_lists_the_commits(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = titled_layers(author)
    kept(repo, layers)

    land(repo.path, layers, Reviews(True), sleep=lambda _: None)

    pr = github.state()["prs"][0]
    assert pr["title"] == "docs(notes): say what one is for"
    assert pr["body"] == "- docs: prepare one\n- docs: write one"


def test_a_title_changed_in_the_file_retitles_the_open_pull_request_and_leaves_its_branch_and_body(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = titled_layers(author)
    kept(repo, layers)
    land(repo.path, layers, Reviews(False), sleep=lambda _: None)
    pushed = git(github.remote, "rev-parse", "write-one")
    retitled = [replace(layer, title="docs(notes): say it another way") for layer in layers]

    land(repo.path, retitled, Reviews(True), sleep=lambda _: None)

    assert github.calls("pr", "edit")[0][3:] == ["--title", "docs(notes): say it another way"]
    assert len(github.calls("pr", "create")) == 1
    assert pushed == git(github.remote, "rev-parse", "main^2")
    assert github.state()["prs"][0]["body"] == "- docs: prepare one\n- docs: write one"


def test_an_open_pull_request_that_already_has_the_title_is_not_edited(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = titled_layers(author)
    kept(repo, layers)
    land(repo.path, layers, Reviews(False), sleep=lambda _: None)

    land(repo.path, layers, Reviews(True), sleep=lambda _: None)

    assert github.calls("pr", "edit") == []


def test_a_rebuilt_layer_replaces_the_remote_branch_and_updates_the_open_pull_request(github: FakeGitHub, repo: Repo, author: Author) -> None:
    first = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, first)
    land(repo.path, first, Reviews(False), sleep=lambda _: None)
    replacement = layers_of(("0001a", "write-one", Author(repo, author.path.parent / "second").patch("docs: write one, revised", {"a.txt": "uno\n"})))
    kept(repo, replacement)

    land(repo.path, replacement, Reviews(True), sleep=lambda _: None)

    assert len(github.calls("pr", "create")) == 1
    assert github.calls("pr", "edit")[0][3:5] == ["--title", "docs: write one, revised"]
    assert github.file_on_main("a.txt") == "uno"


def test_a_layer_already_in_the_base_gets_no_branch_and_no_pull_request(github: FakeGitHub, repo: Repo, author: Author) -> None:
    first = author.patch("docs: write one", {"a.txt": "one\n"})
    second = author.patch("docs: write two", {"b.txt": "two\n"})
    git(repo.path, "am", "--quiet", stdin=first)
    git(repo.path, "push", "-q", "origin", "main")
    layers = layers_of(("0001a", "write-one", first), ("0002a", "write-two", second))
    kept(repo, layers)

    landed = land(repo.path, layers, Reviews(True), sleep=lambda _: None)

    assert git(repo.path, "branch", "--list", "series/*") == ""
    assert [item.pull.number for item in landed] == ["0002"]
    assert [pr["head"] for pr in github.state()["prs"]] == ["write-two"]


def test_checks_that_fail_stop_before_the_review_and_name_the_pull_request(
    github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_GH_CHECKS", "fail")
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    reviews = Reviews(True)

    with pytest.raises(LandError, match=r"required checks on https://example.test/pull/1 did not pass:\nbuild {2}fail") as raised:
        land(repo.path, layers, reviews, sleep=lambda _: None)

    assert reviews.asked == []
    assert raised.value.landed == []
    assert github.merges_on_main() == []


def failing_checks_land(github: FakeGitHub, repo: Repo, author: Author) -> LandError:
    """Land one pull request whose checks fail, and return the error that stops it."""
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    with pytest.raises(LandError) as raised:
        land(repo.path, layers, Reviews(True), sleep=lambda _: None)
    return raised.value


def test_a_failed_check_is_followed_by_what_its_job_printed(github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_GH_CHECKS", "fail")

    message = str(failing_checks_land(github, repo, author))

    assert "build  https://example.test/actions/runs/1/job/100\n" in message
    assert "  | docs/explorations/README.md: outside the allowed_paths of PROJ-integration-records" in message
    assert not any(marker in message for marker in ("Post job cleanup", "[command]", "##["))


def test_the_job_behind_a_failed_gate_is_shown_before_the_gate(github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_GH_CHECKS", "fail")
    monkeypatch.setenv("FAKE_GH_REQUIRED", "matrix-jobs-gate")
    monkeypatch.setenv("FAKE_GH_EXTRA_FAIL", "molecule (bind9)")

    message = str(failing_checks_land(github, repo, author))

    assert message.index("molecule (bind9)  https://example.test/actions/runs/1/job/900") < message.index(
        "matrix-jobs-gate  https://example.test/actions/runs/1/job/100"
    )


def test_a_log_that_cannot_be_read_is_said_so_and_the_failure_still_stops_the_run(
    github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_GH_CHECKS", "fail")
    monkeypatch.setenv("FAKE_GH_LOGS", "gone")

    message = str(failing_checks_land(github, repo, author))

    assert "build  https://example.test/actions/runs/1/job/100\n  no log: gh: HTTP 410" in message
    assert github.merges_on_main() == []


def test_a_check_with_no_job_to_read_has_no_log(repo: Repo) -> None:
    shown = land_module._failed_logs(repo.path, [{"name": "trivy", "bucket": "fail", "link": "https://example.test/security"}], lambda _: None)

    assert shown == "trivy  https://example.test/security\n  no log: the check has no job to read it from"


def test_only_the_first_failed_checks_are_read_and_the_rest_are_counted(repo: Repo) -> None:
    checks = [{"name": f"job {n}", "bucket": "fail", "link": f"https://example.test/job/{n}"} for n in range(5)] + [
        {"name": "matrix-jobs-gate", "bucket": "fail", "link": "https://example.test/job/99"},
        {"name": "fine", "bucket": "pass", "link": "https://example.test/job/100"},
    ]
    with patch.object(land_module, "_log_lines", autospec=True, return_value="  | why") as read:
        shown = land_module._failed_logs(repo.path, checks, lambda _: None)

    assert [call.args[1] for call in read.call_args_list] == [f"https://example.test/job/{n}" for n in range(3)]
    assert shown.endswith("and 3 more failed checks, listed above")


def test_checks_that_have_not_started_are_waited_for(github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_GH_CHECKS", "late")
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    waits: list[float] = []

    landed = land(repo.path, layers, Reviews(True), sleep=waits.append)

    assert [item.merged for item in landed] == [True]
    assert waits == [20]


@pytest.mark.parametrize(
    ("mode", "waits"),
    [pytest.param("pending", [20], id="pending, then passing"), pytest.param("skipping", [], id="skipped")],
)
def test_a_required_check_that_is_pending_is_waited_for_and_a_skipped_one_counts_as_passed(
    github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch, mode: str, waits: list[float]
) -> None:
    monkeypatch.setenv("FAKE_GH_CHECKS", mode)
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    slept: list[float] = []

    landed = land(repo.path, layers, Reviews(True), sleep=slept.append)

    assert [item.merged for item in landed] == [True]
    assert slept == waits


def test_a_required_check_that_is_not_reported_yet_is_waited_for_not_taken_as_passed(
    github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_GH_REQUIRED", "build,matrix-jobs-gate")
    monkeypatch.setenv("FAKE_GH_CHECKS", "partial")
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    waits: list[float] = []
    reviews = Reviews(True)

    landed = land(repo.path, layers, reviews, sleep=waits.append)

    assert [item.merged for item in landed] == [True]
    assert waits == [20]
    assert github.state()["checks_calls"] == 2


def test_a_required_check_that_never_reports_stops_the_wait_and_is_named(
    github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_GH_REQUIRED", "build,matrix-jobs-gate")
    monkeypatch.setenv("FAKE_GH_CHECKS", "never")
    monkeypatch.setattr(land_module, "CHECKS_MAX_POLLS", 3)
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    waits: list[float] = []
    reviews = Reviews(True)

    with pytest.raises(LandError, match=r"were not all passing after 1 minutes; still waiting for: matrix-jobs-gate"):
        land(repo.path, layers, reviews, sleep=waits.append)

    assert waits == [20, 20]
    assert reviews.asked == []
    assert github.merges_on_main() == []


def test_the_required_checks_are_read_once_for_the_whole_run(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = two_layers(author)
    kept(repo, layers)

    land(repo.path, layers, Reviews(True, True), sleep=lambda _: None)

    assert github.calls("api") == [["api", "repos/{owner}/{repo}/rules/branches/main"]]


def test_a_branch_whose_rulesets_require_no_checks_is_not_landed_on_trust(
    github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_GH_REQUIRED", "")
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)

    with pytest.raises(LandError, match="rulesets list no required status checks for main"):
        land(repo.path, layers, Reviews(True), sleep=lambda _: None)

    assert github.state()["prs"] == []
    assert github.branches() == ["main"]


def test_rulesets_that_cannot_be_read_stop_the_run_before_anything_is_pushed(
    github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_GH_API", "fail")
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)

    waits: list[float] = []

    with pytest.raises(LandError, match="failed: HTTP 403"):
        land(repo.path, layers, Reviews(True), sleep=waits.append)

    assert waits == []
    assert github.state()["prs"] == []
    assert github.branches() == ["main"]


def test_a_failure_after_a_merge_reports_what_already_landed(github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_GH_CHECKS", "fail-second")
    layers = two_layers(author)
    kept(repo, layers)

    with pytest.raises(LandError, match="did not pass") as raised:
        land(repo.path, layers, Reviews(True), sleep=lambda _: None)

    assert [(item.pull.number, item.merged) for item in raised.value.landed] == [("0001", True)]
    assert git(repo.path, "branch", "--list", "series/*").split() == ["series/write-two"]


@pytest.mark.usefixtures("github")
def test_keeping_leaves_a_chain_of_branches_each_on_the_one_before(repo: Repo, author: Author) -> None:
    layers = two_layers(author)

    kept(repo, layers)

    assert git(repo.path, "rev-parse", "series/write-two^") == git(repo.path, "rev-parse", "series/write-one")
    assert git(repo.path, "rev-parse", "series/write-one^") == git(repo.path, "rev-parse", "main")


@pytest.mark.usefixtures("github")
def test_keeping_again_replaces_the_branches_the_tool_left(repo: Repo, author: Author) -> None:
    layers = two_layers(author)
    kept(repo, layers)

    kept(repo, layers)

    assert git(repo.path, "branch", "--list", "series/*").split() == ["series/write-one", "series/write-two"]


@pytest.mark.usefixtures("github")
def test_keeping_refuses_a_branch_the_tool_did_not_leave_and_changes_nothing(repo: Repo, author: Author) -> None:
    layers = two_layers(author)
    git(repo.path, "branch", "series/write-two", "main")

    with pytest.raises(KeptError, match="series/write-two exists and is not as this tool left it"):
        kept(repo, layers)

    assert git(repo.path, "branch", "--list", "series/write-one") == ""
    assert git(repo.path, "rev-parse", "series/write-two") == git(repo.path, "rev-parse", "main")


def edit_branch(repo: Repo, branch: str) -> None:
    """Add a commit to the branch, as a fix made in a git client would."""
    tip = git(repo.path, "rev-parse", branch)
    edited = git(repo.path, "commit-tree", f"{tip}^{{tree}}", "-p", tip, "-m", "edit")
    git(repo.path, "branch", "--force", branch, edited)


def test_an_edited_branch_is_neither_replaced_nor_landed(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    edit_branch(repo, "series/write-one")

    with pytest.raises(KeptError, match="not as this tool left it"):
        kept(repo, layers)
    with pytest.raises(LandError, match="series/write-one has changed since the tool built it"):
        land(repo.path, layers, Reviews(True), sleep=lambda _: None)

    assert github.branches() == ["main"]


def test_landing_without_a_kept_branch_says_to_build_it_first(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))

    with pytest.raises(LandError, match="pull request 0001 has no series/write-one; run again to replay the series"):
        land(repo.path, layers, Reviews(True), sleep=lambda _: None)

    assert github.branches() == ["main"]


def test_a_branch_built_from_another_patch_is_not_landed(github: FakeGitHub, repo: Repo, author: Author) -> None:
    kept(repo, layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"}))))
    other = Author(repo, author.path.parent / "other").patch("docs: write one", {"a.txt": "uno\n"})

    with pytest.raises(LandError, match="built from different patches than pull request 0001 now has"):
        land(repo.path, layers_of(("0001a", "write-one", other)), Reviews(True), sleep=lambda _: None)

    assert github.branches() == ["main"]


def test_a_moved_base_stops_the_landing_before_anything_is_pushed(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    (repo.path / "elsewhere.txt").write_text("someone else's change\n")
    git(repo.path, "add", "-A")
    git(repo.path, "commit", "-q", "-m", "docs: elsewhere")
    git(repo.path, "push", "-q", "origin", "main")

    with pytest.raises(LandError, match="origin/main has changed since pull request 0001 was built, and its change still applies, but no check has run"):
        land(repo.path, layers, Reviews(True), sleep=lambda _: None)

    assert github.branches() == ["main"]
    assert github.calls("pr") == []


def test_a_moved_base_that_the_layer_conflicts_with_says_so(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    (repo.path / "a.txt").write_text("someone else's a\n")
    git(repo.path, "add", "-A")
    git(repo.path, "commit", "-q", "-m", "docs: elsewhere")
    git(repo.path, "push", "-q", "origin", "main")

    with pytest.raises(LandError, match="origin/main has changed since pull request 0001 was built, and its change now conflicts with it"):
        land(repo.path, layers, Reviews(True), sleep=lambda _: None)

    assert github.calls("pr") == []


def test_each_layer_after_the_first_is_pushed_on_top_of_the_previous_merge(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = two_layers(author)
    kept(repo, layers)
    reviewed = git(repo.path, "rev-parse", "series/write-two")
    reviewed_tree = git(repo.path, "rev-parse", "series/write-two^{tree}")
    seen: list[tuple[str, str, str]] = []

    def review(pull: Pull, url: str) -> bool:
        seen.append((pull.number, git(github.remote, "rev-parse", f"{pull.slug}^"), git(github.remote, "rev-parse", "main")))
        return True

    land(repo.path, layers, review, sleep=lambda _: None)

    assert seen[0][1] == seen[0][2]
    first_merge = seen[1][2]
    assert seen[1][1] == first_merge
    assert git(repo.path, "rev-parse", "origin/main^2^{tree}") == reviewed_tree
    assert git(repo.path, "log", "-1", "--format=%an|%s", "origin/main^2") == "Test Author|docs: write two"
    assert reviewed not in git(repo.path, "rev-list", "origin/main")


def test_a_protected_branch_cannot_be_a_layer_branch() -> None:
    with pytest.raises(SeriesError, match="'main' is a protected branch"):
        parse_series(b"0001a main\n\nFrom 0000000000000000000000000000000000000000 Mon Sep 17 00:00:00 2001\n")


def run(series, repo: Repo, *flags: str) -> int:
    return cli.main([str(series), "--repo", str(repo.path), "--check", f"{sys.executable} -c pass", *flags])


def test_the_command_line_keeps_then_lands_a_series_and_prints_each_pull_request(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    series = tmp_path / "series.txt"
    series.write_bytes(series_file([("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))]))

    assert run(series, repo) == 0
    assert github.branches() == ["main"]
    capsys.readouterr()
    assert run(series, repo, "--land", "--yes") == 0

    sha = git(repo.path, "log", "-1", "--format=%H", "origin/main^2")
    assert capsys.readouterr().out.splitlines() == [
        "0001  merged  https://example.test/pull/1",
        f"  {sha}  docs: write one",
        f"deleted {series}",
        "main moved to origin/main",
    ]
    assert github.file_on_main("a.txt") == "one"
    assert not series.exists()
    assert git(repo.path, "rev-parse", "main") == git(repo.path, "rev-parse", "origin/main")
    assert (repo.path / "a.txt").read_text() == "one\n"


def test_with_no_terminal_the_command_line_stops_before_the_merge_and_says_where(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    series = tmp_path / "series.txt"
    series.write_bytes(series_file([("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))]))
    run(series, repo)
    capsys.readouterr()
    monkeypatch.setattr(cli, "ask_review", lambda *args: True)

    status = run(series, repo, "--land")

    captured = capsys.readouterr()
    assert status == 1
    assert "0001  left open  https://example.test/pull/1" in captured.out
    assert "stopped before merging pull request 0001" in captured.err
    assert github.merges_on_main() == []
    assert series.exists()
    assert "moved to" not in captured.out


def test_a_series_that_fails_the_replay_leaves_nothing_to_land(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    series = tmp_path / "series.txt"
    series.write_bytes(series_file([("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))]))

    failing = [str(series), "--repo", str(repo.path), "--check", f"{sys.executable} -c 'raise SystemExit(1)'"]

    failed = cli.main(failing)
    landed = cli.main([*failing, "--land", "--yes"])

    assert (failed, landed) == (1, 1)
    assert "commit 0001a fails" in capsys.readouterr().err
    assert github.branches() == ["main"]
    assert not github.state_file.exists()


def one_kept_series(repo: Repo, author: Author, directory: Path) -> Path:
    series = directory / "one.series"
    series.write_bytes(series_file([("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))]))
    assert run(series, repo) == 0
    return series


def test_keep_leaves_the_series_file_after_everything_has_landed(github: FakeGitHub, repo: Repo, author: Author, tmp_path) -> None:
    series = one_kept_series(repo, author, tmp_path)

    assert run(series, repo, "--land", "--yes", "--keep") == 0

    assert github.merges_on_main() == ["Merge pull request #1"]
    assert series.exists()


def test_the_setting_leaves_the_local_branch_where_it_was_after_a_landing(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    series = one_kept_series(repo, author, tmp_path)
    before = git(repo.path, "rev-parse", "main")
    git(repo.path, "config", "--local", "land-series.fast-forward", "false")
    capsys.readouterr()

    assert run(series, repo, "--land", "--yes") == 0

    assert "moved to" not in capsys.readouterr().out
    assert git(repo.path, "rev-parse", "main") == before
    assert github.merges_on_main() == ["Merge pull request #1"]


def test_every_file_of_a_series_is_deleted_once_it_has_all_landed(github: FakeGitHub, repo: Repo, author: Author, tmp_path) -> None:
    first, second = tmp_path / "first.series", tmp_path / "second.series"
    first.write_bytes(series_file([("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))]))
    second.write_bytes(series_file([("0002a write-two", author.patch("docs: write two", {"b.txt": "two\n"}))]))
    both = [str(first), str(second), "--repo", str(repo.path), "--check", f"{sys.executable} -c pass"]
    assert cli.main(both) == 0

    assert cli.main([*both, "--land", "--yes"]) == 0

    assert (github.file_on_main("a.txt"), github.file_on_main("b.txt")) == ("one", "two")
    assert not first.exists()
    assert not second.exists()


@pytest.mark.usefixtures("github")
def test_a_series_already_in_the_base_is_deleted_by_land(repo: Repo, author: Author, tmp_path) -> None:
    series = one_kept_series(repo, author, tmp_path)
    again = tmp_path / "again.series"
    again.write_bytes(series.read_bytes())
    assert run(series, repo, "--land", "--yes") == 0

    assert run(again, repo, "--land", "--yes") == 0

    assert not again.exists()


def test_a_failed_check_keeps_the_series_file(github: FakeGitHub, repo: Repo, author: Author, tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    series = one_kept_series(repo, author, tmp_path)
    monkeypatch.setenv("FAKE_GH_CHECKS", "fail")

    assert run(series, repo, "--land", "--yes") == 1

    assert github.merges_on_main() == []
    assert series.exists()


def test_a_series_file_written_again_during_the_run_is_kept(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    series = one_kept_series(repo, author, tmp_path)

    def replace_the_file() -> list[Check]:
        series.write_bytes(b"a newer series\n")
        return []

    monkeypatch.setattr(cli, "default_push_checks", replace_the_file)

    assert run(series, repo, "--land", "--yes") == 0

    assert github.merges_on_main() == ["Merge pull request #1"]
    assert series.read_bytes() == b"a newer series\n"
    assert f"{series} changed during the run, so it was kept" in capsys.readouterr().out


def test_a_series_file_that_cannot_be_deleted_is_reported(tmp_path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    series = tmp_path / "one.series"
    series.write_bytes(b"data")

    def refuse(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError("read-only")

    monkeypatch.setattr(Path, "unlink", refuse)

    cli.delete_landed([(series, b"data")])

    assert capsys.readouterr().out.splitlines() == [f"{series} could not be deleted: read-only"]


def keep_series(repo: Repo, tmp_path, patches: list[tuple[str, str, bytes]], name: str) -> list[Layer]:
    series = tmp_path / name
    series.write_bytes(series_file([(f"{layer_id} {slug}", patch) for layer_id, slug, patch in patches]))
    assert run(series, repo) == 0
    return layers_of(*patches)


@pytest.mark.usefixtures("github")
def test_a_branch_for_a_layer_no_longer_in_the_series_is_reported_once(repo: Repo, author: Author, tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    first = author.patch("docs: write one", {"a.txt": "one\n"})
    keep_series(repo, tmp_path, [("0001a", "write-one", first)], "first.txt")
    second = Author(repo, author.path.parent / "second").patch("docs: write other", {"b.txt": "other\n"})
    capsys.readouterr()

    keep_series(repo, tmp_path, [("0001a", "write-other", second)], "second.txt")

    assert "Left from an earlier run, not in this series: series/write-one" in capsys.readouterr().out
    assert leftovers(repo.path, layers_of(("0001a", "write-other", second))) == ["series/write-one"]


@pytest.mark.usefixtures("github")
def test_a_leftover_branch_deleted_by_hand_is_not_reported_again(repo: Repo, author: Author, tmp_path) -> None:
    first = author.patch("docs: write one", {"a.txt": "one\n"})
    keep_series(repo, tmp_path, [("0001a", "write-one", first)], "first.txt")
    git(repo.path, "branch", "-D", "series/write-one")

    assert leftovers(repo.path, []) == []
    assert leftovers(repo.path, []) == []


@pytest.mark.usefixtures("github")
def test_the_branch_of_a_layer_already_landed_is_reported(repo: Repo, author: Author, tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    first = author.patch("docs: write one", {"a.txt": "one\n"})
    second = author.patch("docs: write two", {"b.txt": "two\n"})
    keep_series(repo, tmp_path, [("0001a", "write-one", first)], "first.txt")
    git(repo.path, "am", "--quiet", stdin=first)
    git(repo.path, "push", "-q", "origin", "main")
    capsys.readouterr()

    keep_series(repo, tmp_path, [("0001a", "write-one", first), ("0002a", "write-two", second)], "both.txt")

    assert "Left from an earlier run, not in this series: series/write-one" in capsys.readouterr().out


@pytest.mark.usefixtures("github")
def test_a_series_cannot_take_the_branch_another_series_kept(repo: Repo, author: Author, tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    first = author.patch("docs: write one", {"a.txt": "one\n"})
    keep_series(repo, tmp_path, [("0001a", "write-one", first)], "first.txt")
    tip = git(repo.path, "rev-parse", "series/write-one")
    other = Author(repo, author.path.parent / "other")
    clash = other.patch("docs: write other", {"b.txt": "other\n"})
    capsys.readouterr()
    series = tmp_path / "second.txt"
    series.write_bytes(series_file([("0001a write-other", clash), ("0002a write-one", other.patch("docs: write more", {"c.txt": "more\n"}))]))

    assert run(series, repo) == 1

    assert "series/write-one (series write-one) belongs to another series than write-other" in capsys.readouterr().err
    assert git(repo.path, "rev-parse", "series/write-one") == tip
    assert git(repo.path, "branch", "--list", "series/write-other") == ""


@pytest.mark.usefixtures("github")
def test_a_series_redelivered_under_its_first_slug_replaces_its_own_branches(repo: Repo, author: Author, tmp_path) -> None:
    first = author.patch("docs: write one", {"a.txt": "one\n"})
    keep_series(repo, tmp_path, [("0001a", "write-one", first)], "first.txt")
    second = author.patch("docs: write two", {"b.txt": "two\n"})

    keep_series(repo, tmp_path, [("0001a", "write-one", first), ("0002a", "write-two", second)], "renamed.txt")

    assert git(repo.path, "branch", "--list", "series/*").split() == ["series/write-one", "series/write-two"]


@pytest.mark.usefixtures("github")
def test_a_branch_moved_onto_the_base_keeps_its_series(repo: Repo, author: Author, tmp_path) -> None:
    patch = author.patch("docs: write one", {"a.txt": "one\n"})
    layers = keep_series(repo, tmp_path, [("0001a", "write-one", patch)], "first.txt")
    pull = Pull("0001", "write-one", tuple(layers))
    first, tip = kept_tip(repo.path, pull)
    move_base(repo)

    rebase(repo.path, pull, first, tip, "origin/main")

    record = Path(git(repo.path, "rev-parse", "--path-format=absolute", "--git-common-dir")) / "land-series" / "write-one.json"
    assert json.loads(record.read_text())["series"] == "write-one"


def test_landing_waits_for_another_run_landing_on_the_same_base(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    series = one_kept_series(repo, author, tmp_path)
    common = Path(git(repo.path, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    holder = ExitStack()
    holder.enter_context(landing_lock(common, "origin/main", print))
    naps: list[float] = []
    real = lock_module.landing_lock

    def released_on_the_first_nap(*args, **kwargs):
        def nap(seconds: float) -> None:
            naps.append(seconds)
            holder.close()

        return real(*args[:3], sleep=nap)

    monkeypatch.setattr(cli, "landing_lock", released_on_the_first_nap)
    capsys.readouterr()

    assert run(series, repo, "--land", "--yes") == 0

    captured = capsys.readouterr()
    assert naps
    assert "another run is landing on origin/main; waiting for it to finish" in captured.err
    assert "0001  merged" in captured.out
    assert github.merges_on_main() == ["Merge pull request #1"]


@pytest.mark.usefixtures("github")
def test_a_series_with_nothing_left_over_says_nothing_about_it(repo: Repo, author: Author, tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    keep_series(repo, tmp_path, [("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"}))], "first.txt")

    assert "Left from an earlier run" not in capsys.readouterr().out


def test_a_series_lands_on_develop_when_that_is_the_base(github: FakeGitHub, repo: Repo, author: Author, tmp_path) -> None:
    git(repo.path, "push", "-q", "origin", "main:develop")
    series = tmp_path / "series.txt"
    series.write_bytes(series_file([("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))]))

    assert run(series, repo, "--base", "develop") == 0
    assert run(series, repo, "--base", "develop", "--land", "--yes") == 0

    assert github.calls("pr", "create")[0][2:4] == ["--base", "develop"]
    assert github.merges_on("develop") == ["Merge pull request #1"]
    assert github.merges_on_main() == []
    assert git(github.remote, "show", "develop:a.txt") == "one"


def test_a_base_line_in_the_series_file_lands_it_on_that_branch(github: FakeGitHub, repo: Repo, author: Author, tmp_path) -> None:
    git(repo.path, "push", "-q", "origin", "main:develop")
    series = tmp_path / "series.txt"
    series.write_bytes(b"# base: develop\n" + series_file([("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))]))

    assert run(series, repo) == 0
    assert run(series, repo, "--land", "--yes") == 0

    assert github.merges_on("develop") == ["Merge pull request #1"]
    assert github.merges_on_main() == []


def test_the_base_flag_overrides_the_series_files_base_line(github: FakeGitHub, repo: Repo, author: Author, tmp_path) -> None:
    git(repo.path, "push", "-q", "origin", "main:develop")
    series = tmp_path / "series.txt"
    series.write_bytes(b"# base: develop\n" + series_file([("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))]))

    assert run(series, repo, "--base", "main") == 0
    assert run(series, repo, "--base", "main", "--land", "--yes") == 0

    assert github.merges_on("develop") == []
    assert github.merges_on_main() == ["Merge pull request #1"]


def test_series_files_that_name_different_bases_are_refused(repo: Repo, author: Author, tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    first, second = tmp_path / "first.series", tmp_path / "second.series"
    first.write_bytes(b"# base: develop\n" + series_file([("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))]))
    second.write_bytes(b"# base: main\n" + series_file([("0002a write-two", author.patch("docs: write two", {"b.txt": "two\n"}))]))

    status = cli.main([str(first), str(second), "--repo", str(repo.path), "--no-fetch", "--check", f"{sys.executable} -c pass"])

    assert status == 1
    assert "the series files name different bases: first.series says develop, second.series says main" in capsys.readouterr().err


def test_a_pull_request_from_a_fork_with_the_same_branch_name_is_never_the_one_landed(github: FakeGitHub, repo: Repo, author: Author) -> None:
    foreign = {"number": 1, "url": "https://example.test/pull/1", "head": "write-one", "base": "main", "open": True, "fork": True, "title": "t", "body": "b"}
    github.state_file.write_text(json.dumps({"prs": [foreign], "calls": [], "merges": [], "checks_calls": 0}))
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    reviews = Reviews(True)

    landed = land(repo.path, layers, reviews, sleep=lambda _: None)

    assert [item.url for item in landed] == ["https://example.test/pull/2"]
    assert reviews.asked == [("0001", "https://example.test/pull/2")]
    assert github.state()["prs"][0]["open"] is True
    assert [merge["number"] for merge in github.state()["merges"]] == [2]


def test_the_merge_names_the_commit_that_was_pushed(github: FakeGitHub, repo: Repo, author: Author) -> None:
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    pushed = git(repo.path, "rev-parse", "series/write-one")

    land(repo.path, layers, Reviews(True), sleep=lambda _: None)

    merge = github.calls("pr", "merge")[0]
    assert merge[merge.index("--match-head-commit") + 1] == pushed


def test_a_branch_that_moved_after_its_checks_is_not_merged(github: FakeGitHub, repo: Repo, author: Author, tmp_path) -> None:
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)

    def push_another_commit(pull: Pull, url: str) -> bool:
        clone = tmp_path / "pusher"
        git(tmp_path, "clone", "-q", str(github.remote), "pusher")
        git(clone, "checkout", "-q", "write-one")
        (clone / "late.txt").write_text("late\n")
        git(clone, "add", "-A")
        git(clone, "commit", "-q", "-m", "chore: late")
        git(clone, "push", "-q", "origin", "write-one")
        return True

    with pytest.raises(LandError, match="head commit does not match"):
        land(repo.path, layers, push_another_commit, sleep=lambda _: None)

    assert github.merges_on_main() == []


def test_what_is_still_to_pass_is_shown_while_waiting_and_erased_when_the_checks_pass(
    github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_GH_REQUIRED", "build,matrix-jobs-gate")
    monkeypatch.setenv("FAKE_GH_CHECKS", "partial")
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    frames: list[list[str]] = []

    land(repo.path, layers, Reviews(True), sleep=lambda _: None, display=lambda lines: frames.append(list(lines)))

    assert frames == [["pull request 0001: 1/2 required checks passed", "  matrix-jobs-gate  (not reported yet)"], []]


def test_the_display_is_erased_when_a_required_check_fails(github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_GH_CHECKS", "fail")
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    frames: list[list[str]] = []

    with pytest.raises(LandError, match="did not pass"):
        land(repo.path, layers, Reviews(True), sleep=lambda _: None, display=lambda lines: frames.append(list(lines)))

    assert frames == [[]]


def test_a_missing_gh_stops_the_run_with_a_plain_message_before_anything_is_pushed(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    only_git = tmp_path / "only-git"
    only_git.mkdir()
    (only_git / "git").symlink_to(shutil.which("git") or "git")
    monkeypatch.setenv("PATH", str(only_git))

    with pytest.raises(LandError, match="`gh` is not installed or is not on PATH"):
        land(repo.path, layers, Reviews(True), sleep=lambda _: None)

    assert github.branches() == ["main"]


def test_a_gh_that_is_not_logged_in_stops_the_run_before_anything_is_fetched_or_pushed(
    github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_GH_AUTH", "out")
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)

    with pytest.raises(LandError, match=r"not logged in to github\.com; run `gh auth login`.*You are not logged into any GitHub hosts"):
        land(repo.path, layers, Reviews(True), sleep=lambda _: None)

    assert [call[:2] for call in github.state()["calls"]] == [["auth", "status"]]
    assert github.branches() == ["main"]


def test_a_read_that_the_network_dropped_is_repeated_after_a_growing_pause(
    github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_GH_FLAKY", "api,2")
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    waits: list[float] = []

    landed = land(repo.path, layers, Reviews(True), sleep=waits.append)

    assert [item.merged for item in landed] == [True]
    assert waits == [2.0, 4.0]
    assert len(github.calls("api")) == 3


def test_a_read_that_keeps_failing_gives_up_after_the_attempts_and_says_why(
    github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_GH_FLAKY", "api,9")
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    waits: list[float] = []

    with pytest.raises(LandError, match="HTTP 502"):
        land(repo.path, layers, Reviews(True), sleep=waits.append)

    assert waits == [2.0, 4.0]
    assert len(github.calls("api")) == 3


def test_a_poll_the_network_dropped_is_taken_again_on_the_next_one(github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_GH_FLAKY", "pr checks,2")
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)
    waits: list[float] = []

    landed = land(repo.path, layers, Reviews(True), sleep=waits.append)

    assert [item.merged for item in landed] == [True]
    assert waits == [20, 20]


def test_polls_the_network_keeps_dropping_stop_the_wait_without_merging(
    github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_GH_FLAKY", "pr checks,9")
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)

    with pytest.raises(LandError, match=r"reading the checks on https://example\.test/pull/1 failed: .*HTTP 502"):
        land(repo.path, layers, Reviews(True), sleep=lambda _: None)

    assert github.merges_on_main() == []


def test_a_gh_call_that_hangs_is_stopped_at_the_time_limit_and_named(github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_GH_HANG", "api")
    monkeypatch.setattr(land_module, "GH_TIMEOUT_SECONDS", 0.3)
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)

    with pytest.raises(LandError, match=r"`gh api` did not finish within 0\.3 seconds"):
        land(repo.path, layers, Reviews(True), sleep=lambda _: None)

    assert github.branches() == ["main"]


def test_a_merge_github_refuses_is_reported_with_its_reason_and_the_pull_request_is_left_open(
    github: FakeGitHub, repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_GH_MERGE", "refuse")
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    kept(repo, layers)

    refusal = (
        "GitHub refused to merge https://example.test/pull/1: "
        'GraphQL: Repository rule violations found Required status check "matrix-jobs-gate" is expected. (mergePullRequest)'
    )
    with pytest.raises(LandError, match=re.escape(refusal)) as raised:
        land(repo.path, layers, Reviews(True), sleep=lambda _: None)

    assert [(item.url, item.merged) for item in raised.value.landed] == [("https://example.test/pull/1", False)]
    assert github.merges_on_main() == []


def move_base(repo: Repo, name: str = "elsewhere.txt", text: str = "someone else's change\n") -> None:
    """Merge a change of someone else's into `origin/main`, as one landing from another clone does."""
    (repo.path / name).write_text(text)
    git(repo.path, "add", "-A")
    git(repo.path, "commit", "-q", "-m", "docs: elsewhere")
    git(repo.path, "push", "-q", "origin", "main")


def test_a_base_that_moved_under_the_series_is_rebuilt_and_checked_again_and_the_series_lands(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    series = one_kept_series(repo, author, tmp_path)
    move_base(repo)
    capsys.readouterr()

    assert run(series, repo, "--land", "--yes") == 0

    captured = capsys.readouterr()
    assert "origin/main moved while the series was landing; rebuilding what is left on it and checking it again (1 of 2)" in captured.err
    assert "0001  merged  https://example.test/pull/1" in captured.out
    assert (github.file_on_main("a.txt"), github.file_on_main("elsewhere.txt")) == ("one", "someone else's change")
    assert not series.exists()


def test_no_rebuild_stops_at_a_moved_base_as_it_always_did(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    series = one_kept_series(repo, author, tmp_path)
    move_base(repo)
    capsys.readouterr()

    assert run(series, repo, "--land", "--yes", "--no-rebuild") == 1

    assert "origin/main has changed since pull request 0001 was built, and its change still applies" in capsys.readouterr().err
    assert github.merges_on_main() == []
    assert series.exists()


def test_a_base_the_series_conflicts_with_is_not_rebuilt(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    series = one_kept_series(repo, author, tmp_path)
    move_base(repo, "a.txt", "someone else's a\n")
    capsys.readouterr()

    assert run(series, repo, "--land", "--yes") == 1

    err = capsys.readouterr().err
    assert "its change now conflicts with it" in err
    assert "rebuilding" not in err
    assert github.merges_on_main() == []


def test_the_rebuilds_are_limited_and_what_merged_before_each_is_still_reported(repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch) -> None:
    layers = layers_of(("0001a", "write-one", author.patch("docs: write one", {"a.txt": "one\n"})))
    merged = [
        Landed(Pull("0001", "write-one", tuple(layers)), "https://example.test/pull/1", merged=True),
        Landed(Pull("0002", "write-two", tuple(layers)), "https://example.test/pull/2", merged=True),
    ]
    attempts = iter([[merged[0]], [merged[1]], []])
    replays: list[int] = []

    def moved(*_: object, **__: object) -> list[Landed]:
        error = BaseMoved("origin/main has changed")
        error.landed = next(attempts)
        raise error

    monkeypatch.setattr(cli, "land", moved)
    monkeypatch.setattr(cli, "replay", lambda *args, **kwargs: replays.append(1) or [])
    monkeypatch.setattr(cli, "keep", lambda *args: [])
    args = cli.build_parser().parse_args(["--repo", str(repo.path), "--check", f"{sys.executable} -c pass"])
    args.base = "origin/main"

    with pytest.raises(BaseMoved) as stopped:
        cli.land_rebuilding(args, layers, cli.terminal())

    assert len(replays) == cli.MAX_REBUILDS
    assert stopped.value.landed == merged[:2]
