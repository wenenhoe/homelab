"""`--land` on its own: replay, ask about each pull request, then land; a replay run beforehand makes the same asks."""

from __future__ import annotations

import builtins
import io
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest
from _series_github import FakeGitHub
from _series_repo import Author, Repo, git, series_file
from land_series import __main__ as cli
from land_series.kept import approve, is_approved, keep, kept_tip, rebase
from land_series.manifest import Pull, group_pulls, order_layers, parse_series
from land_series.replay import replay
from land_series.runs import ANSWERS, EventLog, Recorder, attach


@pytest.fixture(autouse=True)
def no_pre_commit_on_push(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "default_push_checks", list)


class Reviews:
    """Stands in for the question about a push: answers from a list, then refuses, and remembers what it was shown."""

    def __init__(self, *answers: bool) -> None:
        self.answers = list(answers)
        self.asked: list[tuple[str, list[str], list[str]]] = []

    def __call__(self, pull: Pull, lines: Sequence[str], command: Sequence[str], cwd: Path) -> bool:
        self.asked.append((pull.number, list(lines), list(command)))
        return self.answers.pop(0) if self.answers else False


def run(series: Path, repo: Repo, *flags: str) -> int:
    return cli.main([str(series), "--repo", str(repo.path), "--check", f"{sys.executable} -c pass", *flags])


def write_two(author: Author, directory: Path) -> Path:
    series = directory / "two.series"
    series.write_bytes(
        series_file(
            [
                ("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"})),
                ("0002a write-two", author.patch("docs: write two", {"b.txt": "two\n"})),
            ]
        )
    )
    return series


def test_land_on_its_own_replays_asks_about_each_pull_request_and_lands_them(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    series = write_two(author, tmp_path)
    reviews = Reviews(True, True)
    monkeypatch.setattr(cli, "ask_review", reviews)
    monkeypatch.setattr(cli, "ask_merge", lambda pull, url, advice: True)

    assert run(series, repo, "--land") == 0

    captured = capsys.readouterr()
    assert "checked 2 commits" in captured.err
    assert [number for number, _, _ in reviews.asked] == ["0001", "0002"]
    assert "Pull request 0001 (docs: write one) is built as series/write-one; its local checks passed." in reviews.asked[0][1]
    assert github.merges_on_main() == ["Merge pull request #2", "Merge pull request #1"]
    assert not series.exists()


def test_a_refused_review_pushes_nothing_and_is_asked_again_next_time(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    series = write_two(author, tmp_path)
    monkeypatch.setattr(cli, "ask_review", Reviews(True, False))

    assert run(series, repo, "--land") == 1

    assert "pull request 0002 was not approved for a push; series/write-two stays as built, and `--land` asks again" in capsys.readouterr().err
    assert not github.state_file.exists()
    assert git(repo.path, "branch", "--list", "series/*").split() == ["series/write-one", "series/write-two"]
    again = Reviews(True)
    monkeypatch.setattr(cli, "ask_review", again)
    monkeypatch.setattr(cli, "ask_merge", lambda pull, url, advice: True)

    assert run(series, repo, "--land") == 0

    assert [number for number, _, _ in again.asked] == ["0002"]
    assert github.merges_on_main() == ["Merge pull request #2", "Merge pull request #1"]


def test_a_branch_replayed_beforehand_is_asked_about_once_and_not_replayed_again(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    series = write_two(author, tmp_path)
    assert run(series, repo) == 0
    capsys.readouterr()
    reviews = Reviews(True, True)
    monkeypatch.setattr(cli, "ask_review", reviews)
    monkeypatch.setattr(cli, "ask_merge", lambda pull, url, advice: False)

    assert run(series, repo, "--land") == 1

    captured = capsys.readouterr()
    assert "checked" not in captured.err
    assert len(reviews.asked) == 2
    assert "stopped before merging pull request 0001" in captured.err
    monkeypatch.setattr(cli, "ask_review", Reviews())
    monkeypatch.setattr(cli, "ask_merge", lambda pull, url, advice: True)

    assert run(series, repo, "--land") == 0

    assert github.merges_on_main() == ["Merge pull request #2", "Merge pull request #1"]


def test_yes_asks_nothing_about_a_push(github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    series = write_two(author, tmp_path)
    monkeypatch.setattr(cli, "ask_review", pytest.fail)

    assert run(series, repo, "--land", "--yes") == 0

    assert github.merges_on_main() == ["Merge pull request #2", "Merge pull request #1"]


def test_the_clones_review_command_is_given_the_branch_and_the_commit_it_was_built_on(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    series = write_two(author, tmp_path)
    git(repo.path, "config", "--local", "land-series.review-command", "git log -p {base}..{branch}")
    reviews = Reviews(False)
    monkeypatch.setattr(cli, "ask_review", reviews)

    assert run(series, repo, "--land") == 1

    (_, lines, command) = reviews.asked[0]
    assert command == ["git", "log", "-p", f"{git(repo.path, 'rev-parse', 'origin/main')}..series/write-one"]
    assert not any("Read it with" in line for line in lines)


def test_without_a_review_command_the_prompt_says_how_to_read_the_branch(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    series = write_two(author, tmp_path)
    reviews = Reviews(False)
    monkeypatch.setattr(cli, "ask_review", reviews)

    assert run(series, repo, "--land") == 1

    (_, lines, command) = reviews.asked[0]
    assert command == []
    assert any(line.startswith("  Read it with: git log -p ") and "..series/write-one" in line for line in lines)


def test_the_terminal_refuses_a_review_it_cannot_ask(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO())

    assert cli.ask_review(Pull("0001", "write-one", ()), ["a line"], [], tmp_path) is False


def test_r_on_the_terminal_runs_the_review_command_and_asks_again(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    replies = iter(["r", "r", "yes"])
    prompts: list[str] = []
    monkeypatch.setattr(sys, "stdin", type("Tty", (io.StringIO,), {"isatty": lambda self: True})())
    monkeypatch.setattr(builtins, "input", lambda prompt: prompts.append(prompt) or next(replies))
    marker = tmp_path / "marker"
    command = [sys.executable, "-c", f"open({str(marker)!r}, 'a').write('x')"]

    assert cli.ask_review(Pull("0001", "write-one", ()), ["a line"], command, tmp_path) is True

    assert marker.read_text() == "xx"
    assert prompts == ["Review it (r opens the review command), then type 'yes' to push: "] * 3
    assert capsys.readouterr().out == "a line\n"


def kept_pull(repo: Repo, author: Author, directory: Path) -> Pull:
    patch = author.patch("docs: write one", {"a.txt": "one\n"})
    layers = order_layers(parse_series(series_file([("0001a write-one", patch)])))
    keep(repo.path, replay(repo.path, layers, [], lambda stops: False))
    return group_pulls(layers)[0]


@pytest.mark.usefixtures("github")
def test_an_approval_belongs_to_the_branch_as_built_and_survives_a_move_onto_the_base(repo: Repo, author: Author, tmp_path: Path) -> None:
    pull = kept_pull(repo, author, tmp_path)
    assert not is_approved(repo.path, pull)

    approve(repo.path, pull)
    first, tip = kept_tip(repo.path, pull)
    (repo.path / "elsewhere.txt").write_text("x\n")
    git(repo.path, "add", "-A")
    git(repo.path, "commit", "-q", "-m", "docs: elsewhere")
    git(repo.path, "push", "-q", "origin", "main")
    rebase(repo.path, pull, first, tip, "origin/main")

    assert is_approved(repo.path, pull)
    layers = order_layers(parse_series(series_file([("0001a write-one", author.patch("docs: write other", {"c.txt": "c\n"}))])))
    assert not is_approved(repo.path, group_pulls(layers)[0])


def test_an_attach_runs_the_review_command_on_r_and_writes_the_answer(tmp_path: Path) -> None:
    directory = tmp_path / "20261208-010203-abcd"
    (directory / ANSWERS).mkdir(parents=True)
    marker = tmp_path / "marker"
    command = [sys.executable, "-c", f"open({str(marker)!r}, 'a').write('x')"]
    recorder = Recorder(directory)
    recorder.log.append("ask", n=1, kind="review", text=["Pull request 0001 is built as series/write-one."], command=command, cwd=str(tmp_path))
    recorder.end(0)
    replies = iter(["r", "yes"])
    prompts: list[str] = []
    stream, stdout = io.StringIO(), io.StringIO()

    attach(directory, stream, stdout, answer=lambda prompt: prompts.append(prompt) or next(replies), remove=False)

    assert marker.read_text() == "x"
    assert prompts == ["Review it (r opens the review command), then type 'yes' to push: "] * 2
    assert (directory / ANSWERS / "1").read_text() == "yes"
    assert [event["n"] for event in EventLog(directory).read()[0] if event["t"] == "answer"] == [1]


def test_a_recorded_review_asks_with_the_command_and_waits_for_the_answer(tmp_path: Path) -> None:
    directory = tmp_path / "run"
    (directory / ANSWERS).mkdir(parents=True)
    recorder = Recorder(directory, sleep=lambda _: (directory / ANSWERS / "1").write_text("no"))

    assert recorder.ask_review(Pull("0001", "write-one", ()), ["a line"], ["lazygit"], tmp_path) is False

    (ask,) = [event for event in EventLog(directory).read()[0] if event["t"] == "ask"]
    assert (ask["kind"], ask["text"], ask["command"], ask["cwd"]) == ("review", ["a line"], ["lazygit"], str(tmp_path))
