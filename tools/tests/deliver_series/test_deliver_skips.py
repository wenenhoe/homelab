"""What the handover says about the hooks a machine skipped."""

from __future__ import annotations

from pathlib import Path

from deliver_series import handover
from deliver_series.build import Layer
from deliver_series.form import Commit
from deliver_series.plan import PlannedLayer
from deliver_series.repository import Identity

WHO = Identity("Maint Ainer", "maint@example.invalid")


def test_hooks_that_share_a_reason_are_named_together_and_the_reason_said_once() -> None:
    skips = {"dclint-docker": "a Docker daemon: none", "hadolint-docker": "a Docker daemon: none", "zizmor": "the GitHub API: 403"}

    assert handover.skipped_by_reason(skips) == {"a Docker daemon: none": ["dclint-docker", "hadolint-docker"], "the GitHub API: 403": ["zizmor"]}
    text = handover.render(
        Path("/out/0001-x.series"),
        [Layer(1, PlannedLayer("docs-only", 1, None), (Commit("d" * 40, WHO, WHO, "2026-11-28 10:00:00 +0800", "2026-11-28 10:00:00 +0800", "docs(x): y"),))],
        {"d" * 40: ["docs/x.md"]},
        skips,
    )
    assert "- hooks `dclint-docker`, `hadolint-docker` skipped: a Docker daemon: none" in text
    assert "- hook `zizmor` skipped: the GitHub API: 403" in text
