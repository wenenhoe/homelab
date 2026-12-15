"""python3 -m renovate_merge summary [--repo DIR] [--base BRANCH] [--out DIR] [--notes-characters N] [--full] [--allow-main]
python3 -m renovate_merge show PR [PR ...] [SUMMARY.json] [--package NAME] [--flagged] [--full] [--no-pager]
python3 -m renovate_merge ack [SUMMARY.json] PR [PR ...] [--clear | --list]
python3 -m renovate_merge merge [SUMMARY.json] [PR ...] [--repo DIR] [--yes | --allow-main] [--require-check NAME ...] [--dry-run] [--keep-summary]
python3 -m renovate_merge promote [--repo DIR] [--yes] [--dry-run]

`--repo` defaults to the git root of the current directory, `--base` to `git config renovate-merge.base` and then `maintenance`, and `--allow-main`
to `git config renovate-merge.allow-main` (the clone's own config only, since a file a pull request can change must not allow a merge into `main`).

`summary` reads Renovate's open pull requests into BRANCH (default `maintenance`), prints one line per pull request (`--full` prints
their updates and release notes with the lines that look like breaking changes marked), and writes `summary.md` and `summary.json` to OUT
(default: `renovate-merge/` in the git directory). `show` prints one pull request of a summary, its notes by package with the matched lines marked.
`ack` marks pull requests whose notes you have read, so a `merge` with none named includes them; the mark holds only for the updates and notes
it was made at, and `--clear` removes it. A pull request on which GitHub's auto-merge is enabled is left to it.
`merge` merges the pull requests of a summary.json (default: the one `summary` writes): those named, or with none
named every one at level `none` or acknowledged, each only
while its head is the commit the summary read and once the required checks have passed (those `--require-check` names, else those `.github/required-checks.yml`
on `origin/BRANCH` says the pull request needs, else the rulesets').
After a run that is not a dry run, it deletes the summary files when none of the summary's pull requests is still open.
It uses the maintainer's own `gh` login and
refuses `main` as a branch unless `--allow-main` or its git config is set for both commands; with it `merge` asks for the branch name to be typed and
refuses `--yes`. `promote` opens the pull request that promotes `maintenance` into `main`, with a table of what the batch
holds, and stops there: the merge deploys, so it is made by hand.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from land_series.console import GREEN, RED, Console
from land_series.live import LiveBlock
from land_series.run import CommandError, checked

from renovate_merge import ack, promote, report, settings, view
from renovate_merge.collect import Pull, collect
from renovate_merge.gh import GhError
from renovate_merge.merge import PROTECTED_BRANCHES, MergeError, Outcome, Reviewed, Summary, left_to_auto_merge, load_summary, merge, select, still_open

DEFAULT_BASE = "maintenance"
OUT_DIRECTORY = "renovate-merge"
SUMMARY_MARKDOWN = "summary.md"
SUMMARY_JSON = "summary.json"


def say(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def default_out(repo: Path) -> Path:
    return Path(checked(["git", "-C", str(repo), "rev-parse", "--absolute-git-dir"]).text) / OUT_DIRECTORY


def ask(chosen: Sequence[Reviewed], base: str) -> bool:
    """Ask on the terminal once for the whole list; with no terminal to ask on, refuse. A merge into a protected branch is confirmed by typing its name."""
    if not sys.stdin.isatty():
        return False
    answer = base if base in PROTECTED_BRANCHES else "yes"
    print(f"Merge these into {base} once their required checks pass:")
    for pull in chosen:
        print(f"  #{pull.number}  {pull.level:<8}  {pull.title}{'  (acknowledged)' if pull.acknowledged else ''}")
    return input(f"Type '{answer}' to merge them: ").strip() == answer


def resolve(args: argparse.Namespace) -> None:
    """Fill what the command line left out: the checkout from the current directory, the rest from the clone's git config."""
    args.repo = args.repo or settings.repo_root()
    args.explicit_allow_main = getattr(args, "allow_main", False)
    if hasattr(args, "base"):
        args.base = args.base or settings.base(args.repo) or DEFAULT_BASE
    if hasattr(args, "allow_main"):
        args.allow_main = args.allow_main or settings.allow_main(args.repo)


def summarise(args: argparse.Namespace) -> int:
    if args.base in PROTECTED_BRANCHES and not args.allow_main:
        say(f"renovate_merge: {args.base} is not read without --allow-main: a merge there can be a deploy")
        return 1
    now = datetime.now(UTC)
    pulls = collect(args.repo, args.base)
    out = args.out or default_out(args.repo)
    out.mkdir(parents=True, exist_ok=True)
    acknowledged = refresh_acknowledgements(out / ack.FILE, pulls)
    text = report.markdown(pulls, args.base, now, args.notes_characters, acknowledged)
    (out / SUMMARY_MARKDOWN).write_text(text, encoding="utf-8")
    written = report.to_json(pulls, args.base, now)
    (out / SUMMARY_JSON).write_text(written, encoding="utf-8")
    if args.full:
        print(text)
    else:
        records = json.loads(written)["pulls"]
        for record in records:
            record["acknowledged"] = record["number"] in acknowledged
        print("\n".join(view.overview(records, args.base, now, view.Painter(Console(sys.stdout).colour), str(out / SUMMARY_MARKDOWN))))
    say(f"renovate_merge: wrote {out / SUMMARY_MARKDOWN} and {out / SUMMARY_JSON}")
    return 0


def refresh_acknowledgements(path: Path, pulls: Sequence[Pull]) -> set[int]:
    """The pull requests whose acknowledgement still holds. The file drops those no longer open and those whose updates or notes changed, saying so."""
    entries = ack.load(path)
    fingerprints = {pull.number: report.fingerprint_of(pull) for pull in pulls}
    for number in sorted(ack.expired(entries, fingerprints)):
        say(f"renovate_merge: the acknowledgement of #{number} no longer applies: its updates or notes changed since you read them")
    kept = {number: value for number, value in ack.keep_open(entries, fingerprints).items() if number not in ack.expired(entries, fingerprints)}
    if kept != entries:
        ack.save(path, kept)
    return ack.current(kept, fingerprints)


def read_records(path: Path) -> dict[int, dict]:
    """The pull requests of a summary file by number."""
    try:
        return {item["number"]: item for item in json.loads(path.read_text(encoding="utf-8"))["pulls"]}
    except (KeyError, TypeError) as error:
        raise ValueError(f"not a summary written by `renovate_merge summary`: {error!r}") from error


def page(text: str, plain: bool) -> None:
    """Print `text`, through the user's pager when it is longer than the terminal and stdout is one. `PAGER` is used as given, `less -FRX` otherwise."""
    rows = 0 if plain or not sys.stdout.isatty() else os.get_terminal_size().lines
    if rows and len(text.splitlines()) > rows:
        try:
            subprocess.run(shlex.split(os.environ.get("PAGER") or "less -FRX"), input=text.encode(), check=False)
        except OSError, ValueError:
            pass
        else:
            return
    print(text)


def showing(args: argparse.Namespace) -> int:
    """Print the pull requests named, from a summary: the default one, or the first argument when it is not a number."""
    path, numbers = summary_and_pulls(args.arguments, args.repo)
    if not numbers:
        raise ValueError("name the pull requests to show, such as `show 1370`")
    records = read_records(path)
    covered = ack.current(ack.load(ack.path_for(path)), {number: item.get("fingerprint", "") for number, item in records.items()})
    for number in covered:
        records[number]["acknowledged"] = True
    unknown = [number for number in numbers if number not in records]
    if unknown:
        raise ValueError(
            f"not in the summary: {', '.join(f'#{number}' for number in unknown)}; its pull requests: {', '.join(f'#{n}' for n in sorted(records))}"
        )
    paint = view.Painter(Console(sys.stdout).colour and not args.plain)
    blocks = ["\n".join(view.render(records[number], paint, args.package, args.flagged, args.full)) for number in dict.fromkeys(numbers)]
    page("\n\n".join(blocks), args.plain)
    return 0


def outcomes_status(outcomes: Sequence[Outcome], out: Console | None = None) -> int:
    """One line per pull request: the number, `merged` or why not, and its address; on a terminal a mark before each, a dry run's verdict unmarked."""
    out = out or Console(sys.stdout)
    for item in outcomes:
        mark = ("✓ " if item.merged else "" if item.reason.startswith("dry run") else "✗ ") if out.colour else ""
        colour = GREEN if item.merged else RED
        print(f"{out.paint(mark, colour)}#{item.number}  {'merged' if item.merged else 'not merged: ' + item.reason}  {item.url}")
    return 0 if all(item.merged for item in outcomes) else 1


def remove_finished_summary(path: Path, summary: Summary, repo: Path) -> None:
    """Delete the summary files, and the acknowledgements beside them, once none of its pull requests is open. A summary that cannot be shown finished is kept.

    While some are still open, the acknowledgements of those that were merged or closed are dropped.
    """
    try:
        waiting = still_open(repo, summary)
    except (GhError, json.JSONDecodeError, KeyError, TypeError) as error:
        say(f"renovate_merge: kept {path}: could not tell whether its pull requests are still open: {' '.join(str(error).split())}")
        return
    acknowledgements = ack.path_for(path)
    if waiting:
        try:
            entries = ack.load(acknowledgements)
            if ack.keep_open(entries, waiting) != entries:
                ack.save(acknowledgements, ack.keep_open(entries, waiting))
        except ack.AckError as error:
            say(f"renovate_merge: {error}")
        say(f"renovate_merge: kept {path}: {', '.join(f'#{number}' for number in waiting)} still open")
        return
    path.unlink(missing_ok=True)
    if path.name == SUMMARY_JSON:
        path.with_name(SUMMARY_MARKDOWN).unlink(missing_ok=True)
        acknowledgements.unlink(missing_ok=True)
    say(f"renovate_merge: removed {path}: none of its pull requests is open")


def summary_and_pulls(arguments: Sequence[str], repo: Path) -> tuple[Path, list[int]]:
    """The summary file and the pull request numbers of `merge`'s arguments.

    A first argument that is a number is a pull request, and the summary is then the one `summary` writes by default.
    """
    if arguments and not arguments[0].isdecimal():
        path, numbers = Path(arguments[0]), arguments[1:]
    else:
        path, numbers = default_out(repo) / SUMMARY_JSON, arguments
    if not all(number.isdecimal() for number in numbers):
        raise ValueError(f"not a pull request number: {', '.join(number for number in numbers if not number.isdecimal())}")
    return path, [int(number) for number in numbers]


def merging(args: argparse.Namespace) -> int:
    explicit_main = args.explicit_allow_main
    if explicit_main and args.yes:
        say("renovate_merge: --allow-main cannot be combined with --yes: a merge into main is confirmed by typing the branch name")
        return 1
    args.summary, args.pulls = summary_and_pulls(args.arguments, args.repo)
    summary = load_summary(args.summary.read_text(encoding="utf-8"), args.allow_main)
    if args.yes and summary.base in PROTECTED_BRANCHES:
        say(f"renovate_merge: --yes cannot be used for {summary.base}: a merge into it is confirmed by typing the branch name")
        return 1
    entries = ack.load(ack.path_for(args.summary))
    chosen = select(summary, args.pulls, entries)
    if not args.pulls and (left := left_to_auto_merge(summary, entries)):
        say(f"renovate_merge: left to auto-merge: {', '.join(f'#{number}' for number in left)}")
    confirm = (lambda _: True) if args.yes else (lambda pulls: ask(pulls, summary.base))
    console = Console(sys.stderr)
    try:
        outcomes = merge(
            args.repo,
            summary,
            chosen,
            confirm,
            dry_run=args.dry_run,
            progress=console.say,
            display=LiveBlock(sys.stderr).show,
            require=frozenset(args.require_check),
        )
    except MergeError:
        console.fail()
        raise
    status = outcomes_status(outcomes)
    if not args.dry_run:
        console.say_done(f"merged {sum(item.merged for item in outcomes)} of {len(outcomes)} in {console.elapsed()}")
    if not args.dry_run and not args.keep_summary:
        remove_finished_summary(args.summary, summary, args.repo)
    return 0 if args.dry_run else status


def acknowledging(args: argparse.Namespace) -> int:
    """Mark pull requests of a summary as read, list the marks, or clear them. A mark holds for the fingerprint the summary recorded."""
    path, numbers = summary_and_pulls(args.arguments, args.repo)
    records = read_records(path)
    file = ack.path_for(path)
    entries = ack.load(file)
    fingerprints = {number: item.get("fingerprint", "") for number, item in records.items()}
    if args.list:
        covered = ack.current(entries, fingerprints)
        for number in sorted(entries):
            title = records[number]["title"] if number in records else "(not in this summary)"
            state = "acknowledged" if number in covered else "expired" if number in records else "not open"
            print(f"#{number}  {state:<12}  {view.clean(title)}")
        return 0
    if not numbers:
        raise ValueError("name the pull requests, such as `ack 1370`, or use --list")
    unknown = [number for number in numbers if number not in records]
    if unknown:
        raise ValueError(
            f"not in the summary: {', '.join(f'#{number}' for number in unknown)}; its pull requests: {', '.join(f'#{n}' for n in sorted(records))}"
        )
    for number in dict.fromkeys(numbers):
        if args.clear:
            entries.pop(number, None)
            print(f"cleared #{number}")
        elif not fingerprints[number]:
            raise ValueError("this summary has no fingerprint for it (it was written by an older version); run `summary` again")
        elif records[number]["level"] == "none":
            print(f"#{number} is at level none: nothing to acknowledge")
        else:
            entries[number] = fingerprints[number]
            print(f"acknowledged #{number} ({records[number]['level']}): {view.clean(records[number]['title'])}")
    ack.save(file, entries)
    return 0


def promoting(args: argparse.Namespace) -> int:
    def ask_promote(found: promote.Batch) -> bool:
        if not sys.stdin.isatty():
            return False
        print("\n".join(promote.describe(found)))
        return input(f"Type 'yes' to open the pull request into {promote.TARGET}: ").strip() == "yes"

    found, opened = promote.promote(args.repo, (lambda _: True) if args.yes else ask_promote, dry_run=args.dry_run)
    if opened is None:
        print(f"{found.title}\n\n{promote.body(found)}")
        return 0
    if opened.created:
        print(f"Opened {opened.url}\nMerge it by hand with a merge commit, using the bypass; this tool never merges into {promote.TARGET}.")
    else:
        print(f"Already open: {opened.url}\nIts description was not changed.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="renovate_merge", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    summary = commands.add_parser("summary", help="read the open pull requests and write the summary")
    summary.add_argument("--repo", type=Path, default=None, help="the checkout; default: the git root of the current directory")
    summary.add_argument("--base", default=None, help=f"the branch to read; default: git config {settings.SECTION}.{settings.BASE}, else {DEFAULT_BASE}")
    summary.add_argument("--out", type=Path, default=None)
    summary.add_argument(
        "--allow-main",
        action="store_true",
        help="read pull requests into main, for a repository where a merge there deploys nothing; "
        f"also set by git config {settings.SECTION}.{settings.ALLOW_MAIN}",
    )
    summary.add_argument("--full", action="store_true", help="print the whole summary, every package's notes, instead of one line per pull request")
    summary.add_argument("--notes-characters", type=int, default=report.DEFAULT_NOTES_CHARACTERS, help="how much of each package's release notes to print")
    showing_parser = commands.add_parser("show", help="print one or more pull requests of a summary, with the lines that matched marked")
    showing_parser.add_argument(
        "arguments", nargs="+", metavar="[SUMMARY.json] PR", help="pull request numbers, after the summary.json to read when it is not the default"
    )
    showing_parser.add_argument("--repo", type=Path, default=None, help="the checkout; default: the git root of the current directory")
    showing_parser.add_argument("--package", default="", help="only the packages whose name contains this, for a grouped pull request")
    showing_parser.add_argument("--flagged", action="store_true", help="only the matched lines, each with the line before and after it")
    showing_parser.add_argument("--full", action="store_true", help="every package's notes in full, not cut")
    showing_parser.add_argument("--no-pager", dest="plain", action="store_true", help="print plainly: no pager and no colour")
    acknowledging_parser = commands.add_parser("ack", help="mark pull requests whose notes you have read, so merge includes them")
    acknowledging_parser.add_argument(
        "arguments", nargs="*", metavar="[SUMMARY.json] PR", help="pull request numbers, after the summary.json when it is not the default"
    )
    acknowledging_parser.add_argument("--repo", type=Path, default=None, help="the checkout; default: the git root of the current directory")
    mode = acknowledging_parser.add_mutually_exclusive_group()
    mode.add_argument("--clear", action="store_true", help="remove the mark from these pull requests")
    mode.add_argument("--list", action="store_true", help="list the marks and whether each still holds")
    merging_parser = commands.add_parser("merge", help="merge the pull requests of a summary")
    merging_parser.add_argument(
        "arguments",
        nargs="*",
        metavar="[SUMMARY.json] [PR ...]",
        help="the summary.json written by `summary` (default: the one `summary` writes by default), then pull request numbers to merge whatever "
        "their level; no numbers means every one at level `none`",
    )
    merging_parser.add_argument("--repo", type=Path, default=None, help="the checkout; default: the git root of the current directory")
    merging_parser.add_argument("--yes", action="store_true", help="merge without asking")
    merging_parser.add_argument(
        "--allow-main",
        action="store_true",
        help=f"merge a summary of main, confirmed by typing main; not with --yes; also set by git config {settings.SECTION}.{settings.ALLOW_MAIN}",
    )
    merging_parser.add_argument(
        "--require-check",
        action="append",
        default=[],
        metavar="NAME",
        help="wait for this check instead of the manifest or the rulesets, which a private repository on a free plan does not serve; repeat for each",
    )
    merging_parser.add_argument("--dry-run", action="store_true", help="report what each pull request would do and merge nothing")
    merging_parser.add_argument("--keep-summary", action="store_true", help="leave the summary files in place once none of its pull requests is open")
    promoting_parser = commands.add_parser("promote", help="open the pull request that promotes maintenance into main")
    promoting_parser.add_argument("--repo", type=Path, default=None, help="the checkout; default: the git root of the current directory")
    promoting_parser.add_argument("--yes", action="store_true", help="open it without asking")
    promoting_parser.add_argument("--dry-run", action="store_true", help="print the title and description and open nothing")
    args = parser.parse_args(argv)
    commands_run = {"summary": summarise, "show": showing, "ack": acknowledging, "merge": merging, "promote": promoting}
    try:
        resolve(args)
        return commands_run[args.command](args)
    except (view.ViewError, ack.AckError, promote.PromoteError, MergeError, GhError, CommandError, subprocess.SubprocessError, OSError, ValueError) as error:
        print(f"renovate_merge: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
