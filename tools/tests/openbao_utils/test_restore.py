"""Unit tests for openbao_utils.restore.

Run via `uv run pytest tools/tests/ -v`. Fake Vault reads/writes, a
real tmp filesystem for the backup dir and catalog file - no real
Vault. Covers both phases: catalog-scoped restore
(via read_vault_path/write_vault_path) and SECRET_OWNERS restore
(via each name's own module double). Each phase's own tests neutralize
the *other* phase (an empty SECRET_OWNERS list, or an empty
catalog) rather than mocking it away - main() runs both phases
unconditionally, so leaving the other phase's real dependencies
wired up would mean an unmocked real Vault session gets built.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from openbao_utils import restore


def _run(backup_dir: Path) -> int:
    with patch.object(sys, "argv", ["restore.py", str(backup_dir)]):
        return restore.main()


class _FakeModule:
    """Minimal stand-in for a leaf_keys/rotation_keys module - just the
    two functions main() actually calls, backed by an in-memory dict."""

    def __init__(self):
        self.store: dict[str, str] = {}

    def has_secret(self, name: str) -> bool:
        return name in self.store

    def write_secret(self, name: str, value: str) -> None:
        self.store[name] = value


class _VaultModule:
    """Like _FakeModule, but its store is a Vault dict shared with the test,
    at the cloud_credentials/<category>/<name> path scoped() would use."""

    def __init__(self, vault: dict[str, str], category: str):
        self._vault = vault
        self._category = category

    def _path(self, name: str) -> str:
        return f"cloud_credentials/{self._category}/{name}"

    def has_secret(self, name: str) -> bool:
        return self._path(name) in self._vault

    def write_secret(self, name: str, value: str) -> None:
        self._vault[self._path(name)] = value


def _summary(out: str) -> dict[str, list[str]]:
    """main()'s printed summary: each heading line -> the names listed under it."""
    sections: dict[str, list[str]] = {}
    names: list[str] = []
    for line in out.splitlines():
        if line.startswith("  "):
            names.append(line.strip())
        elif line.strip():
            names = sections.setdefault(line, [])
    return sections


@pytest.fixture
def tmp(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("restore")


class TestUsageError:
    """main()'s usage/directory checks happen before either phase
    runs, so these don't need either phase mocked."""

    def test_usage_error_when_no_directory_given(self):
        with patch.object(sys, "argv", ["restore.py"]):
            rc = restore.main()
        assert rc == 1

    def test_error_when_given_path_is_not_a_directory(self, tmp):
        with patch.object(sys, "argv", ["restore.py", str(tmp / "does-not-exist")]):
            rc = restore.main()
        assert rc == 1

    def test_the_usage_line_names_the_script_and_goes_to_stderr(self, capsys):
        with patch.object(sys, "argv", ["restore.py", "one", "two"]):
            restore.main()

        captured = capsys.readouterr()
        assert captured.err == "Usage: restore.py <backup-directory>\n"
        assert captured.out == ""

    def test_the_missing_directory_is_named_on_stderr(self, tmp, capsys):
        with patch.object(sys, "argv", ["restore.py", str(tmp / "does-not-exist")]):
            restore.main()

        assert capsys.readouterr().err == f"Not a directory: {tmp / 'does-not-exist'}\n"


class TestCatalogScopedRestore:
    @pytest.fixture(autouse=True)
    def env(self, tmp, monkeypatch) -> SimpleNamespace:
        catalog_file = tmp / "catalog.yaml"
        backup_dir = tmp / "backup"
        backup_dir.mkdir()
        monkeypatch.setattr(restore, "CATALOG_PATH", catalog_file)
        # Neutralizes the other phase - an empty list means its for
        # loop never iterates, never touching a real Vault session.
        monkeypatch.setattr(restore, "SECRET_OWNERS", [])
        return SimpleNamespace(catalog_file=catalog_file, backup_dir=backup_dir)

    def test_restores_a_value_present_in_the_backup_but_not_in_vault(self, env):
        env.catalog_file.write_text("secret_catalog:\n  lldap-jwt-secret:\n    source: hex\n    store: openbao\n    scope: hosts/security\n")
        (env.backup_dir / "lldap-jwt-secret").write_text("the-old-jwt-secret")

        written = {}
        with (
            patch.object(restore, "read_vault_path", return_value=None, autospec=True),
            patch.object(restore, "write_vault_path", side_effect=lambda path, value: written.__setitem__(path, value), autospec=True),
        ):
            rc = _run(env.backup_dir)

        assert rc == 0
        assert written == {"hosts/security/lldap-jwt-secret": "the-old-jwt-secret"}

    def test_an_entry_with_no_backup_file_does_not_stop_the_entries_after_it(self, env):
        env.catalog_file.write_text(
            "secret_catalog:\n"
            "  first-secret:\n    source: hex\n    store: openbao\n    scope: hosts/security\n"
            "  second-secret:\n    source: hex\n    store: openbao\n    scope: hosts/security\n"
        )
        (env.backup_dir / "second-secret").write_text("v2")

        written = {}
        with (
            patch.object(restore, "read_vault_path", return_value=None, autospec=True),
            patch.object(restore, "write_vault_path", side_effect=lambda path, value: written.__setitem__(path, value), autospec=True),
        ):
            _run(env.backup_dir)

        assert written == {"hosts/security/second-secret": "v2"}

    def test_an_entry_already_in_vault_does_not_stop_the_entries_after_it(self, env):
        env.catalog_file.write_text(
            "secret_catalog:\n"
            "  first-secret:\n    source: hex\n    store: openbao\n    scope: hosts/security\n"
            "  second-secret:\n    source: hex\n    store: openbao\n    scope: hosts/security\n"
        )
        (env.backup_dir / "first-secret").write_text("v1")
        (env.backup_dir / "second-secret").write_text("v2")

        written = {}
        with (
            patch.object(restore, "read_vault_path", side_effect=["present", None], autospec=True),
            patch.object(restore, "write_vault_path", side_effect=lambda path, value: written.__setitem__(path, value), autospec=True),
        ):
            _run(env.backup_dir)

        assert written == {"hosts/security/second-secret": "v2"}

    def test_never_overwrites_a_value_already_in_vault(self, env):
        env.catalog_file.write_text("secret_catalog:\n  lldap-jwt-secret:\n    source: hex\n    store: openbao\n    scope: hosts/security\n")
        (env.backup_dir / "lldap-jwt-secret").write_text("stale-backup-value")

        with (
            patch.object(restore, "read_vault_path", return_value="already-there", autospec=True),
            patch.object(restore, "write_vault_path", autospec=True) as fake_write,
        ):
            rc = _run(env.backup_dir)

        assert rc == 0
        fake_write.assert_not_called()

    def test_entry_missing_from_the_backup_is_reported_not_written(self, env):
        env.catalog_file.write_text("secret_catalog:\n  never-backed-up:\n    source: manual\n    store: openbao\n    scope: hosts/services\n")

        with (
            patch.object(restore, "read_vault_path", return_value=None, autospec=True),
            patch.object(restore, "write_vault_path", autospec=True) as fake_write,
        ):
            rc = _run(env.backup_dir)

        assert rc == 0
        fake_write.assert_not_called()

    def test_skips_entries_stored_in_the_file_cache(self, env):
        env.catalog_file.write_text("secret_catalog:\n  no-scope-key:\n    source: manual\n    store: controller_file\n")
        (env.backup_dir / "no-scope-key").write_text("value")

        with (
            patch.object(restore, "read_vault_path", return_value=None, autospec=True),
            patch.object(restore, "write_vault_path", autospec=True) as fake_write,
        ):
            rc = _run(env.backup_dir)

        assert rc == 0
        fake_write.assert_not_called()

    def test_restores_backup_content_byte_for_byte_not_stripped(self, env):
        # The other phase (SECRET_OWNERS) must not strip() backup
        # content before this merge - openbao_utils/dump.py writes the raw
        # value with no added whitespace, so stripping on the way back
        # in would silently corrupt a value with meaningful
        # leading/trailing whitespace.
        env.catalog_file.write_text("secret_catalog:\n  padded-value:\n    source: manual\n    store: openbao\n    scope: hosts/services\n")
        (env.backup_dir / "padded-value").write_text("  has padding  \n")

        written = {}
        with (
            patch.object(restore, "read_vault_path", return_value=None, autospec=True),
            patch.object(restore, "write_vault_path", side_effect=lambda path, value: written.__setitem__(path, value), autospec=True),
        ):
            _run(env.backup_dir)

        assert written["hosts/services/padded-value"] == "  has padding  \n"


class TestSecretOwnersRestore:
    @pytest.fixture(autouse=True)
    def _empty_catalog(self, tmp, monkeypatch):
        catalog_file = tmp / "catalog.yaml"
        # Neutralizes the other phase - an empty catalog means
        # _scoped_catalog_entries() returns {}, never touching a real
        # Vault session via read_vault_path/write_vault_path.
        catalog_file.write_text("secret_catalog: {}\n")
        monkeypatch.setattr(restore, "CATALOG_PATH", catalog_file)

    @staticmethod
    def seed_backup_file(tmp: Path, name: str, value: str) -> None:
        (tmp / name).write_text(value)

    def test_restores_a_key_present_in_backup_but_not_vault(self, tmp):
        mod = _FakeModule()
        self.seed_backup_file(tmp, "some-key", "the-value")
        with patch.object(restore, "SECRET_OWNERS", [("some-key", mod)]):
            rc = _run(tmp)
        assert rc == 0
        assert mod.store["some-key"] == "the-value"

    def test_skips_a_key_already_present_in_vault_without_overwriting(self, tmp):
        mod = _FakeModule()
        mod.store["some-key"] = "vault-value"
        self.seed_backup_file(tmp, "some-key", "backup-value")
        with patch.object(restore, "SECRET_OWNERS", [("some-key", mod)]):
            _run(tmp)
        assert mod.store["some-key"] == "vault-value"

    def test_key_with_no_backup_file_is_left_alone(self, tmp):
        mod = _FakeModule()
        with patch.object(restore, "SECRET_OWNERS", [("some-key", mod)]):
            rc = _run(tmp)
        assert rc == 0
        assert "some-key" not in mod.store

    def test_multiple_keys_are_handled_independently(self, tmp):
        mod_a, mod_b = _FakeModule(), _FakeModule()
        self.seed_backup_file(tmp, "key-a", "value-a")
        # key-b deliberately has no backup file.
        with patch.object(restore, "SECRET_OWNERS", [("key-a", mod_a), ("key-b", mod_b)]):
            _run(tmp)
        assert mod_a.store.get("key-a") == "value-a"
        assert "key-b" not in mod_b.store

    def test_a_key_with_no_backup_does_not_stop_the_keys_after_it(self, tmp):
        mod_a, mod_b = _FakeModule(), _FakeModule()
        self.seed_backup_file(tmp, "key-b", "value-b")
        with patch.object(restore, "SECRET_OWNERS", [("key-a", mod_a), ("key-b", mod_b)]):
            _run(tmp)
        assert mod_b.store == {"key-b": "value-b"}

    def test_a_key_already_in_vault_does_not_stop_the_keys_after_it(self, tmp):
        mod_a, mod_b = _FakeModule(), _FakeModule()
        mod_a.store["key-a"] = "vault-value"
        self.seed_backup_file(tmp, "key-a", "backup-value")
        self.seed_backup_file(tmp, "key-b", "value-b")
        with patch.object(restore, "SECRET_OWNERS", [("key-a", mod_a), ("key-b", mod_b)]):
            _run(tmp)
        assert mod_b.store == {"key-b": "value-b"}

    def test_restores_backup_content_byte_for_byte_not_stripped(self, tmp):
        # See the matching test in CatalogScopedRestoreTests for the
        # full explanation.
        mod = _FakeModule()
        self.seed_backup_file(tmp, "padded-key", "  has padding  \n")
        with patch.object(restore, "SECRET_OWNERS", [("padded-key", mod)]):
            _run(tmp)
        assert mod.store["padded-key"] == "  has padding  \n"


class TestBothPhases:
    """A name with a catalog entry that SECRET_OWNERS also lists is one secret in
    one Vault path, so the summary reports it once, under the outcome it had."""

    @pytest.fixture
    def env(self, tmp, monkeypatch) -> SimpleNamespace:
        catalog_file = tmp / "catalog.yaml"
        catalog_file.write_text("secret_catalog:\n  shared-name:\n    source: manual\n    store: openbao\n    scope: cloud_credentials/leaf\n")
        backup_dir = tmp / "backup"
        backup_dir.mkdir()
        vault: dict[str, str] = {}
        monkeypatch.setattr(restore, "CATALOG_PATH", catalog_file)
        monkeypatch.setattr(
            restore,
            "SECRET_OWNERS",
            [("shared-name", _VaultModule(vault, "leaf")), ("bookkeeping-name", _VaultModule(vault, "rotation"))],
        )
        return SimpleNamespace(backup_dir=backup_dir, vault=vault)

    @pytest.mark.parametrize(
        ("in_backup", "in_vault", "expected"),
        [
            pytest.param(True, False, {"Restored to Vault (2):": ["shared-name", "bookkeeping-name"]}, id="restored"),
            pytest.param(
                True,
                True,
                {"Restored to Vault (1):": ["bookkeeping-name"], "Already in Vault, left untouched (1):": ["shared-name"]},
                id="already-in-vault",
            ),
            pytest.param(
                False,
                False,
                {"Restored to Vault (1):": ["bookkeeping-name"], "No backup file found, nothing to restore (1):": ["shared-name"]},
                id="no-backup-file",
            ),
        ],
    )
    def test_a_shared_name_is_reported_once(self, env, capsys, in_backup, in_vault, expected):
        (env.backup_dir / "bookkeeping-name").write_text("bookkeeping-value")
        if in_backup:
            (env.backup_dir / "shared-name").write_text("backup-value")
        if in_vault:
            env.vault["cloud_credentials/leaf/shared-name"] = "vault-value"

        with (
            patch.object(restore, "read_vault_path", side_effect=env.vault.get, autospec=True),
            patch.object(restore, "write_vault_path", side_effect=env.vault.__setitem__, autospec=True),
        ):
            rc = _run(env.backup_dir)

        assert rc == 0
        assert _summary(capsys.readouterr().out) == expected
