"""The CI jobs the replay runs at a pull request's last commit, with the commands they start replaced by a recorder."""

from __future__ import annotations

import sqlite3
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
import yaml
from land_series import jobs
from land_series.__main__ import JOB_FILTERS, UNGATED_JOBS, default_tip_checks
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
        "capture": lambda argv, cwd: "",
    }
    return Context(root, "base-sha", **{**fields, **changes})


def test_a_directory_with_no_bats_file_has_no_suite_to_run(tmp_path: Path) -> None:
    machine = Machine()

    assert (jobs.shell_tests(context(tmp_path, machine)), machine.started) == (0, [])


def test_the_shell_tests_fetch_the_pinned_clones_into_the_cache_and_run_bats_over_the_suite_in_order_without_gnu_parallel(
    root: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    cache = tmp_path_factory.mktemp("cache")
    machine = Machine()

    code = jobs.shell_tests(context(root, machine, env={"XDG_CACHE_HOME": str(cache)}))

    bats = cache / "homelab/bats"
    assert (code, machine.words()) == (
        0,
        [f"{sys.executable} -m ci.shell_tests.fetch {bats}", f"env BATS_LIB_PATH={bats} {bats}/bats-core/bin/bats --print-output-on-failure tools/tests/shell"],
    )
    assert [cwd for _, cwd, _ in machine.started] == [root / "tools", root]


def test_the_shell_tests_run_a_file_a_core_where_gnu_parallel_is_installed(root: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    cache = tmp_path_factory.mktemp("cache")
    machine = Machine()

    code = jobs.shell_tests(context(root, machine, env={"XDG_CACHE_HOME": str(cache)}, which=lambda name: "/usr/bin/parallel", cpus=6))

    bats = cache / "homelab/bats"
    assert code == 0
    assert machine.words()[1] == (
        f"env BATS_LIB_PATH={bats} {bats}/bats-core/bin/bats --jobs 6 --no-parallelize-within-files --print-output-on-failure tools/tests/shell"
    )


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


def test_the_mermaid_check_is_unavailable_without_docker(root: Path) -> None:
    machine = Machine()

    with pytest.raises(Unavailable, match="Docker is not installed"):
        jobs.mermaid_check(context(root, machine))

    assert machine.started == []


def test_the_mermaid_check_renders_what_the_pull_request_changes_from_tools(root: Path) -> None:
    machine = Machine()

    code = jobs.mermaid_check(context(root, machine, which=lambda name: "/usr/bin/docker"))

    assert (code, machine.words(), [cwd for _, cwd, _ in machine.started]) == (
        0,
        [f"{sys.executable} -m doc_scripts.check_mermaid --base base-sha"],
        [root / "tools"],
    )


def test_a_diagram_that_does_not_render_is_the_jobs_failure(root: Path) -> None:
    assert jobs.mermaid_check(context(root, Machine({"check_mermaid": 1}), which=lambda name: "/usr/bin/docker")) == 1


def test_the_mermaid_check_is_unavailable_when_docker_could_not_run_the_image(root: Path) -> None:
    with pytest.raises(Unavailable, match="Docker could not run the mermaid-cli image"):
        jobs.mermaid_check(context(root, Machine({"check_mermaid": 2}), which=lambda name: "/usr/bin/docker"))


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

    assert (sorted([*JOB_FILTERS, *UNGATED_JOBS]), sorted(set(JOB_FILTERS.values()) - set(filters))) == (sorted(jobs.JOBS), [])


def test_the_replay_runs_the_cheapest_checks_first_and_the_unit_tests_last_each_job_behind_its_own_gate() -> None:
    checks = default_tip_checks()
    jobs_between = checks[2:-1]

    assert [check.name for check in checks] == [*UNGATED_JOBS, "pre-commit-hooks", *JOB_FILTERS, "python-unit-tests"]
    assert [check.gate.argv[-1] for check in jobs_between if check.gate] == list(JOB_FILTERS.values())
    assert jobs_between[0].run.argv[-4:] == ("land_series.jobs", "shell-tests", "--base", PULL_BASE)


PIN = "https://github.com/gitleaks/gitleaks"


def pre_commit_cache(root: Path, *, installed: bool) -> Path:
    """A checkout pinning gitleaks `v1`, and the pre-commit cache beside it, which holds that build only when `installed`."""
    (root / ".config").mkdir()
    (root / ".config/.pre-commit-config.yaml").write_text(f"repos:\n  - repo: {PIN}\n    rev: v1\n")
    cache = root / "cache"
    cache.mkdir()
    if installed:
        build = root / "build"
        (build / "golangenv-system/bin").mkdir(parents=True)
        (build / "golangenv-system/bin/gitleaks").write_text("")
        with sqlite3.connect(cache / "db.db") as conn:
            conn.execute("CREATE TABLE repos (repo TEXT NOT NULL, ref TEXT NOT NULL, path TEXT NOT NULL, PRIMARY KEY (repo, ref))")
            conn.execute("INSERT INTO repos VALUES (?, 'v1', ?)", (PIN, str(build)))
    return cache


def test_the_secret_scan_reads_every_commit_from_the_base_to_head_in_the_tools_directory(root: Path) -> None:
    machine = Machine()
    cache = pre_commit_cache(root, installed=True)

    code = jobs.secret_scan(context(root, machine, env={"PRE_COMMIT_HOME": str(cache)}))

    assert (code, [(argv[-3:], cwd) for argv, cwd, _ in machine.started]) == (0, [(["ci.scan.gitleaks_range", "base-sha", "HEAD"], root / "tools")])


def test_the_secret_scan_fails_with_what_gitleaks_returned(root: Path) -> None:
    cache = pre_commit_cache(root, installed=True)

    assert jobs.secret_scan(context(root, Machine({"gitleaks_range": 1}), env={"PRE_COMMIT_HOME": str(cache)})) == 1


def test_the_secret_scan_is_not_run_when_the_hook_environment_was_never_installed(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    machine = Machine()
    cache = pre_commit_cache(root, installed=False)

    code = jobs.main(["secret-scan"], context(root, machine, env={"PRE_COMMIT_HOME": str(cache)}))

    assert (code, machine.started) == (UNAVAILABLE, [])
    assert capsys.readouterr().out.startswith("unavailable: the pinned gitleaks is not installed: no pre-commit cache at ")


def test_the_secret_scan_runs_on_every_pull_request_with_no_gate() -> None:
    (scan,) = [check for check in default_tip_checks() if check.name == "secret-scan"]

    assert scan.gate is None
    assert scan.run.argv[-4:] == ("land_series.jobs", "secret-scan", "--base", PULL_BASE)
