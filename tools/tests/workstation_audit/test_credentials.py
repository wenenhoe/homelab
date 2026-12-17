import os
from pathlib import Path, PurePosixPath

import _keys
import pytest
from _tree import write_tree
from workstation_audit import credentials
from workstation_audit.credentials import Allowance, Found, allowances, classify, is_security_key_handle, judge, scan_tree

PRIVATE_PEM = _keys.armored("PRIVATE KEY")
CERTIFICATE_PEM = _keys.armored("CERTIFICATE")
PGP_PRIVATE = _keys.armored("PGP PRIVATE KEY BLOCK", "lQ")
PGP_PUBLIC = _keys.armored("PGP PUBLIC KEY BLOCK", "mQ")


def kind_of(tmp_path, relative, content):
    write_tree(tmp_path, {relative: content})
    return classify(tmp_path, PurePosixPath(relative))


@pytest.mark.parametrize(
    ("relative", "content", "kind"),
    [
        pytest.param(".ssh/id_rsa", "anything", "ssh-private-key", id="ssh-key-by-name"),
        pytest.param(".SSH/ID_ED25519", "anything", "ssh-private-key", id="ssh-key-name-in-windows-case"),
        pytest.param(".ssh/renamed", _keys.SOFTWARE_KEY, "ssh-private-key", id="ssh-key-by-content-in-ssh-dir"),
        pytest.param(".ssh/proxmox_vm_servers", "anything", "shared-ssh-key", id="the-shared-ssh-key"),
        pytest.param("keys/deploy.ppk", "PuTTY-User-Key-File-3: ssh-ed25519\n", "ssh-private-key", id="putty-key"),
        pytest.param("keys/server.key", PRIVATE_PEM, "private-key", id="pem-private-key"),
        pytest.param(".ssh/odd", PRIVATE_PEM, "ssh-private-key", id="pem-private-key-in-ssh-dir"),
        pytest.param("keys/backup.asc", PGP_PRIVATE, "gpg-private-key", id="pgp-private-key"),
        pytest.param(".gnupg/private-keys-v1.d/ABC.key", "x", "gpg-private-key", id="gpg-agent-key-store"),
        pytest.param(".gnupg/secring.gpg", "x", "gpg-private-key", id="gpg-secret-keyring"),
        pytest.param(".vault-token", "s.abc", "openbao-token", id="openbao-token-file"),
        pytest.param("ansible/files/secrets/openbao-controller-secret-id", "x", "openbao-approle", id="approle-secret-id"),
        pytest.param("ansible/files/secrets/openbao-controller-role-id", "x", "openbao-approle", id="approle-role-id"),
        pytest.param("ansible/files/secrets/main-domain", "example.test", "file-cache", id="cached-main-domain"),
        pytest.param(".config/tofu/credentials.tfvars", 'proxmox_api_token = "x"', "tofu-credential", id="tofu-credentials-file"),
        pytest.param("work/terraform.tfvars.json", "{}", "tofu-credential", id="tfvars-json"),
        pytest.param(".config/tofu/state-backend.env", "AWS_SECRET_ACCESS_KEY=x", "tofu-credential", id="tofu-backend-environment"),
        pytest.param("work/terraform.tfstate", "{}", "tofu-state", id="tofu-state"),
        pytest.param(".aws/credentials", "x", "cloud-credential", id="aws-credentials"),
        pytest.param(".config/rclone/rclone.conf", "x", "cloud-credential", id="rclone-remotes"),
        pytest.param("certs/client.p12", "x", "key-store", id="pkcs12-store"),
        pytest.param("certs/client.pfx", "x", "key-store", id="pfx-store"),
        pytest.param(".git-credentials", "https://u:t@github.com", "git-credential", id="stored-git-credential"),
        pytest.param(".config/gh/hosts.yml", "github.com:\n  oauth_token: gho_x\n", "github-token", id="gh-token-in-file"),
    ],
)
def test_a_credential_shaped_file_is_named_by_what_it_looks_like(tmp_path, relative, content, kind):
    assert kind_of(tmp_path, relative, content) == kind


@pytest.mark.parametrize(
    ("relative", "content"),
    [
        pytest.param(".ssh/id_ed25519.pub", "ssh-ed25519 AAAA", id="public-half-of-a-key"),
        pytest.param(".ssh/known_hosts", "host ssh-ed25519 AAAA", id="known-hosts"),
        pytest.param(".ssh/config", "Host x", id="ssh-client-config"),
        pytest.param("certs/ca.pem", CERTIFICATE_PEM, id="certificate-without-a-key"),
        pytest.param("keys/backup-gpg-public-key.asc", PGP_PUBLIC, id="pgp-public-key"),
        pytest.param(".config/gh/hosts.yml", "github.com:\n  user: me\n", id="gh-hosts-without-a-token"),
        pytest.param("AppData/Local/Microsoft/OneDrive/logs/general.keystore", "x", id="an-applications-own-keystore-is-not-an-infrastructure-credential"),
        pytest.param("notes/readme.md", PRIVATE_PEM, id="private-key-text-in-a-note-is-not-sniffed"),
    ],
)
def test_a_file_that_holds_no_secret_is_not_credential_shaped(tmp_path, relative, content):
    assert kind_of(tmp_path, relative, content) is None


class TestScanTree:
    def test_it_lists_what_it_finds_and_counts_every_file_it_looked_at(self, tmp_path):
        write_tree(tmp_path, {".ssh/id_rsa": "k", "docs/a.md": "a", "docs/deep/b.md": "b", ".vault-token": "s"})
        scan = scan_tree(tmp_path)
        assert (scan.files, sorted((item.path, item.kind) for item in scan.found)) == (
            4,
            [(".ssh/id_rsa", "ssh-private-key"), (".vault-token", "openbao-token")],
        )

    def test_it_does_not_look_inside_installed_packages_or_git_object_stores(self, tmp_path):
        write_tree(
            tmp_path,
            {"app/node_modules/pkg/id_rsa": "k", ".venv/lib/site-packages/x/server.key": PRIVATE_PEM, "repo/.git/objects/ab/id_rsa": "k", "repo/id_rsa": "k"},
        )
        scan = scan_tree(tmp_path)
        assert [item.path for item in scan.found] == ["repo/id_rsa"]

    @pytest.mark.parametrize(
        "relative",
        [
            pytest.param(".ansible/collections/ansible_collections/x/tests/key.pem", id="ansible-collection-fixture"),
            pytest.param(".cache/pre-commit/repo1/testdata/id_ed25519", id="hook-environment-test-data"),
            pytest.param(".CACHE/uv/archive/server.key", id="in-any-case"),
            pytest.param(".npm/_cacache/id_rsa", id="npm-cache"),
        ],
    )
    def test_it_does_not_look_inside_other_projects_files(self, tmp_path, relative):
        write_tree(tmp_path, {relative: PRIVATE_PEM, "plain.txt": "x"})
        assert scan_tree(tmp_path).found == ()

    @pytest.mark.parametrize("relative", [".ansible/other/id_rsa", ".cache/tofu/id_rsa", ".ansible/collections-copy/id_rsa", "work/.cache/pre-commit/id_rsa"])
    def test_a_directory_beside_a_pruned_one_is_still_looked_into(self, tmp_path, relative):
        write_tree(tmp_path, {relative: "k"})
        assert [item.path for item in scan_tree(tmp_path).found] == [relative]

    def test_it_still_reads_a_git_directory_outside_its_object_store(self, tmp_path):
        write_tree(tmp_path, {"repo/.git/hooks/id_rsa": "k"})
        assert [item.path for item in scan_tree(tmp_path).found] == ["repo/.git/hooks/id_rsa"]

    def test_a_tree_with_nothing_credential_shaped_reports_no_finding_but_its_files(self, tmp_path):
        write_tree(tmp_path, {"a.txt": "a", "b/c.txt": "c"})
        scan = scan_tree(tmp_path)
        assert (scan.files, scan.found) == (2, ())

    def test_a_directory_it_cannot_list_is_reported(self, tmp_path, monkeypatch):
        def walk_that_fails(top, onerror):
            onerror(PermissionError(13, "Permission denied", str(Path(top) / "locked")))
            return iter(())

        monkeypatch.setattr(credentials.os, "walk", walk_that_fails)
        assert scan_tree(tmp_path).unreadable == (str(tmp_path / "locked"),)

    def test_it_does_not_follow_a_link_to_a_directory(self, tmp_path):
        outside = write_tree(tmp_path / "outside", {"id_rsa": "k"})
        (tmp_path / "home").mkdir()
        (tmp_path / "home" / "link").symlink_to(outside, target_is_directory=True)
        assert scan_tree(tmp_path / "home").found == ()


def scan_of(tmp_path, files):
    write_tree(tmp_path, files)
    return scan_tree(tmp_path)


class TestJudge:
    def permitted(self, agent=()):
        return allowances(tuple(agent))

    def test_a_security_key_handle_under_an_operator_host_name_is_allowed(self, tmp_path):
        verdict = judge(scan_of(tmp_path, {".ssh/operator_a": _keys.SECURITY_KEY, ".ssh/operator_b": _keys.SECURITY_KEY}), self.permitted(), False)
        assert ([(item.path, label) for item, label in verdict.allowed], verdict.violations) == (
            [(".ssh/operator_a", "operator-host key handle"), (".ssh/operator_b", "operator-host key handle")],
            (),
        )

    def test_a_software_key_under_an_operator_host_name_fails(self, tmp_path):
        verdict = judge(scan_of(tmp_path, {".ssh/operator_a": _keys.SOFTWARE_KEY}), self.permitted(), False)
        assert (verdict.allowed, [item.path for item in verdict.violations]) == ((), [".ssh/operator_a"])
        assert "not one" in verdict.violations[0].kind

    def test_a_link_under_an_allowed_name_fails_though_it_points_at_a_handle(self, tmp_path):
        write_tree(tmp_path, {"elsewhere/handle": _keys.SECURITY_KEY, ".ssh/placeholder": "x"})
        os.symlink(tmp_path / "elsewhere/handle", tmp_path / ".ssh/operator_a")
        verdict = judge(scan_tree(tmp_path), self.permitted(), False)
        assert [item.path for item in verdict.violations] == [".ssh/operator_a"]

    def test_the_coding_agent_key_is_allowed_only_when_named_and_a_push_credential_never(self, tmp_path):
        scan = scan_of(tmp_path, {".git-credentials": "https://u:t@github.com", ".ssh/id_ed25519": _keys.SOFTWARE_KEY})
        named = judge(scan, self.permitted(agent=[".ssh/id_ed25519"]), False)
        unnamed = judge(scan, self.permitted(), False)
        assert (
            [(item.path, label) for item, label in named.allowed],
            [item.path for item in named.violations],
            unnamed.allowed,
            [item.path for item in unnamed.violations],
        ) == (
            [(".ssh/id_ed25519", "coding-agent host key")],
            [".git-credentials"],
            (),
            [".git-credentials", ".ssh/id_ed25519"],
        )

    def test_naming_one_path_allows_no_other(self, tmp_path):
        scan = scan_of(tmp_path, {".ssh/id_rsa": "k", ".ssh/id_ed25519": "k"})
        verdict = judge(scan, self.permitted(agent=[".ssh/id_ed25519"]), False)
        assert [item.path for item in verdict.violations] == [".ssh/id_rsa"]

    def test_a_windows_name_matches_in_any_case_and_a_linux_name_does_not(self, tmp_path):
        windows = judge(scan_of(tmp_path / "w", {".SSH/Operator_A": _keys.SECURITY_KEY}), self.permitted(), True)
        linux = judge(scan_of(tmp_path / "l", {".ssh/Operator_A": _keys.SECURITY_KEY}), self.permitted(), False)
        assert ([item.path for item, _ in windows.allowed], windows.violations, linux.allowed, [item.path for item in linux.violations]) == (
            [".SSH/Operator_A"],
            (),
            (),
            [".ssh/Operator_A"],
        )

    def test_a_finding_that_no_allowance_names_is_a_violation(self, tmp_path):
        verdict = judge(scan_of(tmp_path, {".vault-token": "s"}), (Allowance("x", ".ssh/other"),), False)
        assert verdict.violations == (Found(".vault-token", "openbao-token"),)


class TestIsSecurityKeyHandle:
    @pytest.mark.parametrize("key_type", ["sk-ssh-ed25519@openssh.com", "sk-ecdsa-sha2-nistp256@openssh.com"])
    def test_a_hardware_backed_key_is_a_handle(self, key_type):
        assert is_security_key_handle(_keys.openssh_key_file(key_type)) is True

    @pytest.mark.parametrize("key_type", ["ssh-ed25519", "ssh-rsa", "ecdsa-sha2-nistp256"])
    def test_a_software_key_is_not(self, key_type):
        assert is_security_key_handle(_keys.openssh_key_file(key_type)) is False

    @pytest.mark.parametrize(
        "data",
        [
            pytest.param(b"", id="empty"),
            pytest.param(b"not a key", id="not-a-key-file"),
            pytest.param(_keys.SECURITY_KEY[: len(_keys.SECURITY_KEY) // 2], id="cut-short"),
            pytest.param(f"{_keys.BEGIN}\n!!!!\n{_keys.END}\n".encode(), id="body-not-base64"),
            pytest.param(f"{_keys.BEGIN}\nQUJDREVGR0g=\n{_keys.END}\n".encode(), id="body-without-the-magic"),
            pytest.param(_keys.SECURITY_KEY.replace(b"BEGIN OPENSSH", b"BEGIN RSA"), id="other-armor"),
        ],
    )
    def test_anything_else_is_not(self, data):
        assert is_security_key_handle(data) is False
