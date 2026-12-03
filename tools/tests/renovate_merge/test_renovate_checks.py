import subprocess
from pathlib import Path

import pytest
from _renovate_github import FakeGitHub
from renovate_merge import __main__ as cli
from renovate_merge import checks

MANIFEST = """\
checks:
  - name: validate
  - name: mermaid-check
    paths: ["**/*.md", "tools/doc_checks/**", ".github/workflows/mermaid-check.yml"]
  - name: renovate-config
    paths: [".github/renovate.json5", "tools/renovate/**"]
"""


def test_a_manifest_is_read_into_its_checks() -> None:
    assert checks.parse(MANIFEST) == (
        checks.Check("validate"),
        checks.Check("mermaid-check", ("**/*.md", "tools/doc_checks/**", ".github/workflows/mermaid-check.yml")),
        checks.Check("renovate-config", (".github/renovate.json5", "tools/renovate/**")),
    )


@pytest.mark.parametrize(
    ("text", "complaint"),
    [
        pytest.param("checks: []", "at least one check", id="empty"),
        pytest.param("- validate", "a mapping with one key", id="list"),
        pytest.param("checks: [validate]", "each check is a mapping", id="bare-name"),
        pytest.param("checks: [{name: validate, when: always}]", "each check is a mapping", id="unknown-key"),
        pytest.param("checks: [{name: ''}]", "each check is a mapping", id="blank-name"),
        pytest.param("checks: [{name: a, paths: '**'}]", "must be a list of patterns", id="paths-not-a-list"),
        pytest.param("checks: [{name: a, paths: ['!docs/**']}]", "none empty or starting with `!`", id="negation"),
        pytest.param("checks: [{name: a, paths: ['']}]", "none empty or starting with `!`", id="empty-pattern"),
        pytest.param("checks: [{name: a}, {name: a}]", "names a check twice: a", id="duplicate"),
        pytest.param("checks: [", "is not YAML", id="not-yaml"),
        pytest.param("checks: [{name: a}]\nextra: 1", "a mapping with one key", id="extra-key"),
    ],
)
def test_a_manifest_that_cannot_be_used_is_refused(text: str, complaint: str) -> None:
    with pytest.raises(checks.ManifestError, match=complaint):
        checks.parse(text)


@pytest.mark.parametrize(
    ("patterns", "files", "needed"),
    [
        pytest.param((), ["anything"], True, id="no-paths-is-always"),
        pytest.param((), [], True, id="no-paths-and-no-files"),
        pytest.param(("**/*.md",), ["README.md"], True, id="recursive-glob-matches-the-root"),
        pytest.param(("**/*.md",), ["docs/a/b.md"], True, id="recursive-glob-matches-a-nested-file"),
        pytest.param(("*.md",), ["docs/a.md"], False, id="star-does-not-cross-a-directory"),
        pytest.param(("tools/doc_checks/**",), ["tools/doc_checks/x.py"], True, id="directory-glob"),
        pytest.param(("tools/doc_checks/**",), ["tools/other/x.py"], False, id="other-directory"),
        pytest.param((".github/workflows/mermaid-check.yml",), [".github/workflows/mermaid-check.yml"], True, id="exact-path"),
        pytest.param((".github/workflows/mermaid-check.yml",), [".github/workflows/validate.yml"], False, id="other-workflow"),
        pytest.param(("**/*.md", "tools/**"), ["a.py", "tools/x"], True, id="any-pattern-and-any-file"),
        pytest.param(("**/*.md",), [], False, id="paths-but-no-files"),
    ],
)
def test_a_check_is_needed_when_a_changed_file_matches(patterns: tuple[str, ...], files: list[str], needed: bool) -> None:
    assert checks.Check("c", patterns).needed(files) is needed


def test_each_pull_request_needs_the_checks_its_files_call_for() -> None:
    manifest = checks.parse(MANIFEST)

    assert checks.required_for(manifest, ["uv.lock"]) == {"validate"}
    assert checks.required_for(manifest, ["docs/a.md", "uv.lock"]) == {"validate", "mermaid-check"}
    assert checks.required_for(manifest, [".github/renovate.json5", "tools/doc_checks/x.py"]) == {"validate", "mermaid-check", "renovate-config"}


def git(path: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)


def clone_of_origin(tmp_path: Path, manifest: str | None, base: str = "maintenance") -> Path:
    """A clone whose `origin` has `base`, with the manifest on it when given."""
    origin = tmp_path / "origin"
    subprocess.run(["git", "init", "-q", "-b", base, str(origin)], check=True)
    (origin / "README").write_text("x")
    if manifest is not None:
        (origin / ".github").mkdir()
        (origin / checks.MANIFEST).write_text(manifest)
    git(origin, "add", "-A")
    git(origin, "commit", "-q", "-m", "init")
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True)
    return clone


def test_the_manifest_is_read_from_the_base_branch_on_origin(tmp_path: Path) -> None:
    clone = clone_of_origin(tmp_path, MANIFEST)
    (clone / checks.MANIFEST).write_text("checks: [{name: edited-in-the-working-tree}]")

    assert [check.name for check in checks.load(clone, "maintenance") or ()] == ["validate", "mermaid-check", "renovate-config"]


def test_a_manifest_pushed_to_origin_since_the_clone_is_fetched(tmp_path: Path) -> None:
    clone = clone_of_origin(tmp_path, "checks: [{name: old}]")
    origin = tmp_path / "origin"
    (origin / checks.MANIFEST).write_text("checks: [{name: new}]")
    git(origin, "commit", "-q", "-am", "change")

    assert [check.name for check in checks.load(clone, "maintenance") or ()] == ["new"]


def test_a_base_without_a_manifest_has_none(tmp_path: Path) -> None:
    assert checks.load(clone_of_origin(tmp_path, None), "maintenance") is None


def test_outside_a_repository_there_is_no_manifest(tmp_path: Path) -> None:
    assert checks.load(tmp_path, "maintenance") is None


def test_a_manifest_that_cannot_be_parsed_stops_the_load(tmp_path: Path) -> None:
    with pytest.raises(checks.ManifestError, match="at least one check"):
        checks.load(clone_of_origin(tmp_path, "checks: []"), "maintenance")


def test_when_origin_cannot_be_fetched_the_copy_already_held_is_read(tmp_path: Path) -> None:
    clone = clone_of_origin(tmp_path, MANIFEST)
    (tmp_path / "origin").rename(tmp_path / "gone")
    said: list[str] = []

    assert checks.load(clone, "maintenance", said.append) is not None
    assert "could not fetch origin/maintenance, reading the copy already held" in said[0]


@pytest.fixture
def rulesets_unserved(github: FakeGitHub) -> None:
    state = github.state()
    state["rules_error"] = "HTTP 403"
    github.save(state)


def merge_args(clone: Path, *more: str) -> list[str]:
    return ["merge", str(clone / ".git" / "renovate-merge" / "summary.json"), "--repo", str(clone), "--yes", *more]


def test_each_pull_request_waits_for_the_checks_its_files_need(github: FakeGitHub, tmp_path: Path, rulesets_unserved: None) -> None:
    only_validate = [[["validate", "pass"]]]
    github.add_pull(files=["uv.lock"], checks=only_validate)
    github.add_pull(files=["docs/a.md"], checks=[[["validate", "pass"], ["mermaid-check", "pass"]]])
    clone = clone_of_origin(tmp_path, MANIFEST)
    assert cli.main(["summary", "--repo", str(clone)]) == 0

    assert cli.main(merge_args(clone)) == 0

    assert github.merged() == [1, 2]


def test_a_check_the_files_call_for_and_the_pull_request_lacks_leaves_it_open(
    github: FakeGitHub, tmp_path: Path, rulesets_unserved: None, capsys: pytest.CaptureFixture[str]
) -> None:
    github.add_pull(files=["docs/a.md"], checks=[[["validate", "pass"]]])
    clone = clone_of_origin(tmp_path, MANIFEST)
    assert cli.main(["summary", "--repo", str(clone)]) == 0
    capsys.readouterr()

    assert cli.main(merge_args(clone, "--dry-run")) == 0

    assert "#1  not merged: dry run: checks still to pass: mermaid-check" in capsys.readouterr().out
    assert github.merged() == []


def test_a_renamed_file_counts_under_its_old_name_too(github: FakeGitHub, tmp_path: Path, rulesets_unserved: None, capsys: pytest.CaptureFixture[str]) -> None:
    github.add_pull(files=["notes.txt", "old/a.md"], checks=[[["validate", "pass"]]])
    clone = clone_of_origin(tmp_path, MANIFEST)
    assert cli.main(["summary", "--repo", str(clone)]) == 0
    capsys.readouterr()

    assert cli.main(merge_args(clone, "--dry-run")) == 0

    assert "checks still to pass: mermaid-check" in capsys.readouterr().out


def test_the_checks_named_on_the_command_line_win_over_the_manifest(github: FakeGitHub, tmp_path: Path) -> None:
    github.add_pull(files=["docs/a.md"], checks=[[["lint", "pass"]]])
    clone = clone_of_origin(tmp_path, MANIFEST)
    assert cli.main(["summary", "--repo", str(clone)]) == 0

    assert cli.main(merge_args(clone, "--require-check", "lint")) == 0

    assert github.merged() == [1]


def test_the_manifest_wins_over_the_rulesets(github: FakeGitHub, tmp_path: Path) -> None:
    github.add_pull(files=["uv.lock"], checks=[[["validate", "pass"]]])
    clone = clone_of_origin(tmp_path, MANIFEST)
    assert cli.main(["summary", "--repo", str(clone)]) == 0

    assert cli.main(merge_args(clone)) == 0

    assert github.merged() == [1]


def test_without_a_manifest_the_rulesets_are_read(github: FakeGitHub, tmp_path: Path) -> None:
    github.add_pull()
    clone = clone_of_origin(tmp_path, None)
    assert cli.main(["summary", "--repo", str(clone)]) == 0

    assert cli.main(merge_args(clone)) == 0

    assert github.merged() == [1]


def test_without_a_manifest_or_rulesets_nothing_is_merged_and_the_ways_to_name_checks_are_said(
    github: FakeGitHub, tmp_path: Path, rulesets_unserved: None, capsys: pytest.CaptureFixture[str]
) -> None:
    github.add_pull()
    clone = clone_of_origin(tmp_path, None)
    assert cli.main(["summary", "--repo", str(clone)]) == 0
    capsys.readouterr()

    assert cli.main(merge_args(clone)) == 1

    assert "--require-check, or list them in .github/required-checks.yml on maintenance" in capsys.readouterr().err
    assert github.merged() == []


def test_a_manifest_that_cannot_be_used_merges_nothing(github: FakeGitHub, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    github.add_pull()
    clone = clone_of_origin(tmp_path, "checks: []")
    assert cli.main(["summary", "--repo", str(clone)]) == 0
    capsys.readouterr()

    assert cli.main(merge_args(clone)) == 1

    assert "at least one check" in capsys.readouterr().err
    assert github.merged() == []


def test_only_the_names_given_twice_are_listed_as_duplicates() -> None:
    with pytest.raises(checks.ManifestError, match=r"names a check twice: a, c$"):
        checks.parse("checks: [{name: a}, {name: b}, {name: c}, {name: a}, {name: c}]")
