"""The CI jobs the replay runs at a pull request's last commit, with the commands they start replaced by a recorder."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
import yaml
from land_series import jobs
from land_series.__main__ import JOB_FILTERS, default_tip_checks
from land_series.jobs import Context, Unavailable
from land_series.replay import PULL_BASE, UNAVAILABLE


class Machine:
    """Records each command the job starts with where and with what environment, and answers with the exit status set for it, 0 otherwise."""

    def __init__(self, statuses: Mapping[str, int] | None = None) -> None:
        self.statuses = dict(statuses or {})
        self.started: list[tuple[list[str], Path, Mapping[str, str] | None]] = []

    def run(self, argv: Sequence[str], cwd: Path, env: Mapping[str, str] | None = None) -> int:
        self.started.append((list(argv), cwd, env))
        return next((code for word, code in self.statuses.items() if word in " ".join(argv)), 0)

    def words(self) -> list[str]:
        return [" ".join(argv) for argv, _, _ in self.started]


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "tools/tests/shell").mkdir(parents=True)
    (tmp_path / "tools/tests/shell/a.bats").write_text("@test x { true; }\n")
    return tmp_path


def context(root: Path, machine: Machine, **changes) -> Context:
    fields = {
        "run": machine.run,
        "env": {},
        "which": lambda _: None,
        "chrome": root / "no-chrome",
        "collections": lambda _: None,
        "capture": lambda argv, cwd: "",
    }
    return Context(root, "base-sha", **{**fields, **changes})


def test_a_directory_with_no_bats_file_has_no_suite_to_run(tmp_path: Path) -> None:
    machine = Machine()

    assert (jobs.shell_tests(context(tmp_path, machine)), machine.started) == (0, [])


def test_the_shell_tests_fetch_the_pinned_clones_into_the_cache_and_run_bats_over_the_suite(root: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    cache = tmp_path_factory.mktemp("cache")
    machine = Machine()

    code = jobs.shell_tests(context(root, machine, env={"XDG_CACHE_HOME": str(cache)}))

    bats = cache / "homelab/bats"
    assert (code, machine.words()) == (
        0,
        [f"{sys.executable} -m ci.shell_tests.fetch {bats}", f"env BATS_LIB_PATH={bats} {bats}/bats-core/bin/bats --print-output-on-failure tools/tests/shell"],
    )
    assert [cwd for _, cwd, _ in machine.started] == [root / "tools", root]


def test_the_shell_tests_are_unavailable_when_the_clones_cannot_be_fetched(root: Path) -> None:
    machine = Machine({"ci.shell_tests.fetch": 1})

    with pytest.raises(Unavailable, match="Bats clones could not be fetched"):
        jobs.shell_tests(context(root, machine))

    assert len(machine.started) == 1


def test_a_failing_bats_run_is_the_jobs_failure(root: Path) -> None:
    assert jobs.shell_tests(context(root, Machine({"bin/bats": 1}))) == 1


def test_the_doc_site_is_unavailable_without_chrome(root: Path) -> None:
    machine = Machine()

    with pytest.raises(Unavailable, match="Google Chrome is not installed"):
        jobs.doc_site(context(root, machine))

    assert machine.started == []


@pytest.mark.parametrize("found", ["path", "command"])
def test_the_doc_site_is_built_and_its_layout_checked_for_what_the_pull_request_changes(root: Path, found: str) -> None:
    machine = Machine()
    listings: list[str] = []

    def git(argv: Sequence[str], cwd: Path) -> str:
        return "abc123\n" if argv[1] == "rev-parse" else "docs/a.md\ndocs/b.md\n"

    def run(argv: Sequence[str], cwd: Path, env: Mapping[str, str] | None = None) -> int:
        if "doc_site.layout" in argv:
            listings.append(Path(argv[argv.index("--changed") + 1]).read_text())
        return machine.run(argv, cwd, env)

    chrome = root / "chrome"
    chrome.write_text("")
    ctx = context(
        root,
        machine,
        run=run,
        capture=git,
        chrome=chrome if found == "path" else root / "absent",
        which=lambda name: "/usr/bin/x" if found == "command" else None,
    )

    code = jobs.doc_site(ctx)

    assert (code, listings) == (0, ["docs/a.md\ndocs/b.md\n"])
    assert machine.words()[0].startswith(f"{sys.executable} -m doc_site --commit abc123 --out ")
    assert machine.words()[1].startswith(f"{sys.executable} -m doc_site.layout --sample --changed ")


def test_the_layout_is_not_checked_when_the_site_does_not_build(root: Path) -> None:
    chrome = root / "chrome"
    chrome.write_text("")
    machine = Machine({"-m doc_site --commit": 2})

    code = jobs.doc_site(context(root, machine, chrome=chrome, capture=lambda argv, cwd: "x\n"))

    assert (code, len(machine.started)) == (2, 1)


def test_the_doc_site_is_unavailable_when_git_cannot_list_the_changes(root: Path) -> None:
    chrome = root / "chrome"
    chrome.write_text("")

    def broken(argv: Sequence[str], cwd: Path) -> str:
        raise subprocess.CalledProcessError(128, list(argv))

    with pytest.raises(Unavailable, match="git cannot list what the pull request changes"):
        jobs.doc_site(context(root, Machine(), chrome=chrome, capture=broken))


def test_the_checksums_are_unavailable_in_a_hosted_session(root: Path) -> None:
    machine = Machine()

    with pytest.raises(Unavailable, match="hosted session holds no GitHub credential"):
        jobs.release_checksums(context(root, machine, env={"CLAUDE_CODE_REMOTE": "true", "GH_TOKEN": "t"}))

    assert machine.started == []


def test_the_checksums_are_unavailable_when_there_is_no_token(root: Path) -> None:
    def no_login(argv: Sequence[str], cwd: Path) -> str:
        raise subprocess.CalledProcessError(1, list(argv))

    with pytest.raises(Unavailable, match="GH_TOKEN is not set and `gh auth token` gave none"):
        jobs.release_checksums(context(root, Machine(), capture=no_login))


def test_the_token_reaches_both_checksum_checks_through_their_environment_and_never_their_arguments(root: Path) -> None:
    machine = Machine()

    code = jobs.release_checksums(context(root, machine, capture=lambda argv, cwd: "from-gh\n", env={"PATH": "/bin"}))

    assert code == 0
    assert machine.words() == [f"{sys.executable} -m ci.checksums.verify", f"{sys.executable} -m ci.checksums.aptkeys"]
    assert [env["GH_TOKEN"] for _, _, env in machine.started if env] == ["from-gh", "from-gh"]
    assert not any("from-gh" in word for word in machine.words())


def test_the_apt_keys_are_checked_even_when_the_checksums_fail(root: Path) -> None:
    machine = Machine({"ci.checksums.verify": 1})

    code = jobs.release_checksums(context(root, machine, env={"GH_TOKEN": "t"}))

    assert (code, len(machine.started)) == (1, 2)


def test_the_ordering_check_is_unavailable_without_the_collections(root: Path) -> None:
    machine = Machine()

    with pytest.raises(Unavailable, match=r"collections the playbooks use are missing: not installed: community\.docker"):
        jobs.deploy_ordering(context(root, machine, collections=lambda ansible: "not installed: community.docker"))

    assert machine.started == []


def test_the_ordering_check_seeds_the_fixtures_then_runs_both_playbooks_in_order(root: Path) -> None:
    machine = Machine()
    asked: list[Path] = []

    code = jobs.deploy_ordering(context(root, machine, collections=lambda ansible: asked.append(ansible)))

    py = sys.executable
    assert (code, asked) == (0, [root / "ansible"])
    assert machine.words() == [
        f"{py} -m ci.fixtures.preseed_manual_secrets",
        f"{py} -m ci.fixtures.file_cache_catalog {jobs.CATALOG_OVERRIDE}",
        f"{py} -m ci.gates.deploy_ordering deploy",
        f"{py} -m ci.gates.deploy_ordering restore",
    ]


def test_the_ordering_check_stops_at_the_first_step_that_fails(root: Path) -> None:
    machine = Machine({"deploy_ordering deploy": 2})

    assert (jobs.deploy_ordering(context(root, machine)), len(machine.started)) == (2, 3)


def test_an_unavailable_job_prints_why_and_exits_with_the_status_the_replay_reads(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = jobs.main(["doc-site"], context(root, Machine()))

    assert (code, capsys.readouterr().out) == (UNAVAILABLE, "unavailable: Google Chrome is not installed, which the layout check starts\n")


def test_a_job_that_runs_exits_with_its_own_status(root: Path) -> None:
    assert jobs.main(["shell-tests"], context(root, Machine({"bin/bats": 1}))) == 1


def test_an_unknown_job_is_refused(root: Path) -> None:
    with pytest.raises(SystemExit):
        jobs.main(["tofu-checks"], context(root, Machine()))


def test_every_job_is_gated_by_a_filter_the_workflow_has() -> None:
    filters = yaml.safe_load((jobs.REPO_ROOT / ".github/detect-changes-filters.yml").read_text())

    assert (sorted(JOB_FILTERS), sorted(set(JOB_FILTERS.values()) - set(filters))) == (sorted(jobs.JOBS), [])


def test_the_replay_runs_the_unit_tests_first_and_then_each_job_behind_its_own_gate() -> None:
    checks = default_tip_checks()

    assert [check.name for check in checks] == ["python-unit-tests", *JOB_FILTERS]
    assert [check.gate.argv[-1] for check in checks[1:]] == list(JOB_FILTERS.values())
    assert checks[1].run.argv[-4:] == ("land_series.jobs", "shell-tests", "--base", PULL_BASE)
