"""The workflows that run on their own job token alone are handed no repository secret.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[3] / ".github/workflows"
SECRET_READ = re.compile(r"\bsecrets\s*[.\[]")


def secret_uses(node: object) -> Iterator[str]:
    """Every `secrets:` key and every expression reading the secrets context in parsed YAML; comments are not in it."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "secrets":
                yield "secrets:"
            yield from secret_uses(value)
    elif isinstance(node, list):
        for item in node:
            yield from secret_uses(item)
    elif isinstance(node, str) and SECRET_READ.search(node):
        yield node


@pytest.mark.parametrize(
    ("text", "found"),
    [
        pytest.param("env:\n  T: ${{ secrets.T }}\n", ["${{ secrets.T }}"], id="dotted"),
        pytest.param("steps:\n  - run: echo ${{ secrets['T'] }}\n", ["echo ${{ secrets['T'] }}"], id="indexed"),
        pytest.param("uses: ./w.yml\nsecrets: inherit\n", ["secrets:"], id="passed-on"),
        pytest.param("# secrets.T is not used\nenv:\n  T: ${{ github.token }}\n", [], id="comment-and-job-token"),
    ],
)
def test_what_counts_as_using_a_secret(text, found):
    assert list(secret_uses(yaml.safe_load(text))) == found


@pytest.mark.parametrize(
    ("workflow", "job"),
    [
        pytest.param("check-image-provenance.yml", None, id="provenance"),
        pytest.param("check-image-tags.yml", None, id="image-tags"),
        pytest.param("check-licenses.yml", None, id="licences"),
        pytest.param("pr-checks.yml", "licences", id="licences-job"),
        pytest.param("check-release-checksums.yml", None, id="checksums"),
        pytest.param("check-shell-test-pins.yml", None, id="shell-test-pins"),
        pytest.param("pr-checks.yml", "shell-tests", id="shell-tests-job"),
        pytest.param("progress-log.yml", None, id="progress-log"),
        pytest.param("renovate-automerge.yml", None, id="renovate-automerge"),
        pytest.param("renovate-after-promotion.yml", None, id="renovate-after-promotion"),
    ],
)
def test_it_is_handed_no_repository_secret(workflow, job):
    parsed = yaml.safe_load((WORKFLOWS / workflow).read_text())

    assert list(secret_uses(parsed["jobs"][job] if job else parsed)) == []
