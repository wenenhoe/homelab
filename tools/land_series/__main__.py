"""python3 -m land_series [FILE...] [--dir DIR] [--repo DIR] [--base REF] [--no-fetch] [--check COMMAND]... [--ci-only] [--fresh]
[--dry-run [--accept-stops] | --land [--yes] [--keep]] [--detach]
python3 -m land_series --attach [RUN] | --status [RUN] | --abort [RUN]

Replay the series in FILE... (several files make one series) on a scratch worktree of the base branch and run the
checks after every commit, then keep a local branch per pull request for review (`--dry-run` keeps none). With no FILE the
series are those in `--dir`, or in the directory `git config --local land-series.dir` names; several there are asked about.
`--repo` is the clone the current directory is in when not given. Commits that change code the replay
runs are listed together before any check, and asked about once; `--accept-stops` answers for a dry run.
`--land` first replays the series unless its kept branches are already as built, asks whether to push each pull request
(`git config --local land-series.review-command lazygit` is what `r` opens; `--yes` asks nothing), then pushes the
kept branches, opens a pull request for each, waits for its checks and merges it once the maintainer confirms (`--yes`
confirms every merge). Once every pull request has landed the series files are deleted (`--keep` leaves them), each
merged commit is listed with its full SHA, and the local branch of the base is fast-forwarded to it when that loses nothing
(`git config --local land-series.fast-forward false` turns that off).
If the base moves while `--land` runs, in a way the series' changes still apply to, what is left is rebuilt on the new base (a replay, so
the checks and the stop list run again) and landing goes on, at most twice; `--no-rebuild` stops instead.
`--detach` runs the same command in the background, in a session of its own: `--attach` draws it from its start as it would have looked
live, follows it, and answers the stop list and each merge on that terminal; `--status` says where it is and `--abort` stops it. Ctrl-C on
an attach leaves the run going. A run that finished cleanly is deleted once an attach has drawn it (`--keep` keeps it).
Runs go side by side, as long as no two hold the same branch slug, and one `--land` at a time lands on a base.
A series with `# after: <slug>` in its manifest replays on that pull request's kept branch, and `--land` waits until it has landed.
A check of the default set that already passed on the same state (the same commits' trees and messages, on this machine, within a week) is
remembered and not run again; `--fresh` runs everything. A `--check` replaces the default set and remembers nothing.
`--ci-only` is for a machine that cannot run the checks: it runs the project scope check after each commit and neither the other checks nor the
pre-push hooks, so the stop list and CI's required checks are what gate each merge.
Without --check the checks are the project scope check, against the state the pull request before the layer's leaves
(the base for the first), and the pre-commit hooks over the files the commit changes, which is what committing runs, except for a pull request of a single
commit; at each pull request's last commit the hooks run over every file as well, then the Python unit tests
when CI's `python_unit_tests` filter is true for the pull request.
`--land` runs the pre-push hooks on each commit it is about to push, which is what pushing runs, and then pushes with every hook off.
Hooks to skip are named in SKIP in the environment, which `pre-commit` reads.
"""

from __future__ import annotations

import argparse
import shlex
import subprocess
import sys
import traceback
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from land_series.advice import kept_advice, replay_advice
from land_series.after import resolve, wait_landed
from land_series.console import Console
from land_series.follow import fast_forward
from land_series.kept import (
    BRANCH_PREFIX,
    KeptError,
    approve,
    branch_of,
    common_dir,
    foreign,
    is_approved,
    keep,
    kept_tip,
    leftovers,
    needs_of,
    taken_message,
    takeovers,
)
from land_series.land import BaseMoved, Landed, LandError, fetch, land
from land_series.live import Display, LiveBlock
from land_series.lock import landing_lock
from land_series.manifest import Layer, Pull, SeriesError, group_pulls, order_layers, parse_after, parse_base, parse_series
from land_series.passed import Passed
from land_series.pick import choose
from land_series.replay import PULL_BASE, Check, Confirm, LayerResult, ReplayError, TipCheck, git_run, git_text, landed_in, replay
from land_series.review import accept, ask
from land_series.run import CommandError
from land_series.runs import REVIEW_PROMPT, Recorder, RunError, abort, attach, claimed_by, describe, find, list_runs, start
from land_series.settings import repo_root, review_command

DEFAULT_BASE = "origin/main"
REMOTE = "origin"


# The hooks over the files one commit changes; the hooks over every file at a pull request's last commit cover it for a pull request of one commit.
COMMIT_HOOKS = Check(("pre-commit", "run", "--from-ref", "HEAD^", "--to-ref", "HEAD"))


def default_checks() -> list[Check]:
    """What committing each patch runs: the project scope check, and the pre-commit hooks over the files the commit changes.

    A hook with a `files` filter sees only those; one that always runs, such as `check-doc-drift`, still looks at the whole tree. The hooks
    over every file run once per pull request, in `default_tip_checks`.
    """
    return [
        Check(("uv", "run", "python", "-m", "doc_scripts.check_project_scope", "--base", PULL_BASE), cwd="tools"),
        COMMIT_HOOKS,
    ]


def ci_only_checks() -> list[Check]:
    """The one check `--ci-only` runs after each commit: the project scope check, which needs only `pyyaml` and so runs in the `land` dependency group."""
    return [Check(("uv", "run", "--only-group", "land", "python", "-m", "doc_scripts.check_project_scope", "--base", PULL_BASE), cwd="tools")]


def default_push_checks() -> list[Check]:
    """What a `git push` would run: the hooks of the pre-push stage over the pull request's own commits, on the commit that is sent.

    `check-doc-change-push` takes its base from the default branch unless told otherwise, which is not the branch of a series that lands on `develop`.
    """
    return [Check(("env", f"CHECK_DOC_CHANGE_BASE={PULL_BASE}", "pre-commit", "run", "--hook-stage", "pre-push", "--from-ref", PULL_BASE, "--to-ref", "HEAD"))]


# The CI jobs `land_series.jobs` runs, each with the filter of `.github/detect-changes-filters.yml` that starts it.
# A job CI runs on every pull request has no filter and no gate: `secret_scan`, the job of `pre-commit-checks` that reads the pull request's commits.
UNGATED_JOBS = ("secret-scan",)
JOB_FILTERS = {
    "shell-tests": "shell_tests",
    "doc-site": "doc_site",
    "mermaid-check": "mermaid_check",
    "release-checksums": "release_checksums",
}


# Jobs whose answer changes with what they ask outside the code, so a pass is not remembered: `release-checksums` asks each publisher now.
ALWAYS_RUN_JOBS = frozenset({"release-checksums"})


def tip_check(job: str, command: Sequence[str], filter_name: str) -> TipCheck:
    gate = Check(("uv", "run", "python", "-m", "ci.scope.filter_scope", "--base", PULL_BASE, filter_name), cwd="tools")
    return TipCheck(gate, Check(tuple(command), cwd="tools"), job, remember=job not in ALWAYS_RUN_JOBS)


def default_tip_checks() -> list[TipCheck]:
    """What CI runs once per pull request, the cheapest first so a failure shows soonest: the secret scan; every pre-commit hook over every file,
    as `pre-commit-checks` does, which catches a hook whose `files` filter was too narrow for the commit alone; the jobs of `land_series.jobs`,
    each reporting itself not run when this machine lacks what it needs; and last the Python unit tests, whole where CI runs them as shards.
    Each but the first two runs only when its filter says CI would."""
    hooks = TipCheck(None, Check(("pre-commit", "run", "--all-files")), "pre-commit-hooks", covers=COMMIT_HOOKS)
    unit_tests = TipCheck(
        Check(("uv", "run", "python", "-m", "ci.scope.filter_scope", "--base", PULL_BASE, "python_unit_tests"), cwd="tools"),
        Check(("uv", "run", "pytest", "ansible/tests/", "tools/tests/", "-n", "auto", "--dist", "worksteal")),
        "python-unit-tests",
    )
    jobs = [tip_check(job, ("uv", "run", "python", "-m", "land_series.jobs", job, "--base", PULL_BASE), name) for job, name in JOB_FILTERS.items()]
    ungated = [TipCheck(None, Check(("uv", "run", "python", "-m", "land_series.jobs", job, "--base", PULL_BASE), cwd="tools"), job) for job in UNGATED_JOBS]
    return [*ungated, hooks, *jobs, unit_tests]


def remote_branch(name: str) -> str:
    """`develop` is `origin/develop`; a name with a slash is taken as the remote branch already."""
    return name if "/" in name else f"{REMOTE}/{name}"


def base_of(files: Sequence[tuple[Path, bytes]]) -> str | None:
    """The base the series files' `# base:` lines name; files that name different ones are refused."""
    named = {path.name: base for path, data in files if (base := parse_base(data, path.name))}
    if len({remote_branch(base) for base in named.values()}) > 1:
        raise SeriesError("the series files name different bases: " + ", ".join(f"{name} says {base}" for name, base in sorted(named.items())))
    return next(iter(named.values()), None)


def after_of(files: Sequence[tuple[Path, bytes]], layers: Sequence[Layer]) -> str | None:
    """The pull request outside the series that it follows, named by a `# after:` line of its files.

    A line naming a pull request of the series itself is met by the order the files land in, so it names nothing outside; it must name one
    that comes before every layer of its own file. Files that name different pull requests outside are refused.
    """
    named: dict[str, str] = {}
    for path, data in files:
        slug = parse_after(data, path.name)
        if slug is None:
            continue
        own = {layer.number for layer in parse_series(data, path.name)}
        earlier = [layer for layer in layers if layer.slug == slug]
        if not earlier:
            named[path.name] = slug
        elif max(layer.number for layer in earlier) >= min(own):
            raise SeriesError(f"{path.name}: `# after: {slug}` names a pull request that does not come before the file's own, which cannot follow it")
    if len(set(named.values())) > 1:
        raise SeriesError("the series files follow different pull requests: " + ", ".join(f"{name} says {slug}" for name, slug in sorted(named.items())))
    return next(iter(named.values()), None)


def ask_merge(pull: Pull, url: str, advice: Sequence[str] = ()) -> bool:
    """Ask on the terminal before a merge, after any advice on a review; with no terminal to ask on, refuse."""
    if not sys.stdin.isatty():
        return False
    commits = f", {len(pull.layers)} commits" if len(pull.layers) > 1 else ""
    print(f"Pull request {pull.number} ({pull.title}{commits}): its checks passed.\n  {url}")
    for line in advice:
        print(line)
    return input("Review it, then type 'yes' to merge: ").strip() == "yes"


def ask_review(pull: Pull, lines: Sequence[str], command: Sequence[str], cwd: Path) -> bool:
    """Ask on the terminal whether a pull request's kept branch may be pushed; `r` runs the clone's review command. With no terminal to ask on, refuse."""
    if not sys.stdin.isatty():
        return False
    print("\n".join(lines))
    while (reply := input(REVIEW_PROMPT).strip()) == "r" and command:
        subprocess.run(command, cwd=cwd, check=False)
    return reply == "yes"


MAX_REBUILDS = 2


def replay_plan(args: argparse.Namespace) -> tuple[list[Check], list[TipCheck], Passed | None]:
    """The checks a replay runs, the ones once per pull request, and the memory of passes: `--check` replaces the defaults and remembers nothing;
    `--ci-only` keeps the project scope check and leaves every other check to CI."""
    if args.ci_only:
        return ci_only_checks(), [], None
    checks = [Check(tuple(shlex.split(command))) for command in args.check] or default_checks()
    return checks, [] if args.check else default_tip_checks(), None if args.check else Passed(reuse=not args.fresh)


def land_rebuilding(args: argparse.Namespace, layers: Sequence[Layer], surface: Surface, series: str = "") -> list[Landed]:
    """Land the series; when the base moves under it in a way its changes still apply to, rebuild what is left on the new base and check it again.

    Each rebuild is a replay, so the checks run on the state that will merge, and it asks the stop list again as any replay does. After
    `MAX_REBUILDS` of them, or with `--no-rebuild`, the run stops as it always did.
    """
    landed: list[Landed] = []
    for attempt in range(MAX_REBUILDS + 1):
        try:
            return landed + land(
                args.repo,
                layers,
                lambda pull, url: args.yes or surface.ask_merge(pull, url, kept_advice(args.repo, pull, branch_of(pull))),
                base=args.base,
                progress=surface.console.say,
                display=surface.display,
                push_checks=[] if args.ci_only else default_push_checks(),
            )
        except BaseMoved as moved:
            landed += moved.landed
            if args.no_rebuild or attempt == MAX_REBUILDS:
                moved.landed = landed
                raise
            surface.console.say(
                f"{args.base} moved while the series was landing; rebuilding what is left on it and checking it again ({attempt + 1} of {MAX_REBUILDS})"
            )
            checks, tip_checks, passed = replay_plan(args)
            results = replay(
                args.repo,
                layers,
                checks,
                surface.ask_stops,
                base=args.base,
                progress=surface.console.say,
                display=surface.display,
                tip_checks=tip_checks,
                passed=passed,
            )
            keep(args.repo, results, series)
    raise AssertionError("unreachable: the last attempt returns or raises")


def delete_landed(files: Sequence[tuple[Path, bytes]], out: Callable[[str], None] = print) -> None:
    """Delete each series file that still holds what this run read, so one written again under the same name while CI ran survives."""
    for path, data in files:
        try:
            if path.read_bytes() != data:
                out(f"{path} changed during the run, so it was kept")
                continue
            path.unlink()
        except OSError as error:
            out(f"{path} could not be deleted: {error}")
        else:
            out(f"deleted {path}")


@dataclass(frozen=True)
class Surface:
    """Where a run shows what it does and asks what it needs: the terminal it was started from, or the log a detached run keeps."""

    console: Console | Recorder
    display: Display
    out: Callable[[str], None]
    err: Callable[[str], None]
    ask_stops: Confirm
    ask_merge: Callable[[Pull, str, Sequence[str]], bool]
    ask_review: Callable[[Pull, Sequence[str], Sequence[str], Path], bool]
    claim: Callable[[str, Sequence[str]], None] = lambda series, slugs: None


def series_name(layers: Sequence[Layer]) -> str:
    """What a series is called in records and listings: the slug of its first pull request, which a redelivery that amends or extends it keeps."""
    return layers[0].slug


def refuse_taken(args: argparse.Namespace, series: str, layers: Sequence[Layer]) -> None:
    """Stop before anything runs when a branch the series would leave is held: by a run still going, or by the kept branch of another series."""
    slugs = [layer.slug for layer in layers]
    held = claimed_by(common_dir(args.repo), args.run_dir, slugs)
    if held:
        named = ", ".join(f"{BRANCH_PREFIX}{slug} (run {run.id}, series {run.series})" for slug, run in held)
        raise KeptError(
            f"{named} is held by a run that is still going: a branch slug is one pull request, so give the pull request a slug of its own, or wait for that run"
        )
    takeovers(args.repo, slugs, series, args.take_over)
    if taken := foreign(args.repo, slugs, series, args.take_over):
        raise KeptError(taken_message(taken, series))


def terminal() -> Surface:
    return Surface(
        Console(sys.stderr),
        LiveBlock(sys.stderr).show,
        print,
        lambda text: print(text, file=sys.stderr),
        ask,
        lambda pull, url, advice: ask_merge(pull, url, advice),
        lambda pull, lines, command, cwd: ask_review(pull, lines, command, cwd),
    )


def recorded(recorder: Recorder) -> Surface:
    return Surface(recorder, recorder.display, recorder.out, recorder.err, recorder.ask_stops, recorder.ask_merge, recorder.ask_review, recorder.claim)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="land_series", description=__doc__)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--dir", type=Path, help="where the series files are when none is named; the clone's `land-series.dir` setting otherwise")
    parser.add_argument("--repo", type=Path, help="the clone to work in; the one the current directory is in when not given")
    parser.add_argument(
        "--base",
        help="the branch to land on, overriding the series file's `# base:` line: a name like develop for origin/develop; origin/main when neither says",
    )
    parser.add_argument("--no-fetch", action="store_true")
    parser.add_argument("--check", action="append", default=[], metavar="COMMAND")
    parser.add_argument(
        "--ci-only",
        action="store_true",
        help="run no check but the project scope check and no pre-push hook; CI's required checks gate each merge, for a machine that cannot run them",
    )
    parser.add_argument("--fresh", action="store_true", help="run every check again, whatever passed before on the same state")
    parser.add_argument("--dry-run", action="store_true", help="replay and check only; leave no branches")
    parser.add_argument(
        "--accept-stops", action="store_true", help="with --dry-run on a throwaway machine, list the commits on the stop list and replay them without asking"
    )
    parser.add_argument("--land", action="store_true", help="push the kept branches, open, wait for and merge a pull request per number")
    parser.add_argument("--yes", action="store_true", help="with --land, merge without asking after each pull request's checks pass")
    parser.add_argument(
        "--no-rebuild", action="store_true", help="with --land, stop when the base moved under the series instead of rebuilding it on the new base"
    )
    parser.add_argument(
        "--keep",
        action="store_true",
        help="with --land, keep the series files instead of deleting them once everything has landed; with --attach, keep the run's log after a clean finish",
    )
    parser.add_argument(
        "--take-over",
        action="append",
        default=[],
        metavar="SLUG",
        help="replace the kept branch and record of this pull request though another series holds it, for a recut that replaces it; repeatable",
    )
    parser.add_argument(
        "--detach", action="store_true", help="run in the background, in a session of its own; `--attach` follows it, `--status` and `--abort` manage it"
    )
    parser.add_argument(
        "--attach",
        nargs="?",
        const="",
        metavar="RUN",
        help="draw a detached run from its start, follow it, and answer what it asks (the newest when RUN is not given)",
    )
    parser.add_argument("--status", nargs="?", const="", metavar="RUN", help="say where the runs of this clone are")
    parser.add_argument("--abort", nargs="?", const="", metavar="RUN", help="stop a detached run (the newest when RUN is not given)")
    parser.add_argument("--run-dir", type=Path, help=argparse.SUPPRESS)
    return parser


def manage(args: argparse.Namespace) -> int:
    """`--attach`, `--status` and `--abort`: they act on a run of this clone and replay nothing."""
    common = common_dir(args.repo)
    try:
        if args.status is not None:
            runs = list_runs(common)
            print("\n".join(describe(runs)) if runs else "this clone has no detached run")
            return 0
        if args.abort is not None:
            print(abort(find(common, args.abort or None)))
            return 0
        info = find(common, args.attach or None)
    except RunError as error:
        print(f"land_series: {error}", file=sys.stderr)
        return 1
    return attach(info.directory, sys.stderr, sys.stdout, answer=input if sys.stdin.isatty() else None, remove=not args.keep)


def detach(args: argparse.Namespace, argv: Sequence[str]) -> int:
    command = [word for word in argv if word != "--detach"]
    try:
        run_id = start(common_dir(args.repo), command, Path.cwd())
    except RunError as error:
        print(f"land_series: {error}", file=sys.stderr)
        return 1
    print(f"started run {run_id}; `land_series --attach` follows it, `--status` says where it is, `--abort` stops it")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    words = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    args = parser.parse_args(words)
    if args.land and args.dry_run:
        parser.error("--land lands the branches a replay kept, so it cannot be combined with --dry-run")
    if args.ci_only and args.check:
        parser.error("--ci-only names the checks it runs, so it is not taken with --check")
    if args.accept_stops and not args.dry_run:
        parser.error("--accept-stops runs the series' code without asking, so it is only taken with --dry-run")
    if args.files and args.dir:
        parser.error("--dir picks the series files when none is named, so it is not taken with files")
    if args.repo is None:
        args.repo = repo_root()
        if args.repo is None:
            parser.error("not in a git checkout; run from inside one or name it with --repo")
    if any(value is not None for value in (args.attach, args.status, args.abort)):
        return manage(args)
    if args.detach:
        return detach(args, words)
    if args.run_dir is None:
        return execute(args, terminal())
    recorder = Recorder(args.run_dir)
    try:
        status = execute(args, recorded(recorder))
    except BaseException:
        recorder.err(traceback.format_exc())
        recorder.fail()
        recorder.end(1)
        raise
    recorder.end(status)
    return status


def build(
    args: argparse.Namespace, layers: Sequence[Layer], surface: Surface, series: str, after: str | None, confirm: Confirm
) -> tuple[list[LayerResult], list[str]]:
    """Replay the series, and leave a kept branch for each pull request unless it is a dry run; the results and the branches."""
    checks, tip_checks, passed = replay_plan(args)
    held = lambda: bool(claimed_by(common_dir(args.repo), args.run_dir, [after or ""]))  # noqa: E731
    dependency = resolve(args.repo, after, args.base, held, surface.console.say) if after else None
    results = replay(
        args.repo,
        layers,
        checks,
        confirm,
        base=dependency.ref if dependency else args.base,
        progress=surface.console.say,
        display=surface.display,
        tip_checks=tip_checks,
        passed=passed,
    )
    kept = [] if args.dry_run else keep(args.repo, results, series, after or "", dependency.needs if dependency else (), args.take_over, surface.console.say)
    return results, kept


def needs_replay(repo: Path, layers: Sequence[Layer], base: str) -> bool:
    """Whether a pull request still to land has no kept branch that is exactly what the tool built from its patches, so `--land` has to replay first."""
    landed = landed_in(repo, base)
    for pull in group_pulls(list(layers)):
        if any((layer.authored, layer.subject) in landed for layer in pull.layers):
            continue
        try:
            kept_tip(repo, pull)
        except KeptError:
            return True
    return False


def show_results(args: argparse.Namespace, surface: Surface, results: Sequence[LayerResult], kept: Sequence[str]) -> None:
    surface.console.say_done(f"checked {len(results)} commits in {surface.console.elapsed()}")
    rows = [
        (
            result.layer.id,
            "already in " + args.base if not result.applied else "replayed" if args.dry_run else f"kept as {branch_of(result.layer)}",
            result.layer.subject,
        )
        for result in results
    ]
    for line in surface.console.table(rows):
        surface.out(line)


def review_pending(args: argparse.Namespace, layers: Sequence[Layer], surface: Surface) -> None:
    """Ask, before anything is pushed, whether each pull request still to land may be: once per kept branch, whether it was built just now or earlier.

    The answer is recorded against the branch's patches, so a run that stops later (a failed check, a refused merge) does not ask again, and a
    rebuilt branch is asked about again. `--yes` asks nothing.
    """
    if args.yes:
        return
    landed = landed_in(args.repo, args.base)
    template = review_command(args.repo)
    for pull in group_pulls(list(layers)):
        if any((layer.authored, layer.subject) in landed for layer in pull.layers) or is_approved(args.repo, pull):
            continue
        first, _ = kept_tip(args.repo, pull)
        base_commit = git_text(git_run(args.repo, "rev-parse", f"{first}^1"))
        command = [word.replace("{branch}", branch_of(pull)).replace("{base}", base_commit) for word in template]
        commits = f", {len(pull.layers)} commits" if len(pull.layers) > 1 else ""
        lines = [
            f"Pull request {pull.number} ({pull.title}{commits}) is built as {branch_of(pull)}; its local checks passed.",
            *kept_advice(args.repo, pull, branch_of(pull)),
        ]
        if not command:
            lines.append(f"  Read it with: git log -p {base_commit[:10]}..{branch_of(pull)}   (or set `git config --local land-series.review-command lazygit`)")
        if not surface.ask_review(pull, lines, command, args.repo):
            raise LandError(f"pull request {pull.number} was not approved for a push; {branch_of(pull)} stays as built, and `--land` asks again")
        approve(args.repo, pull)


def execute(args: argparse.Namespace, surface: Surface) -> int:
    console, say, out = surface.console, surface.console.say, surface.out
    try:
        paths = [path.expanduser() for path in args.files] or choose(args.repo, args.dir)
        files = [(path, path.read_bytes()) for path in paths]
        args.base = remote_branch(args.base or base_of(files) or DEFAULT_BASE)
        layers = order_layers([layer for path, data in files for layer in parse_series(data, path.name)])
        series = series_name(layers)
        after = after_of(files, layers)
        refuse_taken(args, series, layers)
        surface.claim(series, [layer.slug for layer in layers])
        if not args.no_fetch:
            fetch(args.repo, args.base)
        if args.land:
            if needs_replay(args.repo, layers, args.base):
                results, kept = build(args, layers, surface, series, after, surface.ask_stops)
                show_results(args, surface, results, kept)
            review_pending(args, layers, surface)
            followed, needs = needs_of(args.repo, group_pulls(list(layers)))
            wait_landed(args.repo, args.base, followed, needs, say)
            with landing_lock(common_dir(args.repo), args.base, say):
                landed = land_rebuilding(args, layers, surface, series)
            status = report(landed, surface)
            if status == 0 and not args.keep:
                delete_landed(files, out)
            if status == 0 and any(item.merged for item in landed) and (moved := fast_forward(args.repo, args.base)):
                out(moved)
            return status
        results, kept = build(args, layers, surface, series, after, accept if args.accept_stops else surface.ask_stops)
    except LandError as error:
        console.fail()
        report(error.landed, surface)
        surface.err(f"land_series: {error}")
        return 1
    except (SeriesError, ReplayError, KeptError, CommandError, OSError) as error:
        console.fail()
        surface.err(f"land_series: {error}")
        return 1
    show_results(args, surface, results, kept)
    for line in replay_advice(args.repo, results):
        out(line)
    if kept:
        out("Review the branches, then run again with --land to push them.")
        stale = leftovers(args.repo, [result.layer for result in results if result.applied])
        if stale:
            out(f"Left from an earlier run, not in this series: {', '.join(stale)}\nDelete each with `git branch -D <branch>` once you no longer need it.")
    return 0


def report(landed: Sequence[Landed], surface: Surface | None = None) -> int:
    surface = surface or terminal()
    for item in landed:
        surface.out(f"{item.pull.number}  {'merged' if item.merged else 'left open'}  {item.url}")
        for sha, subject in item.commits if item.merged else ():
            surface.out(f"  {sha}  {subject}")
        if item.kept_branch:
            surface.out(f"  {item.kept_branch} is checked out here, so it was kept; switch to another branch, then `git branch -D {item.kept_branch}`")
    if landed and not landed[-1].merged:
        surface.err(f"land_series: stopped before merging pull request {landed[-1].pull.number}; run it again to continue from there")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
