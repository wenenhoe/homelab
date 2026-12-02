"""python3 -m deliver_series.commit --model NAME -m SUBJECT [-m PARAGRAPH]... [--all] [--base BRANCH]

Make one commit with the form `docs/topics/engineering/conventions.md#commits` gives, so none of it is typed by hand: the author is the
maintainer (the newest author on `origin/<base>` who is not a bot), the committer the session's, both dates now at +0800, and the trailer
`Co-Authored-By: NAME <noreply@anthropic.com>` is added. Each `-m` is a paragraph, the first the subject. The message is checked before
anything is committed, with the checks a delivery makes, so a subject that is too long or a message that holds a session link is refused
here. What is staged is committed; `--all` stages everything first. No hook runs: `python -m deliver_series.hooks` runs them with the
ones this machine cannot run skipped, and a delivery runs them again on every commit.
Runs only where CLAUDE_CODE_REMOTE is `true`.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path

from land_series.run import CommandError, checked

from deliver_series.form import Commit, problems
from deliver_series.repo import RepoError, fetch_base, maintainer, toplevel
from deliver_series.repository import HOMELAB

OFFSET = timezone(timedelta(hours=8))


class CommitRefused(Exception):
    """The commit was not made, for the reason given."""


def stamp(now: datetime | None = None) -> str:
    """The time in the form the dates take: `2026-12-02T19:25:48+0800`."""
    return (now or datetime.now(OFFSET)).astimezone(OFFSET).strftime("%Y-%m-%dT%H:%M:%S") + HOMELAB.date_offset.strip()


def build_message(paragraphs: Sequence[str], model: str) -> str:
    return "\n\n".join([*(paragraph.strip() for paragraph in paragraphs), f"Co-Authored-By: {model.strip()} <{HOMELAB.trailer_email}>"])


def make(checkout: Path, paragraphs: Sequence[str], model: str, base: str, stage_all: bool, now: datetime | None = None) -> str:
    """Commit what is staged; return the new commit's SHA."""
    if not paragraphs or not paragraphs[0].strip():
        raise CommitRefused("the commit needs a subject: give it with -m")
    if not model.strip():
        raise CommitRefused("--model names the model for the Co-Authored-By trailer")
    who = maintainer(checkout, fetch_base(checkout, base))
    when = stamp(now)
    message = build_message(paragraphs, model)
    shown = when.replace("T", " ", 1).replace(
        HOMELAB.date_offset.strip(), HOMELAB.date_offset
    )  # the way `git log --format=%ai` writes it, as a commit read back has it
    if found := problems(Commit("", who, HOMELAB.committer, shown, shown, message), who):
        raise CommitRefused("the commit does not have the commit form:\n- " + "\n- ".join(found))
    if "\0" in message:
        raise CommitRefused("the message holds a NUL byte")
    try:
        if stage_all:
            checked(["git", "-C", str(checkout), "add", "--all"])
        if not checked(["git", "-C", str(checkout), "diff", "--cached", "--name-only"]).text:
            raise CommitRefused("nothing is staged; stage the change or give --all")
        env = {
            "GIT_AUTHOR_NAME": who.name,
            "GIT_AUTHOR_EMAIL": who.email,
            "GIT_AUTHOR_DATE": when,
            "GIT_COMMITTER_NAME": HOMELAB.committer.name,
            "GIT_COMMITTER_EMAIL": HOMELAB.committer.email,
            "GIT_COMMITTER_DATE": when,
        }
        checked(["git", "-C", str(checkout), "commit", "--quiet", "--no-verify", "--cleanup=verbatim", "-F", "-"], stdin=message.encode(), env=env)
        return checked(["git", "-C", str(checkout), "rev-parse", "HEAD"]).text
    except CommandError as error:
        raise CommitRefused(str(error)) from error


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="deliver_series.commit", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-m", dest="paragraphs", action="append", default=[], metavar="PARAGRAPH", help="a paragraph of the message; the first is the subject")
    parser.add_argument("--model", required=True, help="the model's name in the Co-Authored-By trailer, as the session gives it")
    parser.add_argument("--all", action="store_true", help="stage every change first")
    parser.add_argument("--base", default=HOMELAB.default_base, help=f"the branch the series lands on (default: {HOMELAB.default_base})")
    parser.add_argument("--repo", type=Path, default=Path(), help="the checkout (default: the one the current directory is in)")
    args = parser.parse_args(argv)
    variable, value = HOMELAB.session_variable
    try:
        if os.environ.get(variable) != value:
            raise CommitRefused(f"this runs only where {variable} is `{value}`; it is for a session on a machine that is thrown away")
        sha = make(toplevel(args.repo), args.paragraphs, args.model, args.base, args.all)
    except (CommitRefused, RepoError) as error:
        print(f"deliver_series.commit: {error}", file=sys.stderr)
        return 1
    print(f"{sha}  {args.paragraphs[0].strip()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
