"""Tests for ci.gates.app_catalog_rules: one case per rule, then what is true of the real catalog beyond them.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import io
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import create_autospec

import pytest
from ci.gates import app_catalog_rules as rules
from utils.app_catalog import CATALOG_KEY, BackupInventory, CatalogError, load_backup_inventory, load_catalog

GOOD = {
    "web": {
        "volumes": [{"name": "data"}, {"name": "config"}],
        "configs": [{"src": "env.j2", "dest": ".env"}],
        "backup": {"volumes": ["data"], "stop_during_backup": True},
        "routes": {"default": {"upstream": "web:8080"}, "admin": {"upstream": "web:9000", "auth": False}},
    },
    "agent": {"volumes": [{"name": "data"}]},
    "backup-agent": {},
    "bare": {},
}


DEFAULTS = {"cron": "30 4 * * *", "retention_days": 7, "compression": "gz", "stop_during_backup": False, "cloud_targets": ["r2", "b2"]}


def inventory(**changes: object) -> BackupInventory:
    """An inventory GOOD passes against: alpha runs `web` (backed up) and so has its credentials and the backup agent, beta runs `agent` (not)."""
    facts = {
        "defaults": dict(DEFAULTS),
        "cloud_targets": frozenset({"r2", "b2", "oci"}),
        "managed_hosts": ("alpha", "beta"),
        "compose_apps": {"alpha": [{"name": "web"}, {"name": "backup-agent"}], "beta": [{"name": "agent"}]},
        "host_vars": {
            "alpha": {
                "seaweedfs_s3_access_key": "{{ secrets_generated['seaweedfs-s3-access-key-alpha'] }}",
                "seaweedfs_s3_secret_key": "{{ secrets_generated['seaweedfs-s3-secret-key-alpha'] }}",
            },
            "beta": {},
        },
        "secrets": {"seaweedfs-s3-access-key-alpha": {"scope": "hosts/alpha"}, "seaweedfs-s3-secret-key-alpha": {"scope": "hosts/alpha"}},
    }
    facts.update(changes)
    return BackupInventory(**facts)


def broken_against(inv: BackupInventory, catalog: dict[str, dict[str, object]] | None = None) -> list[tuple[str, str]]:
    """(name, rule) of every violation of `catalog` (GOOD by default) against `inv`."""
    return [(v.name, v.rule) for v in rules.validate(GOOD if catalog is None else catalog, inv)]


def broken(app: dict[str, object]) -> list[str]:
    """The rule ids `app` breaks when it is the only entry."""
    return [violation.rule for violation in rules.validate({"a": app})]


def flat(table: dict[str, list[object]]) -> list[object]:
    """One case per (key, value) of a table of values to try, with the pair as its id."""
    return [pytest.param(key, value, id=f"{key}={value!r}") for key, values in table.items() for value in values]


class TestEachRule:
    def test_a_catalog_that_follows_every_rule_has_no_violations(self):
        assert rules.validate(GOOD) == []
        assert rules.validate({}) == []

    def test_backup_volumes_must_be_declared_volumes(self):
        assert broken({"volumes": [{"name": "data"}], "backup": {"volumes": ["data", "cache"]}}) == ["backup-volume"]

    def test_backup_volumes_with_no_volumes_at_all_are_undeclared(self):
        assert broken({"backup": {"volumes": ["data"]}}) == ["backup-volume"]
        assert broken({"volumes": [], "backup": {"volumes": ["data"]}}) == ["backup-volume"]

    def test_every_undeclared_backup_volume_is_reported(self):
        found = rules.validate({"a": {"volumes": [{"name": "x"}], "backup": {"volumes": ["p", "x", "q"]}}})
        assert [(v.rule, "`p`" in v.message, "`q`" in v.message) for v in found] == [("backup-volume", True, False), ("backup-volume", False, True)]

    @pytest.mark.parametrize(
        "backup",
        [
            pytest.param({}, id="empty-block"),
            pytest.param({"stop_during_backup": True}, id="no-volumes-key"),
            pytest.param({"volumes": None}, id="volumes-null"),
            pytest.param({"volumes": []}, id="volumes-empty"),
        ],
    )
    def test_a_backup_block_must_name_a_volume(self, backup):
        assert broken({"volumes": [{"name": "data"}], "backup": backup}) == ["backup-volumes"]

    def test_an_app_with_no_backup_block_is_not_asked_for_volumes(self):
        assert broken({"volumes": [{"name": "data"}]}) == []
        assert broken({"volumes": [{"name": "data"}], "backup": None}) == []

    @pytest.mark.parametrize(
        ("key", "value"),
        flat(
            {
                "cloud_targets": ["r2", [["r2"]], [""], [1], {"r2": 1}, None],
                "retention_days": [0, -1, "7", True, 1.5, None, [7]],
                "compression": ["bz2", "", "GZ", None, ["gz"]],
                "stop_during_backup": ["yes", 1, 0, "true", None],
                "cron": ["", "  ", 5, None, ["* * * * *"]],
            }
        ),
    )
    def test_each_backup_setting_must_keep_its_shape(self, key, value):
        found = rules.validate({"a": {"volumes": [{"name": "data"}], "backup": {"volumes": ["data"], key: value}}})
        assert [(v.rule, key in v.message) for v in found] == [("backup-shape", True)]

    def test_an_unknown_backup_key_is_refused_with_the_nearest_valid_one(self):
        found = rules.validate({"a": {"volumes": [{"name": "d"}], "backup": {"volumes": ["d"], "retention_day": 3}}})
        assert [(v.rule, "`backup.retention_day`" in v.message, "did you mean `retention_days`" in v.message) for v in found] == [
            ("backup-unknown-key", True, True)
        ]

    def test_an_unknown_key_with_nothing_close_gets_no_suggestion(self):
        found = rules.validate({"a": {"volumes": [{"name": "d"}], "backup": {"volumes": ["d"], "frequency": 3}}})
        assert [(v.rule, "did you mean" in v.message) for v in found] == [("backup-unknown-key", False)]

    def test_every_unknown_backup_key_is_reported(self):
        block = {"volumes": ["d"], "crn": "0 4 * * *", "compresion": "gz", "cron": "0 4 * * *"}
        assert broken({"volumes": [{"name": "d"}], "backup": block}) == ["backup-unknown-key", "backup-unknown-key"]

    def test_a_key_that_is_not_text_is_reported_not_a_crash(self):
        assert broken({"volumes": [{"name": "d"}], "backup": {"volumes": ["d"], 1: "x"}}) == ["backup-unknown-key"]

    def test_every_backup_key_together_is_accepted(self):
        block = {"volumes": ["d"], "cron": "0 4 * * *", "retention_days": 3, "compression": "zst", "stop_during_backup": True, "cloud_targets": ["oci"]}
        assert broken({"volumes": [{"name": "d"}], "backup": block}) == []

    def test_the_old_cloud_targets_key_is_one_violation_not_also_an_unknown_key(self):
        block = {"volumes": ["d"], rules.LEGACY_CLOUD_TARGETS_KEY: ["oci"]}
        assert broken({"volumes": [{"name": "d"}], "backup": block}) == ["legacy-cloud-targets-key"]

    @pytest.mark.parametrize(
        ("key", "value"),
        flat(
            {
                "cloud_targets": [[], ["oci"], ["r2", "b2"]],
                "retention_days": [1, 7, 365],
                "compression": ["gz", "zst", "none"],
                "stop_during_backup": [True, False],
                "cron": ["0 4 * * *", "*/5 * * * 1-5"],
            }
        ),
    )
    def test_every_valid_value_of_a_backup_setting_is_accepted(self, key, value):
        assert broken({"volumes": [{"name": "data"}], "backup": {"volumes": ["data"], key: value}}) == []

    @pytest.mark.parametrize(
        "route",
        [
            pytest.param({}, id="empty-route"),
            pytest.param({"auth": False}, id="auth-only"),
            pytest.param({"upstream": ""}, id="empty-upstream"),
            pytest.param({"upstream": "  "}, id="blank-upstream"),
            pytest.param({"upstream": None}, id="null-upstream"),
            pytest.param({"upstream": 8080}, id="numeric-upstream"),
        ],
    )
    def test_every_route_must_name_an_upstream(self, route):
        assert broken({rules.ROUTES_KEY: {"default": route}}) == ["route-upstream"]

    @pytest.mark.parametrize("flag", ["auth", "read_only"])
    @pytest.mark.parametrize("value", ["", None, 0, "false", "no"], ids=["empty", "null", "zero", "quoted-false", "quoted-no"])
    def test_a_route_flag_must_be_a_boolean(self, flag, value):
        assert broken({rules.ROUTES_KEY: {"default": {"upstream": "web:80", flag: value}}}) == ["route-flag"]

    @pytest.mark.parametrize("flag", ["auth", "read_only"])
    @pytest.mark.parametrize("value", [True, False])
    def test_a_boolean_route_flag_is_accepted(self, flag, value):
        assert broken({rules.ROUTES_KEY: {"default": {"upstream": "web:80", flag: value}}}) == []

    def test_a_misspelt_route_key_is_refused_with_a_suggestion(self):
        found = rules.validate({"a": {rules.ROUTES_KEY: {"default": {"upstream": "a:1", "readonly": True}}}})
        assert [(v.rule, "did you mean `read_only`?" in v.message) for v in found] == [("route-unknown-key", True)]

    def test_a_missing_upstream_names_its_route(self):
        found = rules.validate({"a": {rules.ROUTES_KEY: {"web": {"upstream": "a:1"}, "admin": {"auth": False}}}})
        assert [(v.rule, "`admin`" in v.message) for v in found] == [("route-upstream", True)]

    def test_a_route_map_under_the_old_key_is_refused(self):
        assert broken({rules.LEGACY_ROUTES_KEY: {"default": {"upstream": "web:80"}}}) == ["legacy-route-key"]
        assert broken({rules.LEGACY_ROUTES_KEY: {"default": {"upstream": "web:80"}}, rules.ROUTES_KEY: {"default": {"upstream": "web:80"}}}) == [
            "legacy-route-key"
        ]

    def test_the_old_key_holding_something_else_is_not_a_route_map(self):
        assert broken({rules.LEGACY_ROUTES_KEY: {}}) == []
        assert broken({rules.LEGACY_ROUTES_KEY: {"volumes": []}}) == []

    def test_cloud_targets_under_the_old_key_are_refused(self):
        volumes = {"volumes": [{"name": "d"}], "backup": {"volumes": ["d"]}}
        assert broken({**volumes, "backup": {"volumes": ["d"], rules.LEGACY_CLOUD_TARGETS_KEY: ["oci"]}}) == ["legacy-cloud-targets-key"]
        assert broken({**volumes, "backup": {"volumes": ["d"], rules.LEGACY_CLOUD_TARGETS_KEY: ["oci"], rules.CLOUD_TARGETS_KEY: ["oci"]}}) == [
            "legacy-cloud-targets-key"
        ]

    def test_cloud_targets_under_the_new_key_are_fine(self):
        assert broken({"volumes": [{"name": "d"}], "backup": {"volumes": ["d"], rules.CLOUD_TARGETS_KEY: ["oci"]}}) == []

    def test_an_app_with_no_routes_is_fine(self):
        assert broken({"volumes": [{"name": "data"}]}) == []
        assert broken({rules.ROUTES_KEY: {}}) == []

    @pytest.mark.parametrize(
        ("rule", "app"),
        flat(
            {
                "volumes-shape": [{"volumes": "data"}, {"volumes": ["data"]}, {"volumes": [{"size": 1}]}, {"volumes": [{"name": ""}]}],
                "backup-shape": [{"backup": ["data"]}, {"backup": {"volumes": "data"}}, {"backup": {"volumes": [1]}}, {"backup": {"volumes": [""]}}],
                "routes-shape": [{rules.ROUTES_KEY: ["web:80"]}, {rules.ROUTES_KEY: {"default": "web:80"}}],
            }
        ),
    )
    def test_wrong_shapes_are_reported_instead_of_crashing(self, rule, app):
        assert broken(app) == [rule]

    def test_malformed_volumes_do_not_also_fail_the_subset_check(self):
        assert broken({"volumes": "data", "backup": {"volumes": ["data"]}}) == ["volumes-shape"]

    def test_every_violation_in_an_app_is_reported_not_just_the_first(self):
        found = broken({"volumes": [{"name": "data"}], "backup": {"volumes": ["cache"]}, rules.ROUTES_KEY: {"default": {}}})
        assert sorted(found) == ["backup-volume", "route-upstream"]

    def test_violations_name_the_app_and_come_in_app_order(self):
        found = rules.validate({"ok": GOOD["web"], "one": {rules.ROUTES_KEY: {"r": {}}}, "two": {"backup": {"volumes": ["x"]}}})
        assert [(v.name, v.rule) for v in found] == [("one", "route-upstream"), ("two", "backup-volume")]

    def test_restart_after_naming_another_app_is_accepted(self):
        assert rules.validate({"a": {"restart_after": ["b"]}, "b": {}}) == []

    @pytest.mark.parametrize(
        "listed",
        [pytest.param("b", id="text"), pytest.param([1], id="number"), pytest.param([""], id="blank"), pytest.param(None, id="null")],
    )
    def test_restart_after_must_be_a_list_of_names(self, listed):
        assert broken({"restart_after": listed}) == ["restart-after-shape"]

    def test_restart_after_naming_the_app_itself_is_refused(self):
        assert broken({"restart_after": ["a"]}) == ["restart-after-self"]

    def test_restart_after_naming_an_app_not_in_the_catalog_is_refused(self):
        assert broken({"restart_after": ["ghost"]}) == ["restart-after-unknown"]

    def test_recovery_tier_1_is_accepted(self):
        assert broken({"recovery_tier": 1}) == []

    @pytest.mark.parametrize(
        "tier",
        [pytest.param(2, id="two"), pytest.param(0, id="zero"), pytest.param("1", id="text"), pytest.param(True, id="true"), pytest.param(None, id="null")],
    )
    def test_any_other_recovery_tier_is_refused(self, tier):
        assert broken({"recovery_tier": tier}) == ["recovery-tier"]

    @pytest.mark.parametrize(
        "doc",
        [
            pytest.param("docs/topics/security/openbao/deployment.md", id="grouped"),
            pytest.param("docs/topics/infra/dns/bind9.md", id="nested"),
            pytest.param("docs/topics/services/my-app_2.md", id="underscore-and-digit"),
        ],
    )
    def test_a_doc_path_under_topics_is_accepted(self, doc):
        assert broken({"doc": doc}) == []

    @pytest.mark.parametrize(
        "doc",
        [
            pytest.param("docs/README.md", id="other-docs-directory"),
            pytest.param("docs/topics/openbao.md", id="not-in-a-group"),
            pytest.param("docs/topics/security/openbao", id="no-extension"),
            pytest.param("docs/topics/security/openbao.txt", id="wrong-extension"),
            pytest.param("topics/secrets/openbao.md", id="not-repo-relative"),
            pytest.param("/docs/topics/security/openbao/deployment.md", id="absolute"),
            pytest.param("docs/topics/../decisions/x.md", id="dotdot"),
            pytest.param("docs/topics/security/../../x/a.md", id="dotdot-deeper"),
            pytest.param("docs/topics/security/open bao.md", id="space"),
            pytest.param("", id="empty"),
            pytest.param(None, id="null"),
            pytest.param(["docs/topics/security/openbao/deployment.md"], id="list"),
            pytest.param(True, id="true"),
        ],
    )
    def test_any_other_doc_is_refused(self, doc):
        assert broken({"doc": doc}) == ["doc-shape"]

    def test_several_apps_may_name_one_record(self):
        shared = "docs/topics/monitoring/beszel.md"
        assert rules.validate({"hub": {"doc": shared}, "agent": {"doc": shared}}) == []


ALPHA_VARS = inventory().host_vars["alpha"]


def override_inventory(override: object) -> BackupInventory:
    """An inventory whose only host, alpha, runs `web` with `override` as that entry's backup block."""
    return inventory(managed_hosts=("alpha",), compose_apps={"alpha": [{"name": "web", "backup": override}, {"name": "backup-agent"}]})


class TestAgainstTheInventory:
    def test_a_catalog_and_inventory_that_agree_have_no_violations(self):
        assert broken_against(inventory()) == []

    def test_every_listed_app_without_a_catalog_entry_is_reported_against_its_host(self):
        inv = inventory(compose_apps={"alpha": [{"name": "web"}, {"name": "backup-agent"}, {"name": "ghost"}], "beta": [{"name": "stray"}]})
        found = rules.validate(GOOD, inv)
        assert [(v.name, v.rule) for v in found] == [("alpha", "unknown-app"), ("beta", "unknown-app")]
        assert ["`ghost`" in found[0].message, "`stray`" in found[1].message] == [True, True]

    def test_a_catalog_entry_no_host_lists_is_accepted(self):
        assert broken_against(inventory(compose_apps={"alpha": [{"name": "web"}, {"name": "backup-agent"}], "beta": []})) == []

    def test_a_host_that_backs_up_an_app_must_list_the_backup_agent(self):
        inv = inventory(compose_apps={"alpha": [{"name": "web"}], "beta": [{"name": "agent"}]})
        (found,) = rules.validate(GOOD, inv)
        assert (found.name, found.rule, "`backup-agent`" in found.message) == ("alpha", "backup-agent-missing", True)

    def test_a_host_with_nothing_to_back_up_must_not_list_the_backup_agent(self):
        inv = inventory(compose_apps={"alpha": [{"name": "web"}, {"name": "backup-agent"}], "beta": [{"name": "agent"}, {"name": "backup-agent"}]})
        (found,) = rules.validate(GOOD, inv)
        assert (found.name, found.rule) == ("beta", "backup-agent-unneeded")

    def test_a_host_entry_that_removes_the_only_backup_leaves_the_agent_unneeded(self):
        entries = [{"name": "web", "backup": {"volumes": []}}, {"name": "backup-agent"}]
        inv = inventory(managed_hosts=("alpha",), compose_apps={"alpha": entries})
        assert [(v.name, v.rule) for v in rules.validate(GOOD, inv)] == [("alpha", "backup-agent-unneeded")]

    def test_without_an_inventory_only_the_catalog_rules_run(self):
        assert rules.validate(GOOD) == []
        assert rules.validate(GOOD, None) == []

    def test_a_cloud_target_the_storage_host_does_not_define_is_refused(self):
        catalog = {**GOOD, "web": {**GOOD["web"], "backup": {"volumes": ["data"], "cloud_targets": ["r2", "gcs"]}}}
        found = rules.validate(catalog, inventory())
        assert [(v.name, v.rule, "`gcs`" in v.message, "`r2`" in v.message) for v in found] == [("web", "cloud-target", True, False)]

    def test_every_unknown_cloud_target_is_reported(self):
        catalog = {**GOOD, "web": {**GOOD["web"], "backup": {"volumes": ["data"], "cloud_targets": ["x", "r2", "y"]}}}
        assert broken_against(inventory(), catalog) == [("web", "cloud-target"), ("web", "cloud-target")]

    def test_an_unknown_cloud_target_in_the_defaults_is_refused_under_its_own_name(self):
        assert broken_against(inventory(defaults={**DEFAULTS, "cloud_targets": ["r2", "gcs"]})) == [("backup_defaults", "cloud-target")]

    def test_a_malformed_cloud_target_list_is_a_shape_problem_only(self):
        catalog = {**GOOD, "web": {**GOOD["web"], "backup": {"volumes": ["data"], "cloud_targets": "r2"}}}
        assert broken_against(inventory(), catalog) == [("web", "backup-shape")]

    def test_the_defaults_must_supply_every_setting_in_its_shape(self):
        missing = {key: value for key, value in DEFAULTS.items() if key not in ("cron", "compression")}
        found = rules.validate(GOOD, inventory(defaults=missing))
        assert [(v.name, v.rule, "`cron`" in v.message and "`compression`" in v.message) for v in found] == [("backup_defaults", "backup-shape", True)]
        assert broken_against(inventory(defaults={**DEFAULTS, "retention_days": 0, "compression": "bz2"})) == [("backup_defaults", "backup-shape")] * 2

    @pytest.mark.parametrize(
        "extra",
        [pytest.param({"retention_day": 7}, id="misspelled-key"), pytest.param({"volumes": ["d"]}, id="key-that-belongs-to-an-app")],
    )
    def test_an_unknown_key_in_the_defaults_is_refused_under_their_own_name(self, extra):
        assert broken_against(inventory(defaults={**DEFAULTS, **extra})) == [("backup_defaults", "backup-unknown-key")]

    def test_the_old_cloud_targets_key_in_the_defaults_is_refused(self):
        found = broken_against(inventory(defaults={**DEFAULTS, rules.LEGACY_CLOUD_TARGETS_KEY: ["r2"]}))
        assert found == [("backup_defaults", "legacy-cloud-targets-key")]

    @pytest.mark.parametrize(
        ("override", "expected"),
        [
            pytest.param({"retention_day": 3}, [("alpha", "backup-unknown-key")], id="an unknown key"),
            pytest.param({rules.LEGACY_CLOUD_TARGETS_KEY: ["oci"]}, [("alpha", "legacy-cloud-targets-key")], id="the old cloud key"),
            pytest.param({"retention_days": "3"}, [("alpha", "backup-shape")], id="a bad setting"),
            pytest.param(
                {"retention_days": 0, "frequency": 1}, [("alpha", "backup-shape"), ("alpha", "backup-unknown-key")], id="a bad setting and an unknown key"
            ),
            pytest.param({"volumes": "data"}, [("alpha", "backup-shape")], id="volumes that are not a list"),
            pytest.param({"volumes": [1]}, [("alpha", "backup-shape")], id="volumes of the wrong type"),
            pytest.param({"cron": "0 1 * * *", "retention_days": 30, "cloud_targets": ["oci"]}, [], id="a valid override"),
            pytest.param({"volumes": []}, [], id="volumes emptied to switch the backup off"),
            pytest.param({"volumes": ["data"]}, [], id="volumes replaced"),
        ],
    )
    def test_a_host_override_keeps_the_same_keys_and_shapes_under_the_hosts_name(self, override, expected):
        found = broken_against(override_inventory(override))
        assert [f for f in found if f[0] == "alpha" and f[1] not in {"backup-host-credentials", "backup-agent-unneeded"}] == expected

    # A host's `backup:` override is read from its host_vars YAML, where a typo gives a string or a list and an empty key gives None.
    @pytest.mark.parametrize(
        ("override", "expected"),
        [
            pytest.param("data", [("alpha", "backup-shape")], id="a-string"),
            pytest.param(["data"], [("alpha", "backup-shape")], id="a-list"),
            pytest.param(None, [], id="null"),
        ],
    )
    def test_a_host_override_that_is_not_a_mapping_is_refused_and_a_null_one_is_fine(self, override, expected):
        assert [f for f in broken_against(override_inventory(override)) if f[1] not in {"backup-host-credentials", "backup-agent-unneeded"}] == expected

    def test_a_violation_in_an_override_names_the_app_and_the_key(self):
        inv = override_inventory({"retention_day": 3})
        (found,) = [v for v in rules.validate(GOOD, inv) if v.rule == "backup-unknown-key"]
        assert (found.name, "`web.backup.retention_day`" in found.message, "retention_days" in found.message) == ("alpha", True, True)

    def test_backup_hosts_are_the_hosts_running_a_backed_up_app_in_inventory_order(self):
        inv = inventory(
            managed_hosts=("beta", "alpha", "gamma"), compose_apps={"alpha": [{"name": "web"}], "beta": [{"name": "agent"}], "gamma": [{"name": "web"}]}
        )
        assert rules.backup_hosts(GOOD, inv) == ["alpha", "gamma"]

    # "nulls the block": an app entry whose `backup:` key is left empty in host_vars YAML loads as None.
    @pytest.mark.parametrize(
        ("entries", "expected"),
        [
            pytest.param([{"name": "web", "backup": {"volumes": []}}], [], id="removes"),
            pytest.param([{"name": "web", "backup": None}], [], id="nulls the block"),
            pytest.param([{"name": "web", "backup": {"cron": "0 1 * * *"}}], ["alpha"], id="keeps"),
            pytest.param([{"name": "agent", "backup": {"volumes": ["data"]}}], ["alpha"], id="replaces the volumes"),
            pytest.param([{"name": "unknown"}], [], id="an app the catalog lacks"),
        ],
    )
    def test_a_host_entry_can_take_an_app_out_of_the_backup_or_put_it_in(self, entries, expected):
        inv = inventory(managed_hosts=("alpha",), compose_apps={"alpha": entries})
        assert rules.backup_hosts(GOOD, inv) == expected

    @pytest.mark.parametrize(
        "missing",
        [pytest.param("seaweedfs-s3-access-key-alpha", id="access-key"), pytest.param("seaweedfs-s3-secret-key-alpha", id="secret-key")],
    )
    def test_a_backup_host_needs_each_secret_scoped_to_itself(self, missing):
        secrets = {name: entry for name, entry in inventory().secrets.items() if name != missing}
        found = rules.validate(GOOD, inventory(secrets=secrets))
        assert [(v.name, v.rule, missing in v.message) for v in found] == [("alpha", "backup-host-credentials", True)]

    def test_a_secret_scoped_to_another_host_does_not_count(self):
        secrets = {**inventory().secrets, "seaweedfs-s3-access-key-alpha": {"scope": "hosts/beta"}}
        assert broken_against(inventory(secrets=secrets)) == [("alpha", "backup-host-credentials")]

    @pytest.mark.parametrize(
        "host_vars",
        [
            pytest.param({"seaweedfs_s3_secret_key": ALPHA_VARS["seaweedfs_s3_secret_key"]}, id="no access key"),
            pytest.param({"seaweedfs_s3_access_key": ALPHA_VARS["seaweedfs_s3_access_key"]}, id="no secret key"),
            pytest.param({**ALPHA_VARS, "seaweedfs_s3_access_key": "{{ secrets_generated['seaweedfs-s3-access-key-beta'] }}"}, id="another host's secret"),
            pytest.param({**ALPHA_VARS, "seaweedfs_s3_secret_key": "hunter2"}, id="a literal"),
        ],
    )
    def test_a_backup_host_needs_both_host_vars_taken_from_its_own_secrets(self, host_vars):
        found = rules.validate(GOOD, inventory(host_vars={"alpha": host_vars, "beta": {}}))
        assert [(v.name, v.rule) for v in found] == [("alpha", "backup-host-credentials")]

    def test_a_host_with_no_backed_up_app_needs_no_credentials(self):
        inv = inventory(managed_hosts=("beta",), secrets={}, host_vars={"beta": {}})
        assert broken_against(inv) == []

    def test_every_missing_credential_is_reported(self):
        found = broken_against(inventory(secrets={}, host_vars={"alpha": {}, "beta": {}}))
        assert found == [("alpha", "backup-host-credentials")] * 4


@pytest.fixture
def run_main(tmp_path_factory, monkeypatch):
    path = tmp_path_factory.mktemp("catalog") / "catalog.yaml"

    def run(text: str | None, inv: BackupInventory | Exception | None = None, open_routes: dict | None = None) -> tuple[int, str, str]:
        if text is not None:
            path.write_text(text)
        out, err = io.StringIO(), io.StringIO()
        # The catalogs these tests write name their own apps, so the stand-in hosts list none.
        no_apps = inventory(compose_apps={"alpha": [], "beta": []})
        loader = {"side_effect": inv} if isinstance(inv, Exception) else {"return_value": inv or no_apps}
        monkeypatch.setattr(rules, "CATALOG_PATH", path)
        monkeypatch.setattr(rules, "OPEN_ROUTES", open_routes or {})
        monkeypatch.setattr(rules, "load_backup_inventory", create_autospec(rules.load_backup_inventory, **loader))
        with redirect_stdout(out), redirect_stderr(err):
            code = rules.main()
        return code, out.getvalue(), err.getvalue()

    return run


class TestMain:
    def test_passes_a_clean_catalog(self, run_main):
        code, out, err = run_main(f"{CATALOG_KEY}:\n  a:\n    volumes: [{{ name: data }}]\n    backup: {{ volumes: [data] }}\n")
        assert (code, err) == (0, "")
        assert "every app follows the catalog rules" in out

    def test_fails_on_a_catalog_with_no_apps(self, run_main):
        code, _, err = run_main(f"{CATALOG_KEY}: {{}}\n")
        assert (code, "nothing was checked" in err) == (1, True)

    def test_fails_and_names_each_violation_and_its_rule(self, run_main):
        code, _, err = run_main(f"{CATALOG_KEY}:\n  a:\n    backup: {{ volumes: [data] }}\n  b:\n    {rules.ROUTES_KEY}:\n      default: {{ auth: false }}\n")
        assert code == 1
        assert "::error::a:" in err
        assert "[backup-volume]" in err
        assert "::error::b:" in err
        assert "[route-upstream]" in err
        assert "[open-route]" in err
        assert "3 rule violation(s)" in err

    def test_fails_on_an_unreadable_catalog(self, run_main):
        code, _, err = run_main(None)
        assert code == 1
        assert "::error::can't read" in err

    def test_fails_on_an_inventory_violation_and_names_the_rule(self, run_main):
        code, _, err = run_main(f"{CATALOG_KEY}:\n  a:\n    volumes: [{{ name: data }}]\n    backup: {{ volumes: [data], cloud_targets: [gcs] }}\n")
        assert code == 1
        assert "::error::a:" in err
        assert "[cloud-target]" in err

    def test_fails_on_an_unreadable_inventory(self, run_main):
        code, _, err = run_main(f"{CATALOG_KEY}:\n  a: {{}}\n", CatalogError("can't read ansible/inventory/inventory.yaml"))
        assert code == 1
        assert "::error::can't read ansible/inventory/inventory.yaml" in err

    def test_fails_on_a_repeated_app_name(self, run_main):
        code, _, err = run_main(f"{CATALOG_KEY}:\n  a: {{}}\n  a: {{}}\n")
        assert code == 1
        assert "duplicate key" in err


OPEN = {"web": {"admin": "its own login"}}


class TestOpenRoutes:
    def test_a_listed_open_route_passes(self):
        assert rules.validate(GOOD, open_routes=OPEN) == []

    def test_an_open_route_that_is_not_listed_is_refused(self):
        found = rules.validate(GOOD, open_routes={})
        assert [(v.name, v.rule) for v in found] == [("web", "open-route")]
        assert "`admin`" in found[0].message

    def test_a_listing_for_another_route_of_the_app_does_not_cover_it(self):
        assert [v.rule for v in rules.validate(GOOD, open_routes={"web": {"default": "x"}})] == ["open-route", "stale-open-route"]

    def test_a_listing_for_another_app_does_not_cover_it(self):
        assert [v.rule for v in rules.validate(GOOD, open_routes={"agent": {"admin": "x"}})] == ["open-route", "stale-open-route"]

    @pytest.mark.parametrize("flag", [True, "false", None, 0])
    def test_only_a_boolean_false_opens_a_route(self, flag):
        catalog = {"web": {"routes": {"admin": {"upstream": "web:1", "auth": flag}}}}
        assert "open-route" not in [v.rule for v in rules.validate(catalog, open_routes={})]

    def test_a_listing_for_a_route_that_is_gated_is_stale(self):
        catalog = {"web": {"routes": {"admin": {"upstream": "web:1", "auth": True}}}}
        assert [(v.name, v.rule) for v in rules.validate(catalog, open_routes=OPEN)] == [("web", "stale-open-route")]

    def test_a_listing_for_a_route_that_is_gone_is_stale(self):
        assert [v.rule for v in rules.validate({"web": {}}, open_routes=OPEN)] == ["stale-open-route"]

    def test_a_listing_for_an_app_that_is_gone_is_stale(self):
        assert [(v.name, v.rule) for v in rules.validate({}, open_routes=OPEN)] == [("web", "stale-open-route")]

    def test_a_catalog_is_not_judged_for_open_routes_unless_a_list_is_given(self):
        assert rules.validate(GOOD) == []

    def test_main_fails_on_an_open_route_that_is_not_listed(self, run_main):
        code, _, err = run_main(f"{CATALOG_KEY}:\n  a:\n    routes:\n      default: {{ upstream: 'a:1', auth: false }}\n")
        assert (code, "[open-route]" in err) == (1, True)

    def test_main_passes_when_the_route_is_listed(self, run_main):
        text = f"{CATALOG_KEY}:\n  a:\n    routes:\n      default: {{ upstream: 'a:1', auth: false }}\n"
        assert run_main(text, open_routes={"a": {"default": "why"}})[0] == 0


class TestRealCatalog:
    def test_every_listed_open_route_states_its_reason(self):
        reasons = [reason for routes in rules.OPEN_ROUTES.values() for reason in routes.values()]
        assert reasons
        assert all(reason.strip() for reason in reasons)

    def test_the_real_backup_hosts_are_not_empty_and_are_managed_hosts(self):
        inv, catalog = load_backup_inventory(), load_catalog()
        hosts = rules.backup_hosts(catalog, inv)
        assert hosts
        assert set(hosts) <= set(inv.managed_hosts)

    def test_the_systems_every_restore_depends_on_are_marked_tier_1(self):
        catalog = load_catalog()
        marked = sorted(name for name, app in catalog.items() if app.get("recovery_tier") == 1)
        assert marked == ["openbao", "seaweedfs", "step-ca"]
