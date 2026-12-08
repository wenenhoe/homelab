"""Replaying a series on a scratch worktree, and the command line around it."""

from __future__ import annotations

import base64
import re
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest
from _series_repo import Author, Repo, git, series_file
from land_series import __main__ as cli
from land_series.manifest import Layer, order_layers, parse_series
from land_series.replay import PULL_BASE, Check, ReplayError, TipCheck, replay, stopped_by
from land_series.review import Change, Stop

# Appends one line per run to the log: each named file's contents, with newlines shown as "/", so a test reads back the tree a check saw.
RECORD = (
    "import os, pathlib, sys\n"
    "text = (pathlib.Path(name).read_text().strip().replace(chr(10), '/') for name in sys.argv[1:])\n"
    "open(os.environ['LAND_LOG'], 'a').write(' '.join(text) + chr(10))\n"
)
FAIL = RECORD + "print('lint says no', file=sys.stderr)\nsys.exit(1)\n"


class Confirmations:
    """Answers the stop prompt with a fixed reply and remembers what it was asked, one list per time it was asked."""

    def __init__(self, answer: bool) -> None:
        self.answer = answer
        self.asked: list[list[tuple[str, list[str]]]] = []

    def __call__(self, stops: Sequence[Stop]) -> bool:
        self.asked.append([(stop.layer.id, [change.path for change in stop.changes]) for stop in stops])
        return self.answer


@pytest.fixture
def log(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The file the recording check appends a line to per run; absent until a check runs."""
    path = tmp_path_factory.mktemp("log") / "checks.log"
    monkeypatch.setenv("LAND_LOG", str(path))
    return path


def recording_check(*files: str, script: str = RECORD) -> Check:
    return Check((sys.executable, "-c", script, *files))


def layers_of(*patches: tuple[str, bytes]) -> list[Layer]:
    return order_layers(parse_series(series_file([(f"{layer_id} slug-{layer_id[:4]}", patch) for layer_id, patch in patches])))


def test_each_layer_is_checked_on_the_tree_the_layers_before_it_made(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(
        ("0001a", author.patch("docs: write one", {"a.txt": "one\n"})),
        ("0001b", author.patch("docs: write two", {"a.txt": "two\n"})),
    )
    main_before = git(repo.path, "rev-parse", "main")

    results = replay(repo.path, layers, [recording_check("a.txt")], Confirmations(False), base="main")

    assert log.read_text().splitlines() == ["one", "two"]
    assert [(result.layer.id, result.applied) for result in results] == [("0001a", True), ("0001b", True)]
    assert git(repo.path, "rev-parse", "main") == main_before
    assert len(repo.worktrees()) == 1


def test_layers_that_edit_what_a_view_is_written_from_apply_one_after_the_other(repo: Repo, author: Author, log: Path) -> None:
    """The views are not committed, so a series carries only their sources and no apply step has a view to reset."""
    layers = layers_of(
        ("0001a", author.patch("docs: add a note", {"one.txt": "one\n"})),
        ("0001b", author.patch("docs: add another note", {"two.txt": "two\n"})),
        ("0002a", author.patch("docs: reword an introduction", {"tools/doc_scripts/view_intros/decision-index.md": "# Index\n"})),
    )

    results = replay(repo.path, layers, [recording_check("one.txt")], Confirmations(True), base="main")

    assert [result.applied for result in results] == [True, True, True]
    assert log.read_text().splitlines() == ["one", "one", "one"]


def test_a_layer_already_in_the_base_is_skipped_and_the_ones_after_it_replay(repo: Repo, author: Author, log: Path) -> None:
    first = author.patch("docs: write one", {"a.txt": "one\n"})
    second = author.patch("docs: write two", {"a.txt": "two\n"})
    git(repo.path, "am", "--quiet", stdin=first)

    results = replay(repo.path, layers_of(("0001a", first), ("0002a", second)), [recording_check("a.txt")], Confirmations(False), base="main")

    assert [(result.layer.id, result.applied) for result in results] == [("0001a", False), ("0002a", True)]
    assert log.read_text().splitlines() == ["two"]


def test_a_failing_check_stops_the_replay_and_quotes_its_output(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(("0001a", author.patch("docs: one", {"a.txt": "one\n"})), ("0001b", author.patch("docs: two", {"a.txt": "two\n"})))

    with pytest.raises(ReplayError, match=r"(?s)commit 0001a fails `.*`:\nlint says no"):
        replay(repo.path, layers, [recording_check("a.txt", script=FAIL)], Confirmations(False), base="main")

    assert log.read_text().splitlines() == ["one"]
    assert len(repo.worktrees()) == 1


def test_a_checks_latest_output_is_shown_while_it_runs_and_erased_when_it_passes(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(("0001a", author.patch("docs: one", {"a.txt": "one\n"})))
    frames: list[list[str]] = []
    chatty = recording_check("a.txt", script=RECORD + "for step in range(8):\n    print(f'step {step}')\n")

    replay(repo.path, layers, [chatty], Confirmations(False), base="main", display=lambda lines: frames.append(list(lines)))

    assert frames[0] == ["commit 0001a: `" + str(chatty) + "`"]
    assert frames[-2][1:] == [f"  step {step}" for step in range(2, 8)]
    assert frames[-1] == []


def test_the_display_is_erased_before_a_failing_checks_output_is_reported(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(("0001a", author.patch("docs: one", {"a.txt": "one\n"})))
    frames: list[list[str]] = []

    with pytest.raises(ReplayError, match=r"(?s)fails `.*`:\nlint says no"):
        replay(repo.path, layers, [recording_check("a.txt", script=FAIL)], Confirmations(False), base="main", display=lambda lines: frames.append(list(lines)))

    assert frames[-1] == []
    assert frames[-2][-1] == "  lint says no"


def test_a_layer_that_does_not_apply_is_named_and_leaves_no_worktree(repo: Repo, author: Author, log: Path) -> None:
    author.patch("docs: write one", {"a.txt": "one\n"})
    second = author.patch("docs: write two", {"a.txt": "two\n"})

    with pytest.raises(ReplayError, match="commit 0001b does not apply on main"):
        replay(repo.path, layers_of(("0001b", second)), [recording_check("a.txt")], Confirmations(False), base="main")

    assert not log.exists()
    assert len(repo.worktrees()) == 1


def test_the_stop_list_is_asked_about_once_before_any_check_runs(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(
        ("0001a", author.patch("docs: one", {"a.txt": "one\n"})),
        ("0001b", author.patch("chore: change a tool", {"tools/run.py": "print()\n", "notes.txt": "n\n"})),
        ("0002a", author.patch("chore: change the packages", {"pyproject.toml": "[project]\n"})),
    )
    refusal = Confirmations(False)

    with pytest.raises(ReplayError, match=r"changes code the replay runs and was not confirmed: 0001b \(tools/run.py\); 0002a \(pyproject.toml\)"):
        replay(repo.path, layers, [recording_check("a.txt")], refusal, base="main")

    assert refusal.asked == [[("0001b", ["tools/run.py"]), ("0002a", ["pyproject.toml"])]]
    assert not log.exists()
    assert len(repo.worktrees()) == 1


def test_the_flagged_files_are_read_with_their_line_counts_and_diff(repo: Repo, author: Author) -> None:
    layers = layers_of(
        ("0001a", author.patch("chore: add a tool", {"tools/run.py": "one\ntwo\n"})),
        # An attribute in the series cannot turn the diff of a file under review into "Binary files differ".
        ("0001b", author.patch("chore: change it", {"tools/run.py": "one\nthree\nfour\n", ".gitattributes": "tools/** -diff\n", "a[1].txt": "x\n"})),
    )
    seen: list[Stop] = []

    replay(repo.path, layers, [], lambda stops: seen.extend(stops) or True, base="main")

    assert [stop.changes for stop in seen] == [(Change("tools/run.py", 2, 0),), (Change("tools/run.py", 2, 1),)]
    assert "-two\n+three\n+four\n" in seen[1].diff
    assert "a[1].txt" not in seen[1].diff


def test_a_confirmed_layer_on_the_stop_list_replays(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(("0001a", author.patch("chore: change a tool", {"tools/run.py": "print()\n"})))
    consent = Confirmations(True)

    results = replay(repo.path, layers, [recording_check("tools/run.py")], consent, base="main")

    assert consent.asked == [[("0001a", ["tools/run.py"])]]
    assert log.read_text().splitlines() == ["print()"]
    assert [(result.layer.id, result.applied) for result in results] == [("0001a", True)]
    assert git(repo.path, "log", "-1", "--format=%s", results[0].commit or "") == "chore: change a tool"


@pytest.mark.usefixtures("github")
def test_a_series_file_replays_and_keeps_a_branch_per_layer_from_the_command_line(
    repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    patch = author.patch("docs: write one", {"a.txt": "one\n"})
    series = tmp_path / "series.txt"
    series.write_bytes(series_file([("0001a write-one", patch)]))

    status = cli.main([str(series), "--repo", str(repo.path), "--no-fetch", "--check", f"{sys.executable} -c pass"])

    assert status == 0
    assert capsys.readouterr().out.splitlines() == [
        "0001a  kept as series/write-one  docs: write one",
        "Review the branches, then run again with --land to push them.",
    ]
    assert git(repo.path, "log", "-1", "--format=%s", "series/write-one") == "docs: write one"


def test_a_missing_git_is_reported_from_the_command_line_not_as_a_traceback(
    repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    series = tmp_path / "series.txt"
    series.write_bytes(series_file([("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))]))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))

    status = cli.main([str(series), "--repo", str(repo.path)])

    assert status == 1
    assert capsys.readouterr().err.splitlines() == ["land_series: `git` is not installed or is not on PATH"]


@pytest.mark.usefixtures("github")
def test_a_dry_run_replays_without_leaving_a_branch(repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    patch = author.patch("docs: write one", {"a.txt": "one\n"})
    series = tmp_path / "series.txt"
    series.write_bytes(series_file([("0001a write-one", patch)]))

    status = cli.main([str(series), "--repo", str(repo.path), "--no-fetch", "--dry-run", "--check", f"{sys.executable} -c pass"])

    assert status == 0
    assert capsys.readouterr().out.strip() == "0001a  replayed  docs: write one"
    assert git(repo.path, "branch", "--list", "series/*") == ""


def test_land_and_dry_run_together_are_refused(repo: Repo, tmp_path: Path) -> None:
    series = tmp_path / "series.txt"
    series.write_text("")

    with pytest.raises(SystemExit):
        cli.main([str(series), "--repo", str(repo.path), "--land", "--dry-run"])


@pytest.mark.usefixtures("github")
def test_a_failing_replay_exits_one_and_says_which_layer(repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    patch = author.patch("docs: write one", {"a.txt": "one\n"})
    series = tmp_path / "series.txt"
    series.write_bytes(series_file([("0001a write-one", patch)]))

    status = cli.main([str(series), "--repo", str(repo.path), "--no-fetch", "--check", f"{sys.executable} -c 'raise SystemExit(3)'"])

    assert status == 1
    assert "land_series: commit 0001a fails" in capsys.readouterr().err


@pytest.mark.usefixtures("github")
def test_with_no_terminal_a_stop_list_layer_is_refused(repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    patch = author.patch("chore: change a tool", {"tools/run.py": "print()\n"})
    series = tmp_path / "series.txt"
    series.write_bytes(series_file([("0001a change-tool", patch)]))

    status = cli.main([str(series), "--repo", str(repo.path), "--no-fetch", "--check", f"{sys.executable} -c pass"])

    assert status == 1
    assert "was not confirmed" in capsys.readouterr().err


def test_a_malformed_series_file_exits_one(repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    series = tmp_path / "series.txt"
    series.write_text("0001a one\n")

    status = cli.main([str(series), "--repo", str(repo.path), "--no-fetch"])

    assert status == 1
    assert "no patches" in capsys.readouterr().err


def test_fetch_brings_the_remote_base_up_to_date(repo: Repo, tmp_path_factory: pytest.TempPathFactory) -> None:
    clone = tmp_path_factory.mktemp("clone") / "work"
    git(clone.parent, "clone", "-q", str(repo.path), clone.name)
    (repo.path / "later.txt").write_text("later\n")
    git(repo.path, "add", "-A")
    git(repo.path, "commit", "-q", "-m", "docs: later")

    cli.fetch(clone, "origin/main")

    assert git(clone, "rev-parse", "origin/main") == git(repo.path, "rev-parse", "main")


def test_default_checks_are_the_scope_check_against_the_pull_requests_base_and_pre_commit() -> None:
    scope, hooks = cli.default_checks()

    assert scope.argv[-2:] == ("--base", PULL_BASE)
    assert scope.cwd == "tools"
    assert hooks.argv == ("pre-commit", "run", "--from-ref", "HEAD^", "--to-ref", "HEAD")


def test_every_hook_runs_over_every_file_once_per_pull_request_and_with_no_gate() -> None:
    (first,) = [tip for tip in cli.default_tip_checks() if tip.name == "pre-commit-hooks"]

    assert (first.name, first.gate, first.run.argv) == ("pre-commit-hooks", None, ("pre-commit", "run", "--all-files"))


def test_each_step_of_a_replay_is_reported(repo: Repo, author: Author) -> None:
    layers = order_layers(parse_series(series_file([("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))])))
    said: list[str] = []

    replay(repo.path, layers, [Check((sys.executable, "-c", "pass"))], lambda stops: False, base="main", progress=said.append)

    assert said[0] == "applying every commit before any check runs"
    assert said[1].startswith("commit 0001a: applying the patch on main")
    assert said[2].startswith("commit 0001a: running `")


def test_a_pull_request_with_some_of_its_commits_in_the_base_is_refused(repo: Repo, author: Author) -> None:
    first = author.patch("docs: write one", {"a.txt": "one\n"})
    second = author.patch("docs: write two", {"b.txt": "two\n"})
    git(repo.path, "am", "--quiet", stdin=first)

    with pytest.raises(ReplayError, match="pull request 0001 is partly in main"):
        replay(repo.path, layers_of(("0001a", first), ("0001b", second)), [], Confirmations(False), base="main")


def test_a_machine_without_a_committer_identity_is_named_before_anything_is_applied(repo: Repo, author: Author, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "EMAIL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "user.useConfigOnly")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "true")
    layers = layers_of(("0001a", author.patch("docs: write one", {"a.txt": "one\n"})))

    with pytest.raises(ReplayError, match="no committer identity"):
        replay(repo.path, layers, [], Confirmations(False), base="main")


def tool_series(author: Author, directory: Path) -> Path:
    series = directory / "tool.series"
    series.write_bytes(series_file([("0001a change-tool", author.patch("chore: change a tool", {"tools/run.py": "print()\n"}))]))
    return series


def test_accept_stops_lists_the_commits_on_the_stop_list_and_replays_them(
    repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    series = tool_series(author, tmp_path)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)

    status = cli.main([str(series), "--repo", str(repo.path), "--no-fetch", "--base", "refs/heads/main", "--dry-run", "--accept-stops", "--check", "true"])

    assert status == 0
    out = capsys.readouterr().out
    assert "    +1 -0  tools/run.py\n\nAccepted by --accept-stops.\n" in out
    assert "0001a  replayed  chore: change a tool" in out


@pytest.mark.parametrize("flags", [[], ["--land"], ["--land", "--yes"]], ids=["a replay that keeps branches", "--land", "--land --yes"])
def test_accept_stops_is_refused_without_a_dry_run(repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str], flags: list[str]) -> None:
    with pytest.raises(SystemExit):
        cli.main([str(tool_series(author, tmp_path)), "--repo", str(repo.path), "--accept-stops", *flags])

    assert "only taken with --dry-run" in capsys.readouterr().err


def as_base64(patch: bytes) -> bytes:
    """The same message with its body sent as base64, which `git am` decodes and a reader of the file cannot read."""
    head, _, body = patch.partition(b"\n\n")
    declared = b"\nMIME-Version: 1.0\nContent-Type: text/plain; charset=UTF-8\nContent-Transfer-Encoding: base64"
    return head + declared + b"\n\n" + base64.encodebytes(body)


def without_diff_git_lines(patch: bytes) -> bytes:
    """The same change with only `---` and `+++` file headers, which `git apply` still reads."""
    return re.sub(rb"^(diff --git |index |new file mode ).*\n", b"", patch, flags=re.MULTILINE)


def with_quoted_paths(patch: bytes) -> bytes:
    """The same change with each path in its headers C-quoted, `t` of `tools/` as an octal escape."""
    return re.sub(rb"([ab])/t(ools/\S+)", lambda found: b'"' + found[1] + b"/\\164" + found[2] + b'"', patch)


@pytest.mark.parametrize("disguise", [as_base64, without_diff_git_lines, with_quoted_paths], ids=["a base64 body", "no diff --git line", "a quoted path"])
def test_a_layer_is_stopped_by_what_git_applies_however_its_patch_is_written(repo: Repo, author: Author, log: Path, disguise: Callable[[bytes], bytes]) -> None:
    layers = layers_of(("0001a", disguise(author.patch("chore: change a tool", {"tools/run.py": "print()\n"}))))
    refusal = Confirmations(False)

    with pytest.raises(ReplayError, match=r"was not confirmed: 0001a \(tools/run.py\)"):
        replay(repo.path, layers, [recording_check("tools/run.py")], refusal, base="main")

    assert refusal.asked == [[("0001a", ["tools/run.py"])]]
    assert not log.exists()


def test_a_confirmed_layer_with_a_disguised_patch_replays(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(("0001a", as_base64(author.patch("chore: change a tool", {"tools/run.py": "print()\n"}))))

    results = replay(repo.path, layers, [recording_check("tools/run.py")], Confirmations(True), base="main")

    assert log.read_text().splitlines() == ["print()"]
    assert [result.applied for result in results] == [True]


def test_no_hook_runs_while_a_layer_is_applied(repo: Repo, author: Author, tmp_path: Path) -> None:
    marker = tmp_path / "hook-ran"
    repo.install_hook("pre-applypatch", f"touch {marker}\n")
    repo.install_hook("post-applypatch", f"touch {marker}\n")
    layers = layers_of(("0001a", author.patch("docs: write one", {"a.txt": "one\n"})))

    replay(repo.path, layers, [], Confirmations(False), base="main")

    assert not marker.exists()


def test_a_layer_that_does_not_apply_is_reported_before_the_stop_list_is_asked(repo: Repo, author: Author) -> None:
    author.patch("docs: one", {"a.txt": "one\n"})
    second = author.patch("chore: change a tool", {"a.txt": "two\n", "tools/run.py": "print()\n"})
    refusal = Confirmations(False)

    with pytest.raises(ReplayError, match="commit 0001b does not apply"):
        replay(repo.path, layers_of(("0001b", second)), [], refusal, base="main")

    assert refusal.asked == []


@pytest.mark.parametrize(
    ("paths", "expected"),
    [
        pytest.param(["docs/x.md"], [], id="a doc"),
        pytest.param([".githooks/post-merge"], [".githooks/post-merge"], id="a hook"),
        pytest.param([".pre-commit-config.yaml"], [".pre-commit-config.yaml"], id="the pre-commit config link"),
        pytest.param(
            [".config/.pre-commit-config.yaml", ".config/zizmor.yml"], [".config/.pre-commit-config.yaml", ".config/zizmor.yml"], id="the config directory"
        ),
        pytest.param([".github/workflows/pr-checks.yml"], [".github/workflows/pr-checks.yml"], id="a workflow"),
        pytest.param([".github/actions/setup/action.yml"], [".github/actions/setup/action.yml"], id="an action"),
        pytest.param([".claude/settings.json"], [".claude/settings.json"], id="coding agent settings"),
        pytest.param(["tools/doc_scripts/x.py"], ["tools/doc_scripts/x.py"], id="a tool"),
        pytest.param(["pyproject.toml", "uv.lock"], ["pyproject.toml", "uv.lock"], id="the dependencies"),
        pytest.param(["tools/x y.md"], ["tools/x y.md"], id="a path with a space"),
        pytest.param(["docs/toolsy.md", "docs/.config/x", "docs/.claude/x"], [], id="names that only contain a listed one"),
    ],
)
def test_the_stop_list_names_the_paths_on_it(paths: list[str], expected: list[str]) -> None:
    assert stopped_by(paths) == expected


# Appends the files that changed between the check's first argument and HEAD, comma-joined, one line per run.
CHANGED_SINCE_BASE = (
    "import os, subprocess, sys\n"
    "names = subprocess.run(['git', 'diff', '--name-only', sys.argv[1], 'HEAD'], capture_output=True, text=True, check=True).stdout.split()\n"
    "open(os.environ['LAND_LOG'], 'a').write(','.join(names) + chr(10))\n"
)


def test_a_check_naming_the_pull_request_base_sees_only_that_pull_requests_commits(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(
        ("0001a", author.patch("docs: write a", {"a.txt": "a\n"})),
        ("0001b", author.patch("docs: write b", {"b.txt": "b\n"})),
        ("0002a", author.patch("docs: write c", {"c.txt": "c\n"})),
    )

    replay(repo.path, layers, [recording_check(PULL_BASE, script=CHANGED_SINCE_BASE)], Confirmations(False), base="main")

    assert log.read_text().splitlines() == ["a.txt", "a.txt,b.txt", "c.txt"]


def test_the_base_of_the_first_pull_request_applied_is_the_base_when_the_ones_before_it_are_already_in_it(repo: Repo, author: Author, log: Path) -> None:
    first = author.patch("docs: write a", {"a.txt": "a\n"})
    second = author.patch("docs: write b", {"b.txt": "b\n"})
    git(repo.path, "am", "--quiet", stdin=first)

    results = replay(
        repo.path, layers_of(("0001a", first), ("0002a", second)), [recording_check(PULL_BASE, script=CHANGED_SINCE_BASE)], Confirmations(False), base="main"
    )

    assert [result.applied for result in results] == [False, True]
    assert log.read_text().splitlines() == ["b.txt"]


def test_a_commit_that_widens_a_scope_and_one_that_uses_it_in_the_same_pull_request_share_one_base(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(
        ("0001a", author.patch("docs: widen", {"scope.txt": "a b\n"})),
        ("0001b", author.patch("docs: use", {"b.txt": "b\n"})),
    )

    replay(repo.path, layers, [recording_check(PULL_BASE, script=CHANGED_SINCE_BASE)], Confirmations(False), base="main")

    assert log.read_text().splitlines() == ["scope.txt", "b.txt,scope.txt"]


# A gate and a run command that stand in for the filter and the unit tests: the gate reads `gate.txt` from the tree, the run appends a line to the log.
RECORD_RANGE = (
    "import os, subprocess, sys\n"
    "names = subprocess.run(['git', 'diff', '--name-only', sys.argv[1], 'HEAD'], capture_output=True, text=True, check=True).stdout.split()\n"
    "open(os.environ['LAND_LOG'], 'a').write(','.join(names) + chr(10))\n"
    "print('python_unit_tests=false')\n"
)
GATE = "import pathlib\nprint('python_unit_tests=' + pathlib.Path('gate.txt').read_text().strip())\n"
RUN = "import os, pathlib\nopen(os.environ['LAND_LOG'], 'a').write(pathlib.Path('a.txt').read_text().strip() + chr(10))\n"


def tip_check(run_script: str = RUN, gate_script: str = GATE, name: str = "") -> TipCheck:
    return TipCheck(Check((sys.executable, "-c", gate_script)), Check((sys.executable, "-c", run_script)), name)


def test_a_tip_check_runs_once_per_pull_request_on_its_last_commit(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(
        ("0001a", author.patch("docs: write a", {"a.txt": "one\n", "gate.txt": "true\n"})),
        ("0001b", author.patch("docs: write b", {"a.txt": "two\n"})),
        ("0002a", author.patch("docs: write c", {"a.txt": "three\n"})),
    )

    replay(repo.path, layers, [], Confirmations(False), base="main", tip_checks=[tip_check()])

    assert log.read_text().splitlines() == ["two", "three"]


def test_a_tip_check_with_no_gate_runs_on_the_last_commit_of_every_pull_request(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(
        ("0001a", author.patch("docs: write a", {"a.txt": "one\n", "gate.txt": "false\n"})),
        ("0001b", author.patch("docs: write b", {"a.txt": "two\n"})),
        ("0002a", author.patch("docs: write c", {"a.txt": "three\n"})),
    )
    ungated = TipCheck(None, Check((sys.executable, "-c", RUN)), "secret-scan")

    replay(repo.path, layers, [], Confirmations(False), base="main", tip_checks=[ungated])

    assert log.read_text().splitlines() == ["two", "three"]


def test_a_tip_check_whose_gate_is_false_is_skipped_and_says_so(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(("0001a", author.patch("docs: write a", {"a.txt": "one\n", "gate.txt": "false\n"})))
    said: list[str] = []

    replay(repo.path, layers, [], Confirmations(False), base="main", progress=said.append, tip_checks=[tip_check()])

    assert not log.exists()
    assert any("skipped, CI would not run it" in line for line in said)


def test_a_failing_tip_check_stops_the_replay_on_the_commit_and_quotes_its_output(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(
        ("0001a", author.patch("docs: write a", {"a.txt": "one\n", "gate.txt": "true\n"})),
        ("0002a", author.patch("docs: write b", {"a.txt": "two\n"})),
    )
    failing = tip_check("import sys\nprint('3 failed', file=sys.stderr)\nsys.exit(1)\n")

    with pytest.raises(ReplayError, match=r"(?s)commit 0001a fails `.*`:\n3 failed"):
        replay(repo.path, layers, [], Confirmations(False), base="main", tip_checks=[failing])

    assert len(repo.worktrees()) == 1


def test_a_tip_check_that_this_machine_cannot_run_is_reported_as_not_run_and_the_replay_goes_on(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(
        ("0001a", author.patch("docs: write a", {"a.txt": "one\n", "gate.txt": "true\n"})),
        ("0002a", author.patch("docs: write b", {"a.txt": "two\n"})),
    )
    cannot = tip_check("import sys\nprint('looking')\nprint('unavailable: Google Chrome is not installed')\nsys.exit(75)\n", name="doc-site")
    said: list[str] = []

    results = replay(repo.path, layers, [], Confirmations(False), base="main", progress=said.append, tip_checks=[cannot])

    assert [result.applied for result in results] == [True, True]
    assert "commit 0001a: not run: doc-site: Google Chrome is not installed" in said


def test_a_tip_check_with_no_reason_for_being_unavailable_says_so(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(("0001a", author.patch("docs: write a", {"a.txt": "one\n", "gate.txt": "true\n"})))
    said: list[str] = []

    replay(
        repo.path, layers, [], Confirmations(False), base="main", progress=said.append, tip_checks=[tip_check("import sys\nsys.exit(75)\n", name="doc-site")]
    )

    assert "commit 0001a: not run: doc-site: it did not say what" in said


@pytest.mark.parametrize("gate_script", ["import sys\nsys.exit(1)\n", "print('unrelated')\n"], ids=["exits non-zero", "prints no verdict"])
def test_a_gate_that_cannot_decide_stops_the_replay_instead_of_skipping_the_tests(repo: Repo, author: Author, log: Path, gate_script: str) -> None:
    layers = layers_of(("0001a", author.patch("docs: write a", {"a.txt": "one\n"})))

    with pytest.raises(ReplayError, match="cannot tell whether"):
        replay(repo.path, layers, [], Confirmations(False), base="main", tip_checks=[tip_check(gate_script=gate_script)])

    assert not log.exists()


def test_the_gate_sees_the_range_from_the_pull_requests_base_to_its_last_commit(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(
        ("0001a", author.patch("docs: write a", {"a.txt": "a\n"})),
        ("0002a", author.patch("docs: write b", {"b.txt": "b\n"})),
        ("0002b", author.patch("docs: write c", {"c.txt": "c\n"})),
    )
    gate = TipCheck(
        Check((sys.executable, "-c", RECORD_RANGE, PULL_BASE)),
        Check((sys.executable, "-c", "pass")),
    )

    replay(repo.path, layers, [], Confirmations(False), base="main", tip_checks=[gate])

    assert log.read_text().splitlines() == ["a.txt", "b.txt,c.txt"]


def test_the_default_tip_check_runs_the_unit_tests_as_ci_does_when_the_filter_is_true() -> None:
    (tip,) = [check for check in cli.default_tip_checks() if check.name == "python-unit-tests"]

    assert tip.gate.argv[-3:] == ("--base", PULL_BASE, "python_unit_tests")
    assert tip.gate.cwd == "tools"
    assert tip.run.argv[:4] == ("uv", "run", "pytest", "ansible/tests/")
    assert "tools/tests/" in tip.run.argv


def test_a_command_line_check_replaces_the_default_tip_checks(repo: Repo, author: Author, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    series = tmp_path / "series.txt"
    series.write_bytes(series_file([("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))]))
    seen: list[object] = []
    monkeypatch.setattr(cli, "replay", lambda *args, **kwargs: seen.append(kwargs["tip_checks"]) or [])

    cli.main([str(series), "--repo", str(repo.path), "--no-fetch", "--dry-run", "--check", f"{sys.executable} -c pass"])
    cli.main([str(series), "--repo", str(repo.path), "--no-fetch", "--dry-run"])

    assert seen[0] == []
    assert {"pre-commit-hooks", "python-unit-tests"} <= {tip.name for tip in seen[1]}


def covering(covers: Check | None) -> TipCheck:
    return TipCheck(None, Check((sys.executable, "-c", "pass")), "hooks", covers=covers)


def test_a_per_commit_check_a_tip_check_covers_is_skipped_for_a_pull_request_of_one_commit_only(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(
        ("0001a", author.patch("docs: write a", {"a.txt": "one\n"})),
        ("0001b", author.patch("docs: write b", {"a.txt": "two\n"})),
        ("0002a", author.patch("docs: write c", {"a.txt": "three\n"})),
    )
    per_commit = recording_check("a.txt")
    said: list[str] = []

    replay(repo.path, layers, [per_commit], Confirmations(False), base="main", progress=said.append, tip_checks=[covering(per_commit)])

    assert log.read_text().splitlines() == ["one", "two"]
    assert any(line.startswith("commit 0002a: `") and "skipped, the pull request's only commit gets the check over every file next" in line for line in said)


def test_a_check_no_tip_check_covers_runs_on_a_pull_request_of_one_commit(repo: Repo, author: Author, log: Path) -> None:
    layers = layers_of(("0001a", author.patch("docs: write a", {"a.txt": "one\n"})))

    replay(repo.path, layers, [recording_check("a.txt")], Confirmations(False), base="main", tip_checks=[covering(None)])

    assert log.read_text().splitlines() == ["one"]


def test_the_default_hooks_over_every_file_cover_the_hooks_over_a_commit() -> None:
    covered = {tip.covers for tip in cli.default_tip_checks() if tip.covers is not None}

    assert covered == {cli.COMMIT_HOOKS}
    assert cli.COMMIT_HOOKS in cli.default_checks()
