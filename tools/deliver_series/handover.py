"""What the session says to the maintainer when a series has passed: the layers, what to read, what was not checked, and the commands."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from pathlib import Path

from land_series.replay import stopped_by

from deliver_series.build import Layer
from deliver_series.repository import HOMELAB

ROLE = re.compile(r"ansible/roles/([^/]+)/")


def _layer_files(layer: Layer, paths: Mapping[str, list[str]]) -> list[str]:
    return [path for commit in layer.commits for path in paths[commit.sha]]


def stop_list(layers: Sequence[Layer], paths: Mapping[str, list[str]]) -> list[tuple[str, str, list[str]]]:
    """The commits on the stop list, as (layer id, slug, files) in landing order."""
    found = []
    for layer in layers:
        for layer_id, commit in zip(layer.ids(), layer.commits, strict=True):
            if files := stopped_by(paths[commit.sha]):
                found.append((layer_id, layer.plan.slug, files))
    return found


def tooling_layers(layers: Sequence[Layer], paths: Mapping[str, list[str]]) -> dict[str, list[str]]:
    """The layers that touch a hook, CI or tooling path, with those files."""
    return {
        f"{layer.number:04d} {layer.plan.slug}": sorted({path for path in _layer_files(layer, paths) if path.startswith(HOMELAB.tooling_prefixes)})
        for layer in layers
        if any(path.startswith(HOMELAB.tooling_prefixes) for path in _layer_files(layer, paths))
    }


def unverified_roles(layers: Sequence[Layer], paths: Mapping[str, list[str]]) -> list[str]:
    """The Ansible roles the series changes, whose Molecule scenarios no delivery runs."""
    return sorted({found.group(1) for layer in layers for path in _layer_files(layer, paths) if (found := ROLE.match(path))})


def skipped_by_reason(skips: Mapping[str, str]) -> dict[str, list[str]]:
    """The skipped hooks grouped under their reason, so a need that several hooks share is said once."""
    grouped: dict[str, list[str]] = {}
    for hook, reason in skips.items():
        grouped.setdefault(reason, []).append(hook)
    return grouped


def _hooks(names: Sequence[str]) -> str:
    return ("hooks " if len(names) > 1 else "hook ") + ", ".join(f"`{name}`" for name in names)


def render(series: Path, layers: Sequence[Layer], paths: Mapping[str, list[str]], skips: Mapping[str, str], not_run: Sequence[tuple[str, str]] = ()) -> str:
    lines = [f"Series file: {series}", "", "Layers:"]
    for layer in layers:
        title = layer.plan.title or layer.commits[0].subject
        lines.append(f"- {layer.number:04d} {layer.plan.slug}: {title} ({len(layer.commits)} commit{'s' * (len(layer.commits) != 1)})")
    if stops := stop_list(layers, paths):
        lines += ["", "On the stop list (read each patch before accepting it):"]
        lines += [f"- {layer_id} {slug}: {', '.join(files)}" for layer_id, slug, files in stops]
    if touching := tooling_layers(layers, paths):
        lines += ["", "Touching a hook, CI or tooling path:"]
        lines += [f"- {name}: {', '.join(files)}" for name, files in touching.items()]
    lines += ["", "Not checked:"]
    lines += [f"- {_hooks(names)} skipped: {reason}" for reason, names in skipped_by_reason(skips).items()]
    lines += [f"- the CI job `{name}` was not run: {reason}" for name, reason in not_run]
    lines += [f"- Molecule for the role `{role}` was not run" for role in unverified_roles(layers, paths)]
    if not skips and not not_run and not unverified_roles(layers, paths):
        lines.append("- nothing skipped; no Molecule scenario is run by a delivery")
    return "\n".join(lines)


def commands() -> str:
    """The maintainer's replay and `--land` commands, each in a block of its own."""
    blocks = [
        ["cd tools", HOMELAB.replay_command],
        [HOMELAB.land_command],
    ]
    return "\n\n".join("```bash\n" + "\n".join(block) + "\n```" for block in blocks)
