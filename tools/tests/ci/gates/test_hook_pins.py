"""Tests for the Renovate configuration that tracks the pre-commit hook pins (ADR 0096): the regex
manager that reads a hook repository pinned as `rev: <sha> # <tag>`, the rule that turns the built-in
pre-commit manager's github-tags handling off, the versioning of shellcheck-py, and the one file the
managers read, and ci.gates.hook_pins, which fails a hook that is not pinned. Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from ci import json5
from ci.gates import hook_pins

REPO_ROOT = Path(__file__).resolve().parents[4]
CONFIG_FILE = ".config/.pre-commit-config.yaml"
SYMLINK = ".pre-commit-config.yaml"

PINNED = """\
repos:
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: 3e8a8703264a2f4a69428a0aa4dcb512790b2c8c # v6.0.0
    hooks:
      - id: check-yaml
  - repo: https://github.com/docker-compose-linter/pre-commit-dclint
    rev: 660c1bccc347b29ed08bb2adef7012fccd409220 # v3.1.0
    hooks:
      - id: dclint-docker
  - repo: https://github.com/shellcheck-py/shellcheck-py
    rev: a6564f5d57444e123433a5c9af733e3975c77229 # v0.11.0.1-1
    hooks:
      - id: shellcheck
"""

TAGGED = """\
repos:
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v6.0.0
    hooks:
      - id: check-yaml
"""


@pytest.fixture(scope="module")
def config() -> dict:
    return json5.loads((REPO_ROOT / ".github/renovate.json5").read_text())


@pytest.fixture(scope="module")
def manager(config: dict) -> dict:
    (found,) = [m for m in config["customManagers"] if m["description"].startswith("Pre-commit hook repositories")]
    return found


@pytest.fixture(scope="module")
def config_text() -> str:
    return (REPO_ROOT / CONFIG_FILE).read_text()


def python_pattern(pattern: str) -> re.Pattern[str]:
    # Renovate writes a named group as `(?<name>` and wraps a file pattern in slashes; Python writes `(?P<name>`.
    body = pattern[1:-1] if pattern.startswith("/") and pattern.endswith("/") else pattern
    return re.compile(re.sub(r"\(\?<(?=[A-Za-z])", "(?P<", body))


def matches(manager: dict, text: str) -> list[re.Match[str]]:
    return [m for pattern in manager["matchStrings"] for m in python_pattern(pattern).finditer(text)]


def reads_file(patterns: list[str], path: str) -> bool:
    return any(python_pattern(pattern).search(path) for pattern in patterns)


def image_managers(config: dict) -> list[dict]:
    return [m for m in config["customManagers"] if m["description"].startswith("The image the ") and "hook runs" in m["description"]]


def render(template: str, values: dict[str, str]) -> str:
    return re.sub(r"\{\{\{(\w+)\}\}\}", lambda found: values[found.group(1)], template)


class TestHookRepositoryManager:
    def test_it_tracks_the_tags_of_the_hook_repository(self, manager):
        assert manager["datasourceTemplate"] == "github-tags"

    def test_it_reads_each_repository_with_its_tag_and_commit(self, manager):
        found = [m.groupdict() for m in matches(manager, PINNED)]
        assert [(f["depName"], f["currentValue"], f["currentDigest"][:7]) for f in found] == [
            ("pre-commit/pre-commit-hooks", "v6.0.0", "3e8a870"),
            ("docker-compose-linter/pre-commit-dclint", "v3.1.0", "660c1bc"),
            ("shellcheck-py/shellcheck-py", "v0.11.0.1-1", "a6564f5"),
        ]

    def test_a_pin_by_tag_alone_is_not_read(self, manager):
        assert matches(manager, TAGGED) == []

    def test_a_bump_writes_back_the_text_it_read(self, manager):
        for found in matches(manager, PINNED):
            values = {**found.groupdict(), "newValue": found["currentValue"], "newDigest": found["currentDigest"]}
            assert render(manager["autoReplaceStringTemplate"], values) == found.group(0)

    def test_a_bump_writes_the_new_tag_and_its_commit_together(self, manager):
        found = matches(manager, PINNED)[0]
        values = {**found.groupdict(), "newValue": "v6.1.0", "newDigest": "f" * 40}
        assert render(manager["autoReplaceStringTemplate"], values).splitlines() == [
            "repo: https://github.com/pre-commit/pre-commit-hooks",
            f"    rev: {'f' * 40} # v6.1.0",
        ]

    def test_a_repository_outside_github_is_not_read(self, manager):
        text = "  - repo: https://gitlab.com/example/hook\n    rev: " + "a" * 40 + " # v1.0.0\n"
        assert matches(manager, text) == []


class TestTheFileRead:
    def test_the_custom_manager_reads_the_real_file_and_not_the_symlink(self, manager):
        patterns = manager["managerFilePatterns"]
        assert reads_file(patterns, CONFIG_FILE)
        assert not reads_file(patterns, SYMLINK)

    def test_the_symlinks_dependencies_are_disabled_and_the_real_files_are_not(self, config):
        disabled = [r for r in config["packageRules"] if r.get("enabled") is False and "matchFileNames" in r]
        assert [r["matchFileNames"] for r in disabled] == [[SYMLINK]]
        assert CONFIG_FILE not in disabled[0]["matchFileNames"]

    def test_the_root_config_is_still_a_symlink_to_the_real_file(self):
        assert (REPO_ROOT / SYMLINK).readlink() == Path(CONFIG_FILE)


class TestPackageRules:
    def rule(self, config: dict, **match) -> dict:
        (found,) = [r for r in config["packageRules"] if all(r.get(k) == v for k, v in match.items())]
        return found

    def test_the_built_in_manager_is_off_for_hook_repositories_only(self, config):
        rule = self.rule(config, matchManagers=["pre-commit"], matchDatasources=["github-tags"])
        assert rule["enabled"] is False

    def test_the_built_in_manager_keeps_the_python_dependencies_of_a_hook(self, config):
        disabling = [r for r in config["packageRules"] if r.get("enabled") is False and r.get("matchManagers") == ["pre-commit"]]
        assert [r["matchDatasources"] for r in disabling] == [["github-tags"]]

    def test_shellcheck_py_is_ordered_by_pep440(self, config):
        assert self.rule(config, matchPackageNames=["shellcheck-py/shellcheck-py"])["versioning"] == "pep440"

    def test_both_managers_move_in_the_one_pre_commit_hooks_group(self, config):
        grouped = [r for r in config["packageRules"] if r.get("groupName") == "pre-commit hooks"]
        assert sorted(m for r in grouped for m in r["matchManagers"]) == ["custom.regex", "pre-commit"]
        assert all(r["automerge"] is False for r in grouped)


class TestTheConfigAsPinned:
    def test_every_hook_repository_is_read_with_a_tag_and_a_commit(self, manager, config_text):
        repos = re.findall(r"- repo: (https://github\.com/\S+)", config_text)
        found = [m["depName"] for m in matches(manager, config_text)]
        assert found == [re.sub(r"https://github\.com/", "", repo) for repo in repos]
        assert len(found) == 11

    def test_a_bump_of_the_config_writes_back_every_line_it_read(self, manager, config_text):
        for found in matches(manager, config_text):
            values = {**found.groupdict(), "newValue": found["currentValue"], "newDigest": found["currentDigest"]}
            assert render(manager["autoReplaceStringTemplate"], values) == found.group(0)

    @pytest.mark.parametrize(
        ("hook", "image"),
        [
            ("dclint-docker", "zavoloklom/dclint"),
            ("hadolint-docker", "ghcr.io/hadolint/hadolint"),
            ("actionlint-docker", "rhysd/actionlint"),
        ],
    )
    def test_each_docker_hook_image_is_read_once_with_its_digest(self, config, config_text, hook, image):
        (found,) = [m for m in image_managers(config) if f"- id: {hook}" in m["matchStrings"][0]]
        (match,) = matches(found, config_text)
        assert match["depName"] == image
        assert re.fullmatch(r"sha256:[0-9a-f]{64}", match["currentDigest"])

    def test_a_docker_image_bump_keeps_the_command_after_the_entry(self, config, config_text):
        (found,) = [m for m in image_managers(config) if "- id: hadolint-docker" in m["matchStrings"][0]]
        (match,) = matches(found, config_text)
        values = {**match.groupdict(), "newValue": "v9.9.9", "newDigest": "sha256:" + "f" * 64}
        written = render(found["autoReplaceStringTemplate"].replace("{{#if newDigest}}", "").replace("{{/if}}", ""), values)
        assert written.endswith(f"entry: ghcr.io/hadolint/hadolint:v9.9.9@sha256:{'f' * 64}")
        assert config_text.split(match.group(0))[1].startswith(" hadolint\n")


SHA = "3e8a8703264a2f4a69428a0aa4dcb512790b2c8c"
DIGEST = "sha256:" + "a" * 64


def pre_commit_config(rev: str = f"{SHA} # v6.0.0", docker: str = f"zavoloklom/dclint:3.1.0@{DIGEST}", dependency: str = "pyyaml==6.0.4") -> str:
    entry = f"        entry: {docker}\n" if docker else ""
    return f"""\
repos:
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: {rev}
    hooks:
      - id: check-yaml
  - repo: https://github.com/docker-compose-linter/pre-commit-dclint
    rev: {SHA} # v3.1.0
    hooks:
      - id: dclint-docker
{entry}        args: [--fix]
  - repo: local
    hooks:
      - id: check-thing
        language: python
        additional_dependencies: [{dependency}]
      - id: check-other
        language: python
        additional_dependencies:
          - {dependency}
"""


class TestTheCheck:
    def test_a_pinned_config_passes(self):
        assert hook_pins.check(pre_commit_config()) == []

    @pytest.mark.parametrize("rev", ["v6.0.0", "main", SHA, f"{SHA[:12]} # v6.0.0", f"{SHA}# v6.0.0", f"{SHA} #"])
    def test_a_hook_repository_not_pinned_by_commit_and_tag_fails(self, rev):
        (error,) = hook_pins.check(pre_commit_config(rev=rev))
        assert "pre-commit-hooks" in error
        assert ":3:" in error

    @pytest.mark.parametrize("docker", ["", "zavoloklom/dclint:3.1.0", "zavoloklom/dclint@" + DIGEST, "zavoloklom/dclint:3.1.0@sha256:abc"])
    def test_a_docker_hook_without_a_digest_pinned_image_fails(self, docker):
        (error,) = hook_pins.check(pre_commit_config(docker=docker))
        assert "dclint-docker" in error

    def test_the_command_after_the_image_does_not_hide_a_missing_digest(self):
        assert hook_pins.check(pre_commit_config(docker=f"ghcr.io/hadolint/hadolint:v2.15.1@{DIGEST} hadolint")) == []
        assert len(hook_pins.check(pre_commit_config(docker="ghcr.io/hadolint/hadolint hadolint"))) == 1

    def test_a_docker_image_hook_is_judged_by_its_language_whatever_its_id(self):
        config_text = pre_commit_config().replace("      - id: check-yaml\n", "      - id: check-yaml\n        language: docker_image\n")
        (error,) = hook_pins.check(config_text)
        assert "check-yaml" in error

    @pytest.mark.parametrize("dependency", ["pyyaml", "pyyaml>=6", "pyyaml~=6.0", "pyyaml==6.*", "pyyaml<7"])
    def test_a_dependency_without_an_exact_version_fails_in_either_list_form(self, dependency):
        errors = hook_pins.check(pre_commit_config(dependency=dependency))
        assert len(errors) == 2
        assert all(dependency in e for e in errors)

    @pytest.mark.parametrize("dependency", ["pyyaml==6.0.4", "ansible-lint[core]==1.0.0", "markdown-it-py==4.3.0", "@scope/pkg@1.2.3", "prettier@3.0.0"])
    def test_an_exact_version_passes(self, dependency):
        assert hook_pins.check(pre_commit_config(dependency=dependency)) == []

    def test_a_local_repository_has_no_rev_to_pin(self):
        assert hook_pins.check(pre_commit_config()) == []
        assert "rev" not in "".join(hook_pins.check(pre_commit_config(dependency="pyyaml")))

    def test_a_config_with_no_hook_repository_fails_and_is_not_clean(self):
        assert len(hook_pins.check("default_stages: [pre-commit]\n")) == 1

    def test_a_commented_out_pin_is_not_read(self):
        config_text = pre_commit_config().replace("    hooks:\n      - id: check-yaml", "    # rev: v1\n    hooks:\n      - id: check-yaml", 1)
        assert hook_pins.check(config_text) == []


class TestTheRealConfig:
    def test_it_passes(self, config_text):
        assert hook_pins.check(config_text) == []

    def test_the_hook_is_read_the_way_the_file_is_laid_out(self, config_text):
        repos = hook_pins.parse(config_text)
        assert len([r for r in repos if r.url.startswith("https://")]) == 11
        assert {h.id for r in repos for h in r.hooks if hook_pins._is_docker_hook(h)} == {"dclint-docker", "hadolint-docker", "actionlint-docker"}
        assert sum(len(h.dependencies) for r in repos for h in r.hooks) >= 10

    def test_a_tag_in_place_of_a_commit_fails(self, config_text):
        assert len(hook_pins.check(re.sub(r"rev: [0-9a-f]{40} # (v8\.30\.1)", r"rev: \1", config_text, count=1))) == 1

    def test_an_image_without_its_digest_fails(self, config_text):
        assert len(hook_pins.check(re.sub(r"(entry: ghcr\.io/hadolint/hadolint:v[0-9.]+)@sha256:[0-9a-f]{64}", r"\1", config_text, count=1))) == 1

    def test_an_unpinned_dependency_fails(self, config_text):
        assert len(hook_pins.check(re.sub(r"ansible==[0-9.]+", "ansible", config_text, count=1))) == 1

    def test_main_exits_one_on_a_failure_and_zero_on_a_pass(self, tmp_path, capsys):
        bad = tmp_path / "bad.yaml"
        bad.write_text(pre_commit_config(rev="v6.0.0"))
        good = tmp_path / "good.yaml"
        good.write_text(pre_commit_config())
        assert hook_pins.main([str(bad)]) == 1
        assert "::error::" in capsys.readouterr().out
        assert hook_pins.main([str(good)]) == 0
