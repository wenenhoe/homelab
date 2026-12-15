"""The verdict on one Renovate pull request: it can hold a candidate back and never adds one."""

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest
from _bodies import BREAKING_NOTES, PLAIN_NOTES, body
from renovate_merge import decide
from renovate_merge.decide import CANDIDATE, ENABLE, HELD, HOLD, SKIP, Proposal, Verdict
from renovate_merge.digest import DIGEST_REFRESH_BRANCH

BODIES = Path(__file__).parent / "bodies"
OLD = "sha256:" + "a" * 64
NEW = "sha256:" + "b" * 64
UNEXERCISED = "tools/openbao_utils/scripts/snapshot-push.sh"
REFRESH_BODY = (BODIES / "pr-862.txt").read_text(encoding="utf-8")
REFRESH_DIFF = f"diff --git a/f.yaml b/f.yaml\n--- a/f.yaml\n+++ b/f.yaml\n@@ -1 +1 @@\n-    image: x:1@{OLD}\n+    image: x:1@{NEW}\n"


def patch_bump(**changes: object) -> Proposal:
    return replace(
        Proposal(
            number=7,
            author="wenenhoe-renovate[bot]",
            base=decide.BASE,
            branch="renovate/tool-1.x",
            labels=frozenset({CANDIDATE}),
            body=body("example/tool", "1.4.2", "1.4.3", PLAIN_NOTES),
            files=("docker/app/compose.yaml",),
            diff="",
        ),
        **changes,
    )


def refresh(**changes: object) -> Proposal:
    return patch_bump(**({"branch": DIGEST_REFRESH_BRANCH, "body": REFRESH_BODY, "diff": REFRESH_DIFF} | changes))


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        pytest.param("1.4.2", "1.4.3", "patch", id="patch"),
        pytest.param("v10.4.0", "v10.4.1", "patch", id="v-prefix"),
        pytest.param("2.11.7-builder", "2.11.9-builder", "patch", id="same-suffix"),
        pytest.param("1.4.2@" + OLD, "1.4.3@" + NEW, "patch", id="with-digests"),
        pytest.param("1.4.2", "1.5.0", "other", id="minor"),
        pytest.param("1.4.2", "2.0.0", "other", id="major"),
        pytest.param("4.55", "4.56", "other", id="two-part-version"),
        pytest.param("2.11.7", "2.11.9-builder", "other", id="suffix-added"),
        pytest.param("1.4.2-rc1", "1.4.3-rc1", "other", id="pre-release"),
        pytest.param("e40b94d", "4e2425f", "digest", id="short-digests"),
        pytest.param(OLD, NEW, "digest", id="long-digests"),
        pytest.param("1.4.2", "4e2425f", "other", id="version-to-digest"),
    ],
)
def test_step_names_what_a_change_is(old: str, new: str, expected: str) -> None:
    assert decide.step(old, new) == expected


@pytest.mark.parametrize("login", ["wenenhoe-renovate[bot]", "app/wenenhoe-renovate"])
def test_the_app_is_known_by_the_name_the_api_and_the_gh_cli_give_it(login: str) -> None:
    assert decide.decide(patch_bump(author=login), frozenset()) == Verdict(ENABLE)


def test_a_patch_bump_with_clean_notes_is_enabled() -> None:
    assert decide.decide(patch_bump(), frozenset()) == Verdict(ENABLE)


def test_a_digest_refresh_with_a_digest_only_diff_is_enabled() -> None:
    assert decide.decide(refresh(), frozenset()) == Verdict(ENABLE)


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        pytest.param({"author": "someone"}, "the author is someone", id="another-author"),
        pytest.param({"base": "main"}, "it targets main", id="another-base"),
        pytest.param({"labels": frozenset()}, "did not label it", id="no-label"),
        pytest.param({"labels": frozenset({HOLD})}, "did not label it", id="only-the-hold-label"),
    ],
)
def test_a_pull_request_renovates_rules_did_not_name_is_not_a_candidate(changes: dict, reason: str) -> None:
    verdict = decide.decide(patch_bump(**changes), frozenset())

    assert verdict.action == SKIP
    assert reason in verdict.reasons[0]


def test_text_in_the_description_cannot_make_a_pull_request_a_candidate() -> None:
    text = body("example/tool", "1.4.2", "1.4.3", PLAIN_NOTES) + "\nautomerge-candidate\n"

    assert decide.decide(patch_bump(labels=frozenset(), body=text), frozenset()).action == SKIP


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        pytest.param({"labels": frozenset({CANDIDATE, HOLD})}, f"labelled `{HOLD}`", id="hold-label"),
        pytest.param({"body": body("example/tool", "1.4.2", "1.4.3", BREAKING_NOTES)}, "level `breaking`", id="flagged-notes"),
        pytest.param({"body": body("example/tool", "1.4.2", "1.5.0", PLAIN_NOTES)}, "not every update is a patch", id="minor-bump"),
        pytest.param({"body": body("example/tool", "1.4.2", "2.0.0", PLAIN_NOTES)}, "not every update is a patch", id="major-bump"),
        pytest.param({"body": body("example/tool", "e40b94d", "4e2425f", PLAIN_NOTES)}, "not every update is a patch", id="digest-row"),
        pytest.param({"body": "no table here"}, "no table of updates", id="no-table"),
        pytest.param({"files": (UNEXERCISED,)}, "no job runs", id="unexercised-pin"),
        pytest.param({"files": ()}, "list of changed files was not read", id="no-files"),
    ],
)
def test_a_patch_bump_is_held_back_for_each_of_these(changes: dict, reason: str) -> None:
    verdict = decide.decide(patch_bump(**changes), frozenset({UNEXERCISED}))

    assert verdict.action == HELD
    assert any(reason in item for item in verdict.reasons)


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        pytest.param({"diff": f"diff --git a/f b/f\n-image: x:2@{NEW}\n+image: x:1@{OLD}\n"}, "tag-change", id="tag-put-back"),
        pytest.param({"diff": ""}, "diff of the digest refresh was not read", id="no-diff"),
        pytest.param({"diff": decide.UNREADABLE_DIFF}, "diff of the digest refresh was not read", id="unreadable-diff"),
        pytest.param({"body": body("example/tool", "1.4.2", "1.4.3", PLAIN_NOTES)}, "not every update is a digest", id="a-version-row"),
    ],
)
def test_a_digest_refresh_is_held_back_for_each_of_these(changes: dict, reason: str) -> None:
    verdict = decide.decide(refresh(**changes), frozenset())

    assert verdict.action == HELD
    assert any(reason in item for item in verdict.reasons)


def test_a_refresh_that_carries_only_the_lookup_notice_is_still_enabled() -> None:
    notice = "> [!WARNING]\n> Some dependencies could not be looked up. Check the [Dependency Dashboard](../issues/555) for more information.\n\n"

    assert decide.decide(refresh(body=notice + REFRESH_BODY), frozenset()).action == ENABLE


def test_the_summary_names_the_action() -> None:
    assert decide.markdown(patch_bump(), Verdict(ENABLE)).startswith("## #7: Enable auto-merge")
    assert decide.markdown(patch_bump(), Verdict(HELD, ("why",))).startswith("## #7: Label `needs-manual-review`\n\n- why")


class TestCommandLine:
    def inputs(self, tmp_path: Path, proposal: Proposal) -> list[str]:
        record = {
            "number": proposal.number,
            "author": {"login": proposal.author},
            "baseRefName": proposal.base,
            "headRefName": proposal.branch,
            "labels": [{"name": name} for name in sorted(proposal.labels)],
            "body": proposal.body,
        }
        (tmp_path / "pr.json").write_text(json.dumps(record), encoding="utf-8")
        (tmp_path / "files.txt").write_text("\n".join(proposal.files) + "\n", encoding="utf-8")
        (tmp_path / "diff.txt").write_text(proposal.diff, encoding="utf-8")
        (tmp_path / "list.txt").write_text("# a comment\n\ntools/x.py\n", encoding="utf-8")
        names = ("pr.json", "files.txt", "diff.txt", "list.txt")
        flags = ("--pr", "--files", "--diff", "--unexercised")
        return [item for flag, name in zip(flags, names, strict=True) for item in (flag, str(tmp_path / name))]

    def test_it_prints_the_verdict_and_exits_zero_for_a_held_pull_request(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        argv = self.inputs(tmp_path, patch_bump(files=("tools/x.py",)))

        assert decide.main(argv) == 0
        assert "Label `needs-manual-review`" in capsys.readouterr().out

    @pytest.mark.parametrize(
        ("proposal", "action"),
        [
            pytest.param(patch_bump(), ENABLE, id="enable"),
            pytest.param(patch_bump(files=("tools/x.py",)), HELD, id="hold"),
            pytest.param(patch_bump(labels=frozenset()), SKIP, id="skip"),
        ],
    )
    def test_it_writes_the_action_for_the_workflow_to_read(self, tmp_path: Path, proposal: Proposal, action: str) -> None:
        verdict = tmp_path / "verdict.txt"

        assert decide.main([*self.inputs(tmp_path, proposal), "--verdict", str(verdict)]) == 0
        assert verdict.read_text(encoding="utf-8") == action + "\n"

    def test_it_reads_a_missing_diff_file_of_a_refresh_as_unread(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        argv = self.inputs(tmp_path, refresh())
        (tmp_path / "diff.txt").unlink()

        assert decide.main(argv) == 0
        assert "diff of the digest refresh was not read" in capsys.readouterr().out

    def test_it_exits_two_when_an_input_cannot_be_read(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        argv = self.inputs(tmp_path, patch_bump())
        (tmp_path / "pr.json").write_text("not json", encoding="utf-8")

        assert decide.main(argv) == 2
        assert "cannot read the inputs" in capsys.readouterr().err


class TestRefreshOfAPinNoJobRuns:
    """A refresh moves a digest everywhere it is written, so a pin that no job runs is covered when a file a job reads carries the same reference."""

    SCRIPT = "tools/openbao_utils/scripts/snapshot-push.sh"
    REF = f"example/app:1.2@{NEW}"

    def diff(self, *files: tuple[str, str]) -> str:
        return "".join(f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n-{old}\n+{new}\n" for path, old, new in files)

    def refresh_with(self, diff: str) -> Proposal:
        return refresh(diff=diff, files=tuple(re.findall(r"^diff --git a/(\S+) ", diff, re.MULTILINE)))

    def test_it_is_enabled_when_a_file_a_job_runs_carries_the_same_reference(self) -> None:
        old = f"example/app:1.2@{OLD}"
        diff = self.diff(("docker/app/compose.yaml", f"    image: {old}", f"    image: {self.REF}"), (self.SCRIPT, f"IMAGE={old}", f"IMAGE={self.REF}"))

        assert decide.decide(self.refresh_with(diff), frozenset({self.SCRIPT})) == Verdict(ENABLE)

    def test_it_is_held_when_only_the_unexercised_file_carries_the_reference(self) -> None:
        old = f"example/app:1.2@{OLD}"
        diff = self.diff(
            ("docker/app/compose.yaml", f"    image: other/app:1@{OLD}", f"    image: other/app:1@{NEW}"), (self.SCRIPT, f"IMAGE={old}", f"IMAGE={self.REF}")
        )

        verdict = decide.decide(self.refresh_with(diff), frozenset({self.SCRIPT}))

        assert verdict.action == HELD
        assert any(f"no other changed file carries: {self.SCRIPT}" in item for item in verdict.reasons)

    def test_it_is_held_when_the_unexercised_file_gains_no_reference(self) -> None:
        diff = self.diff(("docker/app/compose.yaml", f"image: x:1@{OLD}", f"image: x:1@{NEW}"), (self.SCRIPT, "A=1", "A=2"))

        assert decide.decide(self.refresh_with(diff), frozenset({self.SCRIPT})).action == HELD
