"""Tests for filter_plugins/backup_plan.py.

The unit tests import the filters directly. The last three run against the
repo's real inventory: the first checks `backup_defaults` names every setting,
and the two after it run a real controller-only play and compare each managed
host's `backup_plan`, and the derived `backup_hosts`, with the catalog laid over
`backup_defaults`, and with the same facts restated for the catalog validator, which
runs in a pre-commit hook and so can't import this plugin or ask Ansible.

Run via `uv run pytest ansible/tests/ -v`.
"""

from __future__ import annotations

import base64
import copy
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import backup_plan as filter_mod
import pytest
import resolve_apps as resolver_mod
import yaml
from ansible.errors import AnsibleFilterError
from ci.gates import app_catalog_rules as validator
from utils.app_catalog import load_backup_inventory, load_catalog

ANSIBLE_DIR = Path(__file__).resolve().parent.parent
INVENTORY_DIR = ANSIBLE_DIR / "inventory"

backup_plan = filter_mod.backup_plan
backup_hosts = filter_mod.backup_hosts

DEFAULTS = {
    "cron": "30 4 * * *",
    "retention_days": 7,
    "compression": "gz",
    "stop_during_backup": False,
    "cloud_targets": ["r2", "b2"],
}


def _app(name="web", **backup):
    return {"name": name, "backup": {"volumes": ["data"], **backup}}


def test_defaults_fill_every_setting_the_app_leaves_out():
    (entry,) = backup_plan([_app()], DEFAULTS)
    assert entry == {"name": "web", "volumes": ["data"], **DEFAULTS}


def test_app_settings_win_over_defaults():
    block = {"cron": "0 2 * * *", "retention_days": 30, "compression": "zst", "stop_during_backup": True, "cloud_targets": ["oci"]}
    (entry,) = backup_plan([_app(**block)], DEFAULTS)
    assert {key: entry[key] for key in block} == block


def test_a_falsy_app_value_still_wins():
    defaults = {**DEFAULTS, "stop_during_backup": True}
    (entry,) = backup_plan([_app(stop_during_backup=False, cloud_targets=[])], defaults)
    assert entry["stop_during_backup"] is False
    assert entry["cloud_targets"] == []


def test_an_app_list_replaces_the_default_list():
    (entry,) = backup_plan([_app(cloud_targets=["oci"])], DEFAULTS)
    assert entry["cloud_targets"] == ["oci"]


@pytest.mark.parametrize(
    "app",
    [
        {"name": "no-block"},
        {"name": "null-block", "backup": None},
        {"name": "no-volumes", "backup": {"stop_during_backup": True}},
        {"name": "null-volumes", "backup": {"volumes": None}},
        {"name": "empty-volumes", "backup": {"volumes": []}},
    ],
)
def test_an_app_without_backup_volumes_is_not_backed_up(app):
    assert backup_plan([app], DEFAULTS) == []


def test_order_follows_resolved_apps_and_unbacked_apps_are_skipped():
    apps = [_app("b"), {"name": "skipped"}, _app("a")]
    assert [entry["name"] for entry in backup_plan(apps, DEFAULTS)] == ["b", "a"]


def test_empty_resolved_apps_gives_an_empty_plan():
    assert backup_plan([], DEFAULTS) == []


def test_inputs_are_not_modified_and_results_share_no_list_with_them():
    apps = [_app(cloud_targets=["oci"]), _app("other")]
    apps_before, defaults_before = copy.deepcopy(apps), copy.deepcopy(DEFAULTS)
    plan = backup_plan(apps, DEFAULTS)
    assert apps == apps_before
    assert defaults_before == DEFAULTS
    plan[0]["volumes"].append("x")
    plan[0]["cloud_targets"].append("x")
    plan[1]["cloud_targets"].append("x")
    assert apps == apps_before
    assert defaults_before == DEFAULTS


# `resolved_apps` and `backup_defaults` reach the filter from host_vars and group_vars YAML through Jinja, so a typo there arrives as the wrong type.
@pytest.mark.parametrize(
    ("resolved_apps", "defaults", "message"),
    [
        ("web", DEFAULTS, "resolved_apps must be a list"),
        ({"name": "web"}, DEFAULTS, "resolved_apps must be a list"),
        ([], ["cron"], "backup_defaults must be a mapping"),
        ([], {k: v for k, v in DEFAULTS.items() if k not in ("cron", "compression")}, "no cron, compression"),
        ([{"backup": {"volumes": ["data"]}}], DEFAULTS, "needs a 'name'"),
        (["web"], DEFAULTS, "needs a 'name'"),
        ([{"name": "web", "backup": ["data"]}], DEFAULTS, "'web' has a backup block that is not a mapping"),
        ([{"name": "web", "backup": {"volumes": "data"}}], DEFAULTS, "'web' backup.volumes must be a list"),
        ([_app(cloud_targets="r2")], DEFAULTS, "'web' cloud_targets must be a list"),
        ([_app()], {**DEFAULTS, "cloud_targets": "r2"}, "'web' cloud_targets must be a list"),
    ],
)
def test_malformed_input_names_what_is_wrong(resolved_apps, defaults, message):
    with pytest.raises(AnsibleFilterError, match=message):
        backup_plan(resolved_apps, defaults)


def test_missing_defaults_are_reported_even_with_no_apps():
    with pytest.raises(AnsibleFilterError, match="no cloud_targets"):
        backup_plan([], {k: v for k, v in DEFAULTS.items() if k != "cloud_targets"})


HOSTVARS = {
    "alpha": {"backup_plan": [{"name": "web"}]},
    "beta": {"backup_plan": []},
    "gamma": {"backup_plan": [{"name": "db"}]},
}


def test_backup_hosts_keeps_the_order_given_and_drops_empty_plans():
    assert backup_hosts(["gamma", "beta", "alpha"], HOSTVARS) == ["gamma", "alpha"]


def test_backup_hosts_of_no_hosts_is_empty():
    assert backup_hosts([], HOSTVARS) == []


@pytest.mark.parametrize(
    ("hosts", "hostvars", "message"),
    [
        ("alpha", HOSTVARS, "hosts must be a list"),
        (["alpha"], ["alpha"], "hostvars must be a mapping"),
        (["missing"], HOSTVARS, "'missing' is not in hostvars"),
        (["alpha"], {"alpha": {}}, "'alpha' has no backup_plan"),
    ],
)
def test_backup_hosts_names_what_is_wrong(hosts, hostvars, message):
    with pytest.raises(AnsibleFilterError, match=message):
        backup_hosts(hosts, hostvars)


def test_the_plugin_exposes_exactly_its_two_filters():
    assert set(filter_mod.FilterModule().filters()) == {"backup_plan", "backup_hosts"}


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


def test_backup_defaults_define_every_setting():
    defaults = _load(INVENTORY_DIR / "group_vars" / "all" / "main.yaml")["backup_defaults"]
    assert set(defaults) == set(filter_mod.BACKUP_SETTINGS)


PLAN_PLAY = """
- hosts: localhost
  gather_facts: false
  tasks:
    - name: Write each managed host's backup_plan
      ansible.builtin.copy:
        content: "{{ hostvars[item].backup_plan | to_json }}"
        dest: "{{ out_dir }}/plan-{{ item }}.json"
        mode: "0644"
      loop: "{{ groups['managed_hosts'] }}"
    - name: Write the managed hosts and the derived backup hosts
      ansible.builtin.copy:
        content: "{{ {'managed_hosts': groups['managed_hosts'], 'backup_hosts': backup_hosts} | to_json }}"
        dest: "{{ out_dir }}/hosts.json"
        mode: "0644"
"""


def _ansible_playbook() -> str:
    found = shutil.which("ansible-playbook") or str(Path(sys.executable).parent / "ansible-playbook")
    if not Path(found).exists():
        pytest.skip("ansible-playbook is not installed")
    return found


@pytest.fixture(scope="module")
def real_inventory_output(tmp_path_factory):
    """The plans and host lists the real inventory evaluates to in a controller-only play."""
    work = tmp_path_factory.mktemp("backup_plan")
    out = work / "out"
    out.mkdir()
    playbook = work / "plan.yaml"
    playbook.write_text(PLAN_PLAY)
    env = {**os.environ, "ANSIBLE_HOME": str(work / "home"), "LC_ALL": "C.UTF-8", "LANG": "C.UTF-8"}
    result = subprocess.run(
        [_ansible_playbook(), str(playbook), "-e", f"out_dir={out}"],
        cwd=ANSIBLE_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    hosts = json.loads((out / "hosts.json").read_text())
    plans = {host: json.loads((out / f"plan-{host}.json").read_text()) for host in hosts["managed_hosts"]}
    return hosts, plans


def _expected_plan(resolved_apps: list[dict], defaults: dict) -> list[dict]:
    """One host's plan: each app's own backup block over the defaults, for the apps that have volumes."""
    out = []
    for app in resolved_apps:
        block = app.get("backup") or {}
        if not (block.get("volumes") or []):
            continue
        out.append(
            {
                "name": app["name"],
                "volumes": block["volumes"],
                **{key: block.get(key, defaults[key]) for key in filter_mod.BACKUP_SETTINGS},
            }
        )
    return out


def test_plan_is_the_catalog_over_the_defaults_for_every_host(real_inventory_output):
    _, plans = real_inventory_output
    defaults = _load(INVENTORY_DIR / "group_vars" / "all" / "main.yaml")["backup_defaults"]
    catalog = _load(INVENTORY_DIR / "group_vars" / "all" / "app_catalog.yaml")["app_catalog"]
    assert plans, "no managed hosts"

    for host, plan in plans.items():
        compose_apps = _load(INVENTORY_DIR / "host_vars" / f"{host}.yaml")["compose_apps"]
        assert plan == _expected_plan(resolver_mod.resolve_apps(compose_apps, catalog), defaults), host


def test_backup_hosts_are_the_hosts_with_a_plan_in_inventory_order(real_inventory_output):
    hosts, plans = real_inventory_output
    assert hosts["backup_hosts"] == [host for host in hosts["managed_hosts"] if plans[host]]
    assert hosts["backup_hosts"], "no host backs up"


def test_the_validator_derives_the_backup_hosts_ansible_does(real_inventory_output):
    hosts, _ = real_inventory_output
    assert validator.backup_hosts(load_catalog(), load_backup_inventory()) == hosts["backup_hosts"]


def test_the_validator_and_the_filter_agree_on_the_backup_settings():
    assert set(validator.BACKUP_SETTINGS) == set(filter_mod.BACKUP_SETTINGS)


def _below_the_lock_window(plan: list[dict], window: int) -> list[str]:
    """The apps in one host's plan whose retention is shorter than the bucket's lock window."""
    return [entry["name"] for entry in plan if entry["retention_days"] < window]


def test_an_app_with_a_retention_below_the_lock_window_is_found():
    plan = backup_plan([_app("short", retention_days=2), _app("exact", retention_days=7), _app("long", retention_days=30), _app("default")], DEFAULTS)
    assert _below_the_lock_window(plan, DEFAULTS["retention_days"]) == ["short"]


def test_no_app_keeps_archives_for_less_than_the_lock_window(real_inventory_output):
    """The bucket's lock window is `backup_defaults.retention_days`, so a shorter app retention would prune an archive that stays stored."""
    _, plans = real_inventory_output
    window = _load(INVENTORY_DIR / "group_vars" / "all" / "main.yaml")["backup_defaults"]["retention_days"]
    assert {host: _below_the_lock_window(plan, window) for host, plan in plans.items()} == {host: [] for host in plans}


# --- Every backup host has a pinned signing key ------------------------------------------------
# A restore refuses an archive whose host has no line in allowed_signers
# (docs/topics/disaster-recovery/restore.md, "Signature check"), so a host that backs up and
# has no line could never be restored. ADR 0079 asks that to fail here rather than at a restore.

ALLOWED_SIGNERS = ANSIBLE_DIR / "roles" / "restore_discovery" / "files" / "allowed_signers"
SIGNATURE_NAMESPACE = "homelab-backup"


def _signer_lines(text: str) -> list[tuple[str, dict[str, str], str, str]]:
    """The (principal, options, key type, key) of each line, leaving out blank lines and comments."""
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        principal, rest = line.split(None, 1)
        options: dict[str, str] = {}
        if not rest.startswith("ssh-"):
            option_field, rest = rest.split(None, 1)
            for option in option_field.split(","):
                name, _, value = option.partition("=")
                options[name] = value.strip('"')
        key_type, key = rest.split()[:2]
        out.append((principal, options, key_type, key))
    return out


def _hosts_with_a_current_key(text: str) -> set[str]:
    """Hosts that have a line a restore can verify a new archive against: for the backup namespace and not retired."""
    return {
        principal
        for principal, options, _, _ in _signer_lines(text)
        if "valid-before" not in options and SIGNATURE_NAMESPACE in options.get("namespaces", "").split(",")
    }


def _unpinned(hosts: list[str], text: str) -> list[str]:
    return [host for host in hosts if host not in _hosts_with_a_current_key(text)]


# An all-zero key: parses as an ed25519 key and is no host's.
_KEY = "AAAAC3NzaC1lZDI1NTE5AAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"


def test_a_backup_host_with_no_line_is_found():
    text = f'services namespaces="homelab-backup" ssh-ed25519 {_KEY}\n'
    assert _unpinned(["services", "security", "play"], text) == ["security", "play"]


def test_a_host_with_a_line_for_the_backup_namespace_is_not_reported():
    text = f'# a comment\n\nservices namespaces="homelab-backup" ssh-ed25519 {_KEY}\n'
    assert _unpinned(["services"], text) == []


@pytest.mark.parametrize(
    "line",
    [
        f'services namespaces="another-namespace" ssh-ed25519 {_KEY}',
        f'services namespaces="homelab-backup",valid-before="20260901180000Z" ssh-ed25519 {_KEY}',
        f'# services namespaces="homelab-backup" ssh-ed25519 {_KEY}',
        f'other namespaces="homelab-backup" ssh-ed25519 {_KEY}',
    ],
    ids=["another-namespace", "only-a-retired-key", "commented-out", "another-host"],
)
def test_a_line_a_restore_could_not_use_does_not_pin_the_host(line):
    assert _unpinned(["services"], line + "\n") == ["services"]


def test_a_host_whose_old_key_was_retired_is_pinned_by_its_new_line():
    text = f'services namespaces="homelab-backup",valid-before="20260901180000Z" ssh-ed25519 {_KEY}\nservices namespaces="homelab-backup" ssh-ed25519 {_KEY}\n'
    assert _unpinned(["services"], text) == []


def test_every_backup_host_has_a_pinned_signing_key(real_inventory_output):
    hosts, _ = real_inventory_output
    assert _unpinned(hosts["backup_hosts"], ALLOWED_SIGNERS.read_text()) == [], (
        "a host with a backup schedule has no line in allowed_signers; pin the line its backup_agent run prints "
        "(docs/topics/disaster-recovery/backup.md, 'Pinning a host's key')"
    )


def test_every_pinned_line_is_an_ed25519_key_for_the_backup_namespace():
    lines = _signer_lines(ALLOWED_SIGNERS.read_text())
    assert lines, "allowed_signers pins no host"
    for principal, options, key_type, key in lines:
        blob = base64.b64decode(key, validate=True)
        header_length = int.from_bytes(blob[:4], "big")
        assert (key_type, blob[4 : 4 + header_length].decode()) == ("ssh-ed25519", "ssh-ed25519"), principal
        assert SIGNATURE_NAMESPACE in options.get("namespaces", "").split(","), principal
