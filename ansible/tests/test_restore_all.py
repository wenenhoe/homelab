"""Unit tests for restore_all.py's discovery/orchestration logic.

Run via `uv run pytest ansible/tests/ -v`. Scoped to what's mockable
without real rclone/gpg/ansible-playbook — see docs/topics/disaster-recovery/fire-drill.md for
the parts (real SeaweedFS/cloud reachability, real GPG decryption,
the actual restore role) that only a live fire drill can validate
honestly.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import create_autospec, patch

import pytest
import restore_all
import yaml


def _completed(returncode: int = 0, stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout="", stderr=stderr)


def _entry(app: str = "wastebin", host: str = "services", cloud_targets=None, timezone: str = "UTC") -> restore_all.AppManifestEntry:
    return restore_all.AppManifestEntry(
        app=app,
        host=host,
        seaweedfs_path=app,
        volumes=[f"{app}_data"],
        cloud_targets=cloud_targets if cloud_targets is not None else [{"name": "b2", "bucket": "backups-b2"}],
        timezone=timezone,
    )


def _result(app: str = "wastebin", host: str = "services") -> restore_all.DiscoveryResult:
    return restore_all.DiscoveryResult(
        entry=_entry(app, host),
        source="seaweedfs",
        object_name=f"{host}-{app}-2026-09-01T12-00-00.tar.gz.gpg",
        backup_timestamp=datetime(2026, 9, 1, 12, tzinfo=UTC),
        decrypted_path=Path(f"/nonexistent/{app}.tar.gz"),
    )


@pytest.fixture
def scratch_dir(tmp_path_factory, monkeypatch):
    path = tmp_path_factory.mktemp("scratch")
    monkeypatch.setattr(restore_all, "SCRATCH_DIR", path)
    return path


class TestPickLatest:
    def test_picks_the_newest_of_several_matching_objects(self):
        objects = [
            {"Name": "services-wastebin-2026-09-01T12-00-00.tar.gz.gpg"},
            {"Name": "services-wastebin-2026-09-03T12-00-00.tar.gz.gpg"},
            {"Name": "services-wastebin-2026-09-02T12-00-00.tar.gz.gpg"},
        ]
        name, timestamp = restore_all.pick_latest(objects, "services", "wastebin", "UTC")
        assert name == "services-wastebin-2026-09-03T12-00-00.tar.gz.gpg"
        assert timestamp == datetime(2026, 9, 3, 12, tzinfo=UTC)

    def test_reads_the_timestamp_as_wall_clock_time_in_the_hosts_timezone(self):
        objects = [{"Name": "services-wastebin-2026-09-03T12-00-00.tar.gz.gpg"}]
        _, timestamp = restore_all.pick_latest(objects, "services", "wastebin", "Asia/Singapore")
        assert timestamp == datetime(2026, 9, 3, 4, tzinfo=UTC)

    def test_ignores_objects_for_a_different_app_or_host(self):
        objects = [
            {"Name": "services-tinyauth-2026-09-01T12-00-00.tar.gz.gpg"},
            {"Name": "play-wastebin-2026-09-01T12-00-00.tar.gz.gpg"},
        ]
        assert restore_all.pick_latest(objects, "services", "wastebin", "UTC") is None

    def test_ignores_a_name_missing_the_trailing_dot_after_the_timestamp(self):
        # Guards the pattern's own r"\." anchor - a name that merely starts
        # with the right prefix but has no extension after the timestamp
        # should not match.
        objects = [{"Name": "services-wastebin-2026-09-01T12-00-00"}]
        assert restore_all.pick_latest(objects, "services", "wastebin", "UTC") is None

    def test_skips_a_directory_entry_even_when_its_name_is_the_newest_match(self):
        # A key like "<name>.gpg/part" is listed non-recursively as a directory called "<name>.gpg".
        objects = [
            {"Name": "services-wastebin-2026-09-01T12-00-00.tar.gz.gpg", "IsDir": False},
            {"Name": "services-wastebin-2026-09-09T12-00-00.tar.gz.gpg", "IsDir": True},
        ]
        name, _ = restore_all.pick_latest(objects, "services", "wastebin", "UTC")
        assert name == "services-wastebin-2026-09-01T12-00-00.tar.gz.gpg"

    def test_returns_none_when_every_matching_entry_is_a_directory(self):
        objects = [{"Name": "services-wastebin-2026-09-09T12-00-00.tar.gz.gpg", "IsDir": True}]
        assert restore_all.pick_latest(objects, "services", "wastebin", "UTC") is None

    def test_never_picks_a_signature_object_even_when_it_is_the_newest(self):
        objects = [
            {"Name": "services-wastebin-2026-09-01T12-00-00.tar.gz.gpg"},
            {"Name": "services-wastebin-2026-09-01T12-00-00.tar.gz.gpg.sig"},
            {"Name": "services-wastebin-2026-09-02T12-00-00.tar.gz.gpg.sig"},
        ]
        name, _ = restore_all.pick_latest(objects, "services", "wastebin", "UTC")
        assert name == "services-wastebin-2026-09-01T12-00-00.tar.gz.gpg"

    def test_returns_none_when_only_signature_objects_are_listed(self):
        objects = [{"Name": "services-wastebin-2026-09-01T12-00-00.tar.gz.gpg.sig"}]
        assert restore_all.pick_latest(objects, "services", "wastebin", "UTC") is None

    def test_returns_none_for_an_empty_object_list(self):
        assert restore_all.pick_latest([], "services", "wastebin", "UTC") is None


@pytest.mark.usefixtures("scratch_dir")
class TestDiscoverAndDecrypt:
    @pytest.fixture
    def good_copy_and_decrypt(self, monkeypatch):
        """Patches the copyto + gpg steps to both succeed, for tests
        that only care about the discovery/fallback branch above them."""
        monkeypatch.setattr(restore_all, "_run_rclone", create_autospec(restore_all._run_rclone, return_value=_completed()))
        monkeypatch.setattr(restore_all.subprocess, "run", create_autospec(restore_all.subprocess.run, return_value=_completed()))

    @pytest.mark.usefixtures("good_copy_and_decrypt")
    def test_uses_seaweedfs_when_it_has_a_matching_object(self):
        objects = [{"Name": "services-wastebin-2026-09-01T12-00-00.tar.gz.gpg"}]
        with patch.object(restore_all, "rclone_lsjson", return_value=objects, autospec=True):
            result = restore_all.discover_and_decrypt(_entry(), "the-bucket")

        assert result.source == "seaweedfs"
        assert result.object_name == "services-wastebin-2026-09-01T12-00-00.tar.gz.gpg"

    @pytest.mark.usefixtures("good_copy_and_decrypt")
    def test_falls_back_to_a_cloud_target_when_seaweedfs_is_unreachable(self):
        entry = _entry(cloud_targets=[{"name": "b2", "bucket": "backups-b2"}, {"name": "oci", "bucket": "backups-oci"}])
        objects = [{"Name": "services-wastebin-2026-09-01T12-00-00.tar.gz.gpg"}]

        def fake_lsjson(remote, bucket, prefix):
            if remote == "seaweedfs":
                return None  # unreachable
            if remote == "b2":
                return []  # reachable, but nothing there yet
            return objects  # oci has it

        with patch.object(restore_all, "rclone_lsjson", side_effect=fake_lsjson, autospec=True):
            result = restore_all.discover_and_decrypt(entry, "the-bucket")

        assert result.source == "oci"

    @pytest.mark.usefixtures("good_copy_and_decrypt")
    def test_falls_back_to_a_cloud_target_when_seaweedfs_is_reachable_but_empty(self):
        # A rebuilt storage host with a recreated bucket answers the
        # listing with exit 0 and no objects, not with an error.
        objects = [{"Name": "services-wastebin-2026-09-01T12-00-00.tar.gz.gpg"}]

        def fake_lsjson(remote, bucket, prefix):
            return [] if remote == "seaweedfs" else objects

        with patch.object(restore_all, "rclone_lsjson", side_effect=fake_lsjson, autospec=True):
            result = restore_all.discover_and_decrypt(_entry(), "the-bucket")

        assert result.source == "b2"

    def test_raises_when_seaweedfs_and_every_cloud_target_are_unreachable(self):
        with (
            patch.object(restore_all, "rclone_lsjson", return_value=None, autospec=True),
            pytest.raises(restore_all.RestoreAllError, match=r"seaweedfs \(unreachable\), b2 \(unreachable\)"),
        ):
            restore_all.discover_and_decrypt(_entry(), "the-bucket")

    def test_raises_when_every_source_is_reachable_but_empty(self):
        with (
            patch.object(restore_all, "rclone_lsjson", return_value=[], autospec=True),
            pytest.raises(restore_all.RestoreAllError, match=r"no objects found.*seaweedfs \(empty\), b2 \(empty\)"),
        ):
            restore_all.discover_and_decrypt(_entry(), "the-bucket")

    def test_raises_when_no_object_matches_the_expected_filename_pattern(self):
        objects = [{"Name": "not-a-matching-name.tar.gz.gpg"}]
        with patch.object(restore_all, "rclone_lsjson", return_value=objects, autospec=True), pytest.raises(restore_all.RestoreAllError, match="expected"):
            restore_all.discover_and_decrypt(_entry(), "the-bucket")

    def test_refuses_a_latest_object_without_a_gpg_suffix(self):
        # Security-relevant: every real backup_agent archive is
        # GPG-encrypted, so an unexpected non-.gpg name must not be
        # handed to gpg --decrypt as-is.
        objects = [{"Name": "services-wastebin-2026-09-01T12-00-00.tar.gz"}]
        with (
            patch.object(restore_all, "rclone_lsjson", return_value=objects, autospec=True),
            pytest.raises(restore_all.RestoreAllError, match=r"no \.gpg suffix"),
        ):
            restore_all.discover_and_decrypt(_entry(), "the-bucket")

    def test_raises_when_rclone_copyto_fails(self):
        objects = [{"Name": "services-wastebin-2026-09-01T12-00-00.tar.gz.gpg"}]
        with (
            patch.object(restore_all, "rclone_lsjson", return_value=objects, autospec=True),
            patch.object(restore_all, "_run_rclone", return_value=_completed(1, "connection refused"), autospec=True),
            pytest.raises(restore_all.RestoreAllError, match="copyto from seaweedfs failed"),
        ):
            restore_all.discover_and_decrypt(_entry(), "the-bucket")

    def test_raises_when_gpg_decrypt_fails(self):
        objects = [{"Name": "services-wastebin-2026-09-01T12-00-00.tar.gz.gpg"}]
        with (
            patch.object(restore_all, "rclone_lsjson", return_value=objects, autospec=True),
            patch.object(restore_all, "_run_rclone", return_value=_completed(), autospec=True),
            patch.object(restore_all.subprocess, "run", return_value=_completed(1, "decryption failed: No secret key"), autospec=True),
            pytest.raises(restore_all.RestoreAllError, match="gpg --decrypt failed"),
        ):
            restore_all.discover_and_decrypt(_entry(), "the-bucket")

    def test_a_failed_decrypt_leaves_neither_the_ciphertext_nor_the_partial_plaintext(self, scratch_dir):
        objects = [{"Name": "services-wastebin-2026-09-01T12-00-00.tar.gz.gpg"}]

        def fake_gpg(cmd, **_kwargs):
            Path(cmd[cmd.index("-o") + 1]).write_text("partial plaintext")
            return _completed(1, "decryption failed")

        with (
            patch.object(restore_all, "rclone_lsjson", return_value=objects, autospec=True),
            patch.object(restore_all, "_run_rclone", return_value=_completed(), autospec=True),
            patch.object(restore_all.subprocess, "run", side_effect=fake_gpg, autospec=True),
            pytest.raises(restore_all.RestoreAllError, match="gpg --decrypt failed"),
        ):
            restore_all.discover_and_decrypt(_entry(), "the-bucket")

        assert list(scratch_dir.iterdir()) == []

    def test_an_interrupted_decrypt_leaves_neither_the_ciphertext_nor_the_partial_plaintext(self, scratch_dir):
        objects = [{"Name": "services-wastebin-2026-09-01T12-00-00.tar.gz.gpg"}]

        def fake_rclone(args, timeout):
            Path(args[-1]).write_text("ciphertext")
            return _completed()

        def fake_gpg(cmd, **_kwargs):
            Path(cmd[cmd.index("-o") + 1]).write_text("partial plaintext")
            raise KeyboardInterrupt

        with (
            patch.object(restore_all, "rclone_lsjson", return_value=objects, autospec=True),
            patch.object(restore_all, "_run_rclone", side_effect=fake_rclone, autospec=True),
            patch.object(restore_all.subprocess, "run", side_effect=fake_gpg, autospec=True),
            pytest.raises(KeyboardInterrupt),
        ):
            restore_all.discover_and_decrypt(_entry(), "the-bucket")

        assert list(scratch_dir.iterdir()) == []


@pytest.fixture
def run_with(monkeypatch):
    """entries: list[AppManifestEntry]. discover_side_effect: dict
    app -> DiscoveryResult, or app -> RestoreAllError instance to
    raise. restore_results: dict app -> bool for run_app_restore."""

    def _run_with(entries, discover_side_effect, restore_results):
        monkeypatch.setattr(restore_all, "load_manifest", create_autospec(restore_all.load_manifest, return_value=("the-bucket", entries)))

        def fake_discover(entry, bucket):
            outcome = discover_side_effect[entry.app]
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome

        monkeypatch.setattr(restore_all, "discover_and_decrypt", create_autospec(restore_all.discover_and_decrypt, side_effect=fake_discover))
        mock_restore = create_autospec(restore_all.run_app_restore, side_effect=lambda r: restore_results[r.entry.app])
        monkeypatch.setattr(restore_all, "run_app_restore", mock_restore)
        mock_minecraft = create_autospec(restore_all.run_minecraft_world_restore, return_value=True)
        monkeypatch.setattr(restore_all, "run_minecraft_world_restore", mock_minecraft)
        return restore_all.main(), mock_restore, mock_minecraft

    return _run_with


@pytest.fixture
def batch_environment(monkeypatch):
    monkeypatch.setattr(restore_all, "run_discovery_setup", create_autospec(restore_all.run_discovery_setup))
    monkeypatch.setattr(restore_all, "append_audit_log", create_autospec(restore_all.append_audit_log))
    monkeypatch.setattr(sys, "argv", ["restore_all.py", "--yes"])


@pytest.mark.usefixtures("batch_environment")
class TestMainBatchOrdering:
    """The step-ca-first, step-ca-gates-everything-else contract from
    this module's own docstring - the part of main() that's safety-
    relevant rather than plumbing, so worth locking in independent of
    a live fire drill."""

    def test_aborts_before_restoring_anything_if_step_ca_discovery_fails(self, run_with):
        entries = [_entry("step-ca"), _entry("wastebin")]
        rc, mock_restore, _ = run_with(
            entries,
            discover_side_effect={"step-ca": restore_all.RestoreAllError("boom"), "wastebin": _result("wastebin")},
            restore_results={},
        )
        assert rc == 1
        mock_restore.assert_not_called()

    def test_aborts_the_rest_of_the_batch_if_step_ca_restore_fails(self, run_with):
        entries = [_entry("step-ca"), _entry("wastebin")]
        rc, mock_restore, _ = run_with(
            entries,
            discover_side_effect={"step-ca": _result("step-ca"), "wastebin": _result("wastebin")},
            restore_results={"step-ca": False, "wastebin": True},
        )
        assert rc == 1
        mock_restore.assert_called_once()

    def test_a_failed_app_does_not_block_the_rest_of_the_batch(self, run_with):
        entries = [_entry("step-ca"), _entry("appA"), _entry("appB")]
        rc, mock_restore, _ = run_with(
            entries,
            discover_side_effect={"step-ca": _result("step-ca"), "appA": _result("appA"), "appB": _result("appB")},
            restore_results={"step-ca": True, "appA": False, "appB": True},
        )
        assert rc == 1  # overall_ok is False because appA failed
        assert mock_restore.call_count == 3  # appB still ran despite appA's failure

    def test_declining_the_confirmation_prompt_restores_nothing(self, run_with, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["restore_all.py"])  # no --yes
        entries = [_entry("step-ca")]
        with patch("builtins.input", return_value="no", autospec=True):
            rc, mock_restore, _ = run_with(
                entries,
                discover_side_effect={"step-ca": _result("step-ca")},
                restore_results={"step-ca": True},
            )
        assert rc == 1
        mock_restore.assert_not_called()

    def test_minecraft_world_restore_runs_only_after_a_successful_minecraft_app_restore(self, run_with):
        entries = [_entry("step-ca"), _entry("minecraft")]
        rc, _mock_restore, mock_minecraft = run_with(
            entries,
            discover_side_effect={"step-ca": _result("step-ca"), "minecraft": _result("minecraft")},
            restore_results={"step-ca": True, "minecraft": True},
        )
        assert rc == 0
        mock_minecraft.assert_called_once()

    def test_minecraft_world_restore_is_skipped_if_the_minecraft_app_restore_fails(self, run_with):
        entries = [_entry("step-ca"), _entry("minecraft")]
        rc, _mock_restore, mock_minecraft = run_with(
            entries,
            discover_side_effect={"step-ca": _result("step-ca"), "minecraft": _result("minecraft")},
            restore_results={"step-ca": True, "minecraft": False},
        )
        assert rc == 1
        mock_minecraft.assert_not_called()


@pytest.mark.usefixtures("batch_environment")
class TestMainRemovesDecryptedArchives:
    """Discovery decrypts every app's archive before the confirmation
    prompt, so every way out of main() has to remove what was decrypted."""

    @pytest.fixture
    def decrypted(self, tmp_path):
        def _make(app: str) -> restore_all.DiscoveryResult:
            result = _result(app)
            result.decrypted_path = tmp_path / f"{app}.tar.gz"
            result.decrypted_path.write_text("plaintext")
            return result

        return _make

    @staticmethod
    def _assert_all_removed(*results: restore_all.DiscoveryResult) -> None:
        assert [r.entry.app for r in results if r.decrypted_path.exists()] == []

    def test_declining_the_prompt_removes_every_decrypted_archive(self, run_with, decrypted, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["restore_all.py"])
        step_ca, wastebin = decrypted("step-ca"), decrypted("wastebin")
        with patch("builtins.input", return_value="no", autospec=True):
            run_with(
                [_entry("step-ca"), _entry("wastebin")],
                discover_side_effect={"step-ca": step_ca, "wastebin": wastebin},
                restore_results={},
            )
        self._assert_all_removed(step_ca, wastebin)

    def test_a_missing_step_ca_removes_every_decrypted_archive(self, run_with, decrypted):
        wastebin = decrypted("wastebin")
        run_with(
            [_entry("step-ca"), _entry("wastebin")],
            discover_side_effect={"step-ca": restore_all.RestoreAllError("boom"), "wastebin": wastebin},
            restore_results={},
        )
        self._assert_all_removed(wastebin)

    def test_a_failed_step_ca_restore_removes_the_archives_of_the_apps_never_attempted(self, run_with, decrypted):
        step_ca, wastebin = decrypted("step-ca"), decrypted("wastebin")
        run_with(
            [_entry("step-ca"), _entry("wastebin")],
            discover_side_effect={"step-ca": step_ca, "wastebin": wastebin},
            restore_results={"step-ca": False},
        )
        self._assert_all_removed(step_ca, wastebin)

    def test_an_interrupted_restore_removes_the_archives_of_the_apps_not_yet_reached(self, decrypted, monkeypatch):
        step_ca, wastebin = decrypted("step-ca"), decrypted("wastebin")
        results = {"step-ca": step_ca, "wastebin": wastebin}
        entries = [_entry("step-ca"), _entry("wastebin")]
        monkeypatch.setattr(restore_all, "load_manifest", create_autospec(restore_all.load_manifest, return_value=("the-bucket", entries)))
        monkeypatch.setattr(
            restore_all,
            "discover_and_decrypt",
            create_autospec(restore_all.discover_and_decrypt, side_effect=lambda entry, _bucket: results[entry.app]),
        )
        monkeypatch.setattr(
            restore_all,
            "run_app_restore",
            create_autospec(restore_all.run_app_restore, side_effect=[True, KeyboardInterrupt]),
        )

        with pytest.raises(KeyboardInterrupt):
            restore_all.main()

        self._assert_all_removed(step_ca, wastebin)

    def test_an_interrupt_during_discovery_removes_what_was_already_decrypted(self, run_with, decrypted):
        step_ca = decrypted("step-ca")
        with pytest.raises(KeyboardInterrupt):
            run_with(
                [_entry("step-ca"), _entry("wastebin")],
                discover_side_effect={"step-ca": step_ca, "wastebin": KeyboardInterrupt()},
                restore_results={},
            )
        self._assert_all_removed(step_ca)


class TestInventoryArguments:
    @pytest.mark.parametrize(
        "call",
        [
            pytest.param(restore_all.run_discovery_setup, id="discovery-setup"),
            pytest.param(lambda: restore_all.run_app_restore(_result()), id="app-restore"),
            pytest.param(restore_all.run_minecraft_world_restore, id="minecraft-world"),
        ],
    )
    def test_every_playbook_run_loads_the_hand_written_and_the_generated_inventory(self, monkeypatch, call):
        run = create_autospec(restore_all.subprocess.run, return_value=_completed())
        monkeypatch.setattr(restore_all.subprocess, "run", run)

        call()

        command = run.call_args.args[0]
        assert [command[i + 1] for i, arg in enumerate(command) if arg == "-i"] == ["inventory/inventory.yaml", "inventory/tofu-hosts.yaml"]


class TestWorldRestoreConfirmation:
    """restore-minecraft-world.yaml empties the live world, so it asks for its own confirmation."""

    def test_the_batch_confirms_on_the_playbooks_behalf(self, monkeypatch):
        run = create_autospec(restore_all.subprocess.run, return_value=_completed())
        monkeypatch.setattr(restore_all.subprocess, "run", run)

        restore_all.run_minecraft_world_restore()

        command = run.call_args.args[0]
        assert json.loads(command[command.index("-e") + 1]) == {"restore_world_confirm": True}

    def test_the_playbook_asserts_the_confirmation_before_running_the_script(self):
        playbook = Path(__file__).resolve().parents[1] / "playbooks/restore-minecraft-world.yaml"
        tasks = yaml.safe_load(playbook.read_text())[0]["tasks"]

        assert tasks[0]["ansible.builtin.assert"]["that"] == "restore_world_confirm | default(false) | bool"
        assert "ansible.builtin.command" in tasks[1]


@pytest.mark.usefixtures("batch_environment")
class TestHostAndAppSelection:
    """A rebuilt host's restore must never reach the apps of hosts that are still live."""

    @pytest.fixture
    def fleet(self):
        return [
            _entry("step-ca", "security"),
            _entry("lldap", "security"),
            _entry("beszel-hub", "security"),
            _entry("wastebin", "services"),
            _entry("minecraft", "play"),
        ]

    @pytest.fixture
    def discovered(self, fleet):
        return {entry.app: _result(entry.app, entry.host) for entry in fleet}

    @pytest.fixture
    def all_succeed(self, fleet):
        return {entry.app: True for entry in fleet}

    def test_a_named_host_restores_only_its_own_apps(self, run_with, monkeypatch, fleet, discovered, all_succeed):
        monkeypatch.setattr(sys, "argv", ["restore_all.py", "--yes", "--host", "security"])
        rc, mock_restore, mock_minecraft = run_with(fleet, discovered, all_succeed)
        assert rc == 0
        assert [call.args[0].entry.app for call in mock_restore.call_args_list] == ["step-ca", "lldap", "beszel-hub"]
        mock_minecraft.assert_not_called()

    def test_without_a_host_every_hosts_apps_are_restored(self, run_with, fleet, discovered, all_succeed):
        rc, mock_restore, _ = run_with(fleet, discovered, all_succeed)
        assert rc == 0
        assert mock_restore.call_count == len(fleet)

    def test_a_skipped_app_is_never_discovered_or_restored(self, run_with, monkeypatch, fleet, discovered, all_succeed):
        monkeypatch.setattr(sys, "argv", ["restore_all.py", "--yes", "--host", "security", "--skip", "lldap"])
        rc, mock_restore, _ = run_with(fleet, discovered, all_succeed)
        assert rc == 0
        assert [call.args[0].entry.app for call in mock_restore.call_args_list] == ["step-ca", "beszel-hub"]
        assert [call.args[0].app for call in restore_all.discover_and_decrypt.call_args_list] == ["step-ca", "beszel-hub"]

    def test_skipping_step_ca_restores_the_rest_without_the_step_ca_gate(self, run_with, monkeypatch, fleet, discovered, all_succeed):
        monkeypatch.setattr(sys, "argv", ["restore_all.py", "--yes", "--host", "security", "--skip", "step-ca"])
        rc, mock_restore, _ = run_with(fleet, discovered, all_succeed)
        assert rc == 0
        assert [call.args[0].entry.app for call in mock_restore.call_args_list] == ["lldap", "beszel-hub"]

    def test_a_host_without_step_ca_is_not_aborted_for_lacking_it(self, run_with, monkeypatch, fleet, discovered, all_succeed):
        monkeypatch.setattr(sys, "argv", ["restore_all.py", "--yes", "--host", "services"])
        rc, mock_restore, _ = run_with(fleet, discovered, all_succeed)
        assert rc == 0
        assert [call.args[0].entry.app for call in mock_restore.call_args_list] == ["wastebin"]

    def test_step_ca_that_is_in_scope_and_cannot_be_discovered_still_aborts(self, run_with, monkeypatch, fleet, discovered, all_succeed):
        monkeypatch.setattr(sys, "argv", ["restore_all.py", "--yes", "--host", "security"])
        discovered["step-ca"] = restore_all.RestoreAllError("boom")
        rc, mock_restore, _ = run_with(fleet, discovered, all_succeed)
        assert rc == 1
        mock_restore.assert_not_called()

    @pytest.mark.parametrize(
        ("argv", "message"),
        [
            pytest.param(["--host", "securty"], r"unknown host\(s\) securty", id="host-typo"),
            pytest.param(["--skip", "lldapp"], r"unknown app\(s\) lldapp", id="app-typo"),
            pytest.param(["--host", "play", "--skip", "minecraft"], "nothing is left to restore", id="empty-selection"),
        ],
    )
    def test_a_name_the_manifest_lacks_or_an_empty_selection_stops_before_anything_is_discovered(
        self, run_with, monkeypatch, fleet, discovered, all_succeed, argv, message
    ):
        monkeypatch.setattr(sys, "argv", ["restore_all.py", "--yes", *argv])
        with pytest.raises(SystemExit, match=message):
            run_with(fleet, discovered, all_succeed)
        restore_all.discover_and_decrypt.assert_not_called()


class TestCheckSources:
    """--check lists; it never downloads, decrypts or restores."""

    NOW = datetime(2026, 11, 2, 12, tzinfo=UTC)

    @staticmethod
    def _object(host: str, app: str, stamp: str) -> dict:
        return {"Name": f"{host}-{app}-{stamp}.tar.gz.gpg"}

    def test_reports_each_sources_newest_object_and_its_age(self):
        entry = _entry("lldap", "security", cloud_targets=[{"name": "b2", "bucket": "b2-bucket"}])
        listings = {
            "seaweedfs": [self._object("security", "lldap", "2026-11-01T04-30-00"), self._object("security", "lldap", "2026-11-02T04-30-00")],
            "b2": [self._object("security", "lldap", "2026-11-01T04-30-00")],
        }
        with patch.object(restore_all, "rclone_lsjson", side_effect=lambda remote, bucket, prefix: listings[remote], autospec=True):
            rows = restore_all.check_sources([entry], "bucket", 30, self.NOW)
        assert [(r.source, r.newest, r.state, round(r.age_hours, 1)) for r in rows] == [
            ("seaweedfs", "security-lldap-2026-11-02T04-30-00.tar.gz.gpg", "ok", 7.5),
            ("b2", "security-lldap-2026-11-01T04-30-00.tar.gz.gpg", "stale", 31.5),
        ]

    def test_ages_an_archive_from_the_hosts_wall_clock_time_not_from_utc(self):
        # 04:30 in Singapore is 20:30 the evening before in UTC, 15.5 h before NOW; read as UTC it would be 7.5 h.
        entry = _entry("lldap", "security", timezone="Asia/Singapore")
        listing = [self._object("security", "lldap", "2026-11-02T04-30-00")]
        with patch.object(restore_all, "rclone_lsjson", return_value=listing, autospec=True):
            rows = restore_all.check_sources([entry], "bucket", 30, self.NOW)
        seaweedfs = next(r for r in rows if r.source == "seaweedfs")
        assert round(seaweedfs.age_hours, 1) == 15.5

    @staticmethod
    def _with_modtime(host: str, app: str, stamp: str, modtime: str) -> dict:
        return {"Name": f"{host}-{app}-{stamp}.tar.gz.gpg", "ModTime": modtime}

    @pytest.mark.parametrize(
        ("modtime", "skew"),
        [
            pytest.param("2026-11-02T20-30-00", None, id="unparseable"),
            pytest.param("2026-11-02T04:31:10+08:00", 0.0, id="the-stamp-in-the-hosts-zone"),
            pytest.param("2026-11-02T04:30:00+08:00", 0.0, id="exact"),
            pytest.param("2026-11-02T04:30:00Z", 8.0, id="copied-in-utc-at-the-same-clock-reading"),
            pytest.param("2026-11-04T10:00:00Z", 62.0, id="copied-days-later"),
        ],
    )
    def test_the_modification_time_is_compared_with_the_instant_the_name_stamps(self, modtime, skew):
        entry = _entry("lldap", "security", timezone="Asia/Singapore")
        listing = [self._with_modtime("security", "lldap", "2026-11-02T04-30-00", modtime)]
        with patch.object(restore_all, "rclone_lsjson", return_value=listing, autospec=True):
            row = next(r for r in restore_all.check_sources([entry], "bucket", 30, self.NOW) if r.source == "seaweedfs")
        assert (None if row.mtime_skew_hours is None else round(row.mtime_skew_hours)) == (None if skew is None else round(skew))

    def test_a_listing_without_a_modification_time_gives_no_skew(self):
        entry = _entry("lldap", "security")
        with patch.object(restore_all, "rclone_lsjson", return_value=[self._object("security", "lldap", "2026-11-02T04-30-00")], autospec=True):
            (row, *_) = restore_all.check_sources([entry], "bucket", 30, self.NOW)
        assert row.mtime_skew_hours is None

    @pytest.mark.parametrize(
        ("skew", "cell"),
        [(None, "-"), (0.2, "ok"), (-0.9, "ok"), (8.0, "+8.0h"), (-3.0, "-3.0h")],
    )
    def test_only_a_skew_past_the_tolerance_is_shown_as_a_number(self, skew, cell):
        row = restore_all.SourceStatus("lldap", "security", "seaweedfs", "n", 1.0, "ok", skew)
        assert restore_all._skew_cell(row) == cell

    @pytest.mark.parametrize(
        ("listing", "state"),
        [
            pytest.param(None, "unreachable", id="unreachable"),
            pytest.param([], "empty", id="no-objects"),
            pytest.param([{"Name": "notes.txt"}], "empty", id="no-match"),
        ],
    )
    def test_a_source_that_cannot_be_read_or_holds_nothing_is_said_so(self, listing, state):
        with patch.object(restore_all, "rclone_lsjson", return_value=listing, autospec=True):
            (row,) = restore_all.check_sources([_entry("lldap", "security", cloud_targets=[])], "bucket", 30, self.NOW)
        assert (row.state, row.age_hours, row.newest) == (state, None, "-")

    def test_it_lists_and_never_downloads_or_decrypts(self):
        with (
            patch.object(restore_all, "rclone_lsjson", return_value=[], autospec=True),
            patch.object(restore_all, "_run_rclone", autospec=True) as run_rclone,
            patch.object(restore_all.subprocess, "run", autospec=True) as run,
        ):
            restore_all.check_sources([_entry()], "bucket", 30, self.NOW)
        run_rclone.assert_not_called()
        run.assert_not_called()


@pytest.mark.usefixtures("batch_environment")
class TestMainCheck:
    @staticmethod
    def _rows(*states: tuple[str, str]) -> list:
        return [restore_all.SourceStatus(app, "security", "seaweedfs", "name", 1.0, state) for app, state in states]

    @pytest.fixture
    def entries(self):
        return [_entry("step-ca", "security"), _entry("lldap", "security"), _entry("wastebin", "services")]

    def _run(self, monkeypatch, entries, rows, argv):
        monkeypatch.setattr(sys, "argv", ["restore_all.py", *argv])
        monkeypatch.setattr(restore_all, "load_manifest", create_autospec(restore_all.load_manifest, return_value=("bucket", entries)))
        check = create_autospec(restore_all.check_sources, return_value=rows)
        monkeypatch.setattr(restore_all, "check_sources", check)
        restore = create_autospec(restore_all.run_app_restore)
        monkeypatch.setattr(restore_all, "run_app_restore", restore)
        return restore_all.main(), check, restore

    def test_succeeds_when_every_selected_app_has_a_fresh_source(self, monkeypatch, entries, capsys):
        rc, _, restore = self._run(monkeypatch, entries, self._rows(("step-ca", "ok"), ("lldap", "ok"), ("wastebin", "ok")), ["--check"])
        assert rc == 0
        assert "Every app has a backup within 30 hours" in capsys.readouterr().out
        restore.assert_not_called()

    def test_fails_naming_the_apps_with_no_fresh_source(self, monkeypatch, entries, capsys):
        rc, _, _ = self._run(monkeypatch, entries, self._rows(("step-ca", "ok"), ("lldap", "stale"), ("wastebin", "unreachable")), ["--check"])
        assert rc == 1
        assert "of: lldap, wastebin" in capsys.readouterr().out

    def test_one_fresh_source_is_enough_when_another_is_stale(self, monkeypatch, entries):
        rows = self._rows(("step-ca", "ok"), ("lldap", "stale"), ("lldap", "ok"), ("wastebin", "ok"))
        rc, _, _ = self._run(monkeypatch, entries, rows, ["--check"])
        assert rc == 0

    def test_a_skewed_source_is_named_in_a_warning_that_does_not_change_the_exit_status(self, monkeypatch, entries, capsys):
        rows = [
            restore_all.SourceStatus("step-ca", "security", "seaweedfs", "n", 1.0, "ok", 0.1),
            restore_all.SourceStatus("lldap", "security", "seaweedfs", "n", 1.0, "ok", 22.0),
            restore_all.SourceStatus("wastebin", "services", "seaweedfs", "n", 1.0, "ok", None),
        ]
        rc, _, _ = self._run(monkeypatch, entries, rows, ["--check"])
        out = capsys.readouterr().out
        assert rc == 0
        assert "by more than 1 hours on: lldap@seaweedfs." in out
        assert "+22.0h" in out

    def test_no_warning_when_every_modification_time_matches(self, monkeypatch, entries, capsys):
        rc, _, _ = self._run(monkeypatch, entries, self._rows(("step-ca", "ok"), ("lldap", "ok"), ("wastebin", "ok")), ["--check"])
        assert rc == 0
        assert "modification time" not in capsys.readouterr().out

    def test_the_host_filter_and_the_window_reach_the_check(self, monkeypatch, entries):
        rc, check, _ = self._run(
            monkeypatch, entries, self._rows(("step-ca", "ok"), ("lldap", "ok")), ["--check", "--host", "security", "--max-age-hours", "12"]
        )
        assert rc == 0
        selected, _bucket, window, _now = check.call_args.args
        assert ([e.app for e in selected], window) == (["step-ca", "lldap"], 12)
