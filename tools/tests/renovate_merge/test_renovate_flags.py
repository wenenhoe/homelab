import pytest
from renovate_merge import flags
from renovate_merge.changelog import MAJOR, OTHER, PRE_1_0_MINOR, Update
from renovate_merge.flags import Flag


@pytest.mark.parametrize(
    ("line", "category"),
    [
        pytest.param("#### ⚠ BREAKING CHANGES", "breaking", id="shouted"),
        pytest.param("This is a breaking change for plugin authors", "breaking", id="lower-case-phrase"),
        pytest.param("The new format is not backwards compatible", "breaking", id="not-backwards-compatible"),
        pytest.param("feat(api)!: drop the v1 endpoint", "breaking", id="conventional-commit-bang"),
        pytest.param("#### ⚠ BREAKING CHANGES", "warning", id="warning-sign"),
        pytest.param("The `--legacy` flag was removed", "removal", id="removed"),
        pytest.param("Drops support for Python 3.9", "removal", id="drops-support"),
        pytest.param("Docker is no longer required", "removal", id="no-longer"),
        pytest.param("`--old` is deprecated", "deprecation", id="deprecated"),
        pytest.param("See the migration guide before upgrading", "migration", id="migration"),
        pytest.param("The timeout now defaults to 30 seconds", "default", id="now-defaults"),
        pytest.param("Changed the default for `retries`", "default", id="changed-default"),
    ],
)
def test_scan_names_the_category_of_a_line(line: str, category: str) -> None:
    assert category in {flag.category for flag in flags.scan(line)}


@pytest.mark.parametrize(
    "line",
    [
        pytest.param("Fix a crash when the config file is empty", id="plain-fix"),
        pytest.param("Breaking the build into two jobs", id="word-breaking-alone"),
        pytest.param("Improve the removable media detection hint", id="word-inside-another-word"),
        pytest.param("Bump the bundled certificates", id="bump"),
        pytest.param("- fix: remove stray items keyword from the model", id="routine-fix-that-removes"),
        pytest.param("- [`0ea1cec`](https://example.test/c/0ea1cec) refactor: remove a parameter", id="routine-refactor-with-commit-link"),
        pytest.param("- **workers/global:** migrate flat dashboard CLI flags", id="feature-that-migrates-its-own-flags"),
    ],
)
def test_scan_leaves_ordinary_lines_alone(line: str) -> None:
    assert flags.scan(line) == []


def test_scan_still_reads_a_routine_entry_that_states_a_break() -> None:
    assert {flag.category for flag in flags.scan("- fix!: remove the legacy flag")} == {"breaking"}


def test_scan_cuts_a_long_line_and_collapses_its_spacing() -> None:
    found = flags.scan("removed   " + "x" * 400)

    assert [flag.line for flag in found] == ["removed " + "x" * (flags.MAX_LINE - len("removed ") - 1) + "…"]


def test_scan_reports_a_line_once_for_each_category_it_matches() -> None:
    assert {flag.category for flag in flags.scan("BREAKING: the flag was removed")} == {"breaking", "removal"}


@pytest.mark.parametrize(
    ("changes", "found", "expected"),
    [
        pytest.param([], [], flags.LEVEL_NONE, id="nothing"),
        pytest.param([Update("a", "1.0.0", "1.0.1", OTHER)], [], flags.LEVEL_NONE, id="patch-no-matches"),
        pytest.param([Update("a", "1.0.0", "2.0.0", MAJOR)], [], flags.LEVEL_BREAKING, id="major-alone"),
        pytest.param([], [Flag("breaking", "x")], flags.LEVEL_BREAKING, id="stated-breaking"),
        pytest.param([], [Flag("warning", "x")], flags.LEVEL_BREAKING, id="warning"),
        pytest.param([], [Flag("removal", "x")], flags.LEVEL_NOTABLE, id="removal-alone"),
        pytest.param([Update("a", "0.1.0", "0.2.0", PRE_1_0_MINOR)], [], flags.LEVEL_NOTABLE, id="pre-1-minor"),
        pytest.param([Update("a", "0.1.0", "0.2.0", PRE_1_0_MINOR)], [Flag("breaking", "x")], flags.LEVEL_BREAKING, id="strongest-wins"),
    ],
)
def test_level(changes: list[Update], found: list[Flag], expected: str) -> None:
    assert flags.level(changes, found) == expected


BENTOPDF_NOTES = """### [`v2.8.12`](https://example.test/releases/tag/v2.8.12): Sort and nginx fix - v2.8.12

> \\[!WARNING]
> Docker images now ship nginx 1.31.9, which fixes the ten nginx CVEs published on Nov 18 (including CVE-2026-123007).
> **All users are strongly advised to upgrade to v2.8.12 immediately.**

#### New

- Sort your file lists by name, modified date or size.

#### Fixes

- Workflows: pages with JPEG2000 images no longer render blank, and the Remove Blank Pages node works again.
- Polish is now detected correctly as a language.
"""


def test_scan_reads_a_github_alert_and_a_cve_and_not_a_fix_that_says_no_longer() -> None:
    found = flags.scan(BENTOPDF_NOTES)

    assert [(flag.category, flag.line[:40]) for flag in found] == [
        ("alert", "> \\[!WARNING]"),
        ("security", "> Docker images now ship nginx 1.31.9, w"),
    ]
    assert flags.level([], found) == flags.LEVEL_NOTABLE


@pytest.mark.parametrize("heading", ["#### Fixes", "##### 🦋 Bug Fixes", "### Fixed", "## Bugfixes"])
def test_scan_leaves_the_weaker_words_alone_under_a_heading_of_fixes(heading: str) -> None:
    assert flags.scan(f"{heading}\n\n- Pages no longer render blank\n- Removed a stray warning") == []


def test_scan_reads_the_weaker_words_again_under_the_next_heading() -> None:
    found = flags.scan("#### Fixes\n\n- Pages no longer render blank\n\n#### Changes\n\n- Docker is no longer required")

    assert [(flag.category, flag.line) for flag in found] == [("removal", "- Docker is no longer required")]


def test_scan_does_not_take_a_release_title_that_says_fix_for_a_section_of_fixes() -> None:
    found = flags.scan("### [v2.8.12](https://example.test): Sort and nginx fix\n\n- Docker is no longer required")

    assert [flag.category for flag in found] == ["removal"]


def test_scan_still_reads_a_breaking_change_under_a_heading_of_fixes() -> None:
    assert [flag.category for flag in flags.scan("#### Fixes\n\n- BREAKING: the flag was changed")] == ["breaking"]


@pytest.mark.parametrize("empty", ["* *Nothing*", "- None", "* n/a", "- No changes."])
@pytest.mark.parametrize("heading", ["##### Deprecated", "##### Removed", "#### 🗑 Removals", "### Deprecations"])
def test_scan_ignores_a_removed_or_deprecated_heading_with_nothing_under_it(heading: str, empty: str) -> None:
    assert flags.scan(f"{heading}\n\n{empty}\n\n##### Fixed\n\n* A fix") == []


def test_scan_ignores_a_removed_heading_followed_directly_by_the_next_heading() -> None:
    assert flags.scan("##### Removed\n\n##### Fixed\n\n* A fix") == []


def test_scan_ignores_a_removed_heading_at_the_end_of_the_text() -> None:
    assert flags.scan("- A change\n\n##### Removed") == []


def test_scan_reports_a_removed_heading_with_an_entry_under_it() -> None:
    found = flags.scan("##### Removed\n\n* The `--legacy` option\n\n* Python 3.9 support")

    assert [(flag.category, flag.line) for flag in found] == [("removal", "##### Removed")]


def test_scan_reports_a_deprecated_heading_with_an_entry_under_it() -> None:
    assert [(flag.category, flag.line) for flag in flags.scan("##### Deprecated\n\n* `--old` will go in 3.0")] == [("deprecation", "##### Deprecated")]


def test_a_line_of_exactly_the_longest_length_is_kept_whole() -> None:
    line = "removed " + "x" * (flags.MAX_LINE - len("removed "))

    assert [flag.line for flag in flags.scan(line)] == [line]


def test_a_blank_line_does_not_end_the_scan() -> None:
    assert [flag.category for flag in flags.scan("\n\n   \nThe flag was removed")] == ["removal"]


def test_a_listing_heading_with_nothing_under_it_does_not_hide_what_follows() -> None:
    text = "### Removed\nNothing\n### Notes\nThe flag was removed"

    assert [(flag.category, flag.line) for flag in flags.scan(text)] == [("removal", "The flag was removed")]


# Lines from the release notes of the pull requests merged into `maintenance` from 30 October to 11 December 2026, which the word search flagged
# and nobody needed to read: the project tidying itself, a fix described by what no longer goes wrong, or a rename of a file in a file system.
@pytest.mark.parametrize(
    "line",
    [
        pytest.param(
            "- filer: rename a directory that holds a hard link on SQL stores by [@a](https://example.test/a) in [#13001](https://example.test/1)",
            id="rename-of-a-file",
        ),
        pytest.param(
            "- `weighted_round_robin` no longer panics with fewer weights than upstreams, and no longer picks an unavailable upstream", id="no-longer-panics"
        ),
        pytest.param("- connections and sockets are no longer leaked when a protocol upgrade (e.g. WebSocket) fails during setup", id="no-longer-leaked"),
        pytest.param("- HTTP/1.1 uploads that time out with a little body left no longer hang instead of sending the error response.", id="no-longer-hang"),
        pytest.param("- headers you set yourself (like `Strict-Transport-Security`) are no longer lost when the upstream responds", id="no-longer-lost"),
        pytest.param("- request-only `expression`s in `lb_retry_match` no longer retry successful responses (a regression since 2.11.3)", id="no-longer-retry"),
        pytest.param("- Remove the stale C4 known-defect test demonstrators, whose quick-start defects are already fixed", id="remove-the-stale"),
        pytest.param("- Remove unused known-defect test imports left after resolving several low-severity findings.", id="remove-unused"),
        pytest.param("- Remove the nonexistent `deploy` Nox session from the Contributors Guide", id="remove-nonexistent"),
        pytest.param("- remove obsolete JSON module declarations ([#47869](https://example.test/1)) ([2e4c5d4](https://example.test/c))", id="remove-obsolete"),
        pytest.param("- show PR body truncation dropping the controls ([#47653](https://example.test/1))", id="dropping-the-controls"),
        pytest.param(
            "- helm: drop the 4.53 vector metrics render guard by [@a](https://example.test/a) in [#12672](https://example.test/1)", id="drop-the-guard"
        ),
        pytest.param(
            "- api-change:`wickr`: Adds support for tagging networks, including operations to add, remove, and list resource tags", id="aws-api-change-remove"
        ),
        pytest.param("- api-change:`network-firewall`: Releasing Firewall Proxy API and deprecating Egress Proxy API.", id="aws-api-change-deprecating"),
        pytest.param("- bugfix:TLS: Refresh the vendored CA bundle to remove expired root certificates and add roots that were missing.", id="aws-bugfix"),
    ],
)
def test_scan_leaves_alone_the_lines_that_were_false_positives(line: str) -> None:
    assert flags.scan(line) == []


@pytest.mark.parametrize(
    ("line", "category"),
    [
        pytest.param("##### Removal of the `docker` command-line tool [renovatebot/base-image#3187](https://example.test/1)", "removal", id="removal-heading"),
        pytest.param("In Renovate 45, we have removed the `docker` CLI.", "removal", id="removed"),
        pytest.param("When installing the `golang` tool, we no longer install the tooling for the Bazaar and Mercurial", "removal", id="no-longer-install"),
        pytest.param("Renovate will no longer do this by default, and requires:", "removal", id="no-longer-do-this"),
        pytest.param("- Dropped support for EoL Python 3.8, 3.9.", "removal", id="dropped-support"),
        pytest.param("must remove the module from `kernel_modules_blocklist`; the role README describes how.", "removal", id="must-remove"),
        pytest.param("The old `CallSpec2` alias remains available for now and will be removed in pytest 10 or 11.", "removal", id="will-be-removed"),
        pytest.param("- **config:** remove deprecated hostRules.dnsCache option ([#47161](https://example.test/1))", "deprecation", id="remove-deprecated"),
    ],
)
def test_scan_still_reads_the_lines_that_were_true_positives(line: str, category: str) -> None:
    assert category in {flag.category for flag in flags.scan(line)}


@pytest.mark.parametrize(
    "heading", ["##### Miscellaneous Chores", "### What's Changed", "#### Features", "##### Documentation", "#### New", "##### Build System"]
)
def test_scan_leaves_the_weaker_words_alone_under_a_heading_of_routine_work(heading: str) -> None:
    assert flags.scan(f"{heading}\n\n- Remove a tar backup that failed instead of keeping it\n- Docker is no longer required") == []


def test_scan_leaves_a_heading_of_changes_to_be_read() -> None:
    assert [flag.category for flag in flags.scan("#### Changes\n\n- Docker is no longer required")] == ["removal"]


def test_scan_reports_a_line_that_the_notes_repeat_once() -> None:
    line = "- **config:** remove deprecated hostRules.dnsCache option ([#47161](https://example.test/1))"

    assert [(flag.category, flag.line) for flag in flags.scan(f"{line}\n\n{line}")] == [(flag.category, flag.line) for flag in flags.scan(line)]


def test_a_caution_alert_is_a_warning_and_holds_the_pull_request_back() -> None:
    found = flags.scan("> \\[!CAUTION]\n> Upgrading from 2.x deletes the cache directory.")

    assert [flag.category for flag in found] == ["warning"]
    assert flags.level([], found) == flags.LEVEL_BREAKING


def test_a_warning_alert_is_read_under_a_heading_of_routine_work_too() -> None:
    assert [flag.category for flag in flags.scan("#### Features\n\n> \\[!WARNING]\n> Read this first")] == ["alert"]


def test_a_security_line_is_shown_and_does_not_raise_the_level() -> None:
    found = flags.scan("- Updated `cross-spawn` from `7.0.6` to `7.1.0` to address a security advisory.\n- Fixes CVE-2026-1234")

    assert {flag.category for flag in found} == {"security"}
    assert flags.level([], found) == flags.LEVEL_NONE


def test_a_security_line_beside_a_removal_leaves_the_level_at_the_removals() -> None:
    found = flags.scan("- Fixes CVE-2026-1234\n- Docker is no longer required")

    assert flags.level([], found) == flags.LEVEL_NOTABLE


def test_a_major_version_that_fixes_a_cve_is_still_breaking() -> None:
    assert flags.level([Update("a", "1.0.0", "2.0.0", MAJOR)], flags.scan("Fixes CVE-2026-1234")) == flags.LEVEL_BREAKING


LOOKUP_NOTICE = """> [!WARNING]
> Some dependencies could not be looked up. Check the [Dependency Dashboard](../issues/555) for more information.

---
"""


def test_the_notice_that_some_dependencies_could_not_be_looked_up_is_shown_and_does_not_hold_the_pull_request() -> None:
    found = flags.own_warnings(LOOKUP_NOTICE)

    assert [(flag.category, flag.line[:48]) for flag in found] == [("notice", "> [!WARNING] Some dependencies could not be look")]
    assert flags.level([], found) == flags.LEVEL_NONE


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("> [!WARNING]\n> Renovate could not rebase this branch.", id="another-warning-block"),
        pytest.param("> [!CAUTION]\n> Some dependencies could not be looked up. Check the cache.", id="caution-that-borrows-the-words"),
        pytest.param("⚠️ CODERABBIT_SHA256 (tools/coderabbit-review/Dockerfile) is NOT updated by this PR", id="the-repositorys-own-note"),
    ],
)
def test_any_other_warning_of_renovates_holds_the_pull_request(text: str) -> None:
    found = flags.own_warnings(text)

    assert [flag.category for flag in found] == ["warning"]
    assert flags.level([], found) == flags.LEVEL_BREAKING


def test_a_warning_block_names_what_it_warns_of() -> None:
    [flag] = flags.own_warnings("> [!WARNING]\n> Renovate could not rebase\n> this branch.\n\nafter")

    assert flag.line == "> [!WARNING] Renovate could not rebase this branch."
