import _keys
import pytest
from _tree import write_tree
from workstation_audit.__main__ import COULD_NOT_LOOK, FOUND, OK, main
from workstation_audit.windows import CommandFailed

INNOCENT = {"Documents/notes.txt": "notes", "Desktop/todo.txt": "todo"}


@pytest.fixture
def laptop(tmp_path):
    """A Windows profile and a WSL2 home with nothing credential-shaped in them."""
    return write_tree(tmp_path / "win", INNOCENT), write_tree(tmp_path / "home", {"projects/readme.md": "hi"})


def audit(laptop, *extra, run=None):
    profile, home = laptop
    argv = ["--windows-profile", str(profile), "--wsl-home", str(home), *extra]
    return main(argv, run=run) if run else main(argv)


def test_a_laptop_with_nothing_credential_shaped_passes(laptop, capsys):
    assert audit(laptop) == OK
    out = capsys.readouterr().out
    assert ("audit passed" in out, "2 files looked at" in out, "1 files looked at" in out) == (True, True, True)


@pytest.mark.parametrize(
    ("where", "relative", "content"),
    [
        pytest.param(0, ".ssh/id_rsa", "k", id="shared-ssh-key-in-the-windows-profile"),
        pytest.param(1, ".ssh/proxmox_vm_servers", "k", id="shared-ssh-key-in-the-wsl-home"),
        pytest.param(1, ".vault-token", "s.x", id="openbao-token"),
        pytest.param(1, "homelab/ansible/files/secrets/main-domain", "example.test", id="file-cache-in-a-clone"),
        pytest.param(0, "AppData/Roaming/tofu/credentials.tfvars", "x", id="tofu-credentials"),
        pytest.param(1, "backup/private.asc", _keys.armored("PGP PRIVATE KEY BLOCK"), id="backup-gpg-key"),
    ],
)
def test_a_credential_beyond_the_allowed_ones_fails_the_audit_and_is_named(laptop, capsys, where, relative, content):
    write_tree(laptop[where], {relative: content})
    assert audit(laptop) == FOUND
    out = capsys.readouterr().out
    assert (f"FAIL  {relative}" in out, "audit failed" in out) == (True, True)


def test_the_three_allowed_credentials_pass_and_are_listed(laptop, capsys):
    profile, home = laptop
    write_tree(profile, {".ssh/operator_a": _keys.SECURITY_KEY, ".ssh/operator_b": _keys.SECURITY_KEY})
    write_tree(home, {".ssh/coding_agent": _keys.SOFTWARE_KEY, ".git-credentials": "https://u:t@github.com"})
    assert audit(laptop, "--push-credential", ".git-credentials", "--coding-agent-key", ".ssh/coding_agent") == OK
    out = capsys.readouterr().out
    assert [label for label in ("operator-host key handle", "push credential", "coding-agent host key") if f"allowed as the {label}" in out] == [
        "operator-host key handle",
        "push credential",
        "coding-agent host key",
    ]


def test_the_same_files_fail_when_the_two_named_ones_are_not_named(laptop, capsys):
    write_tree(laptop[1], {".ssh/coding_agent": _keys.SOFTWARE_KEY, ".git-credentials": "https://u:t@github.com"})
    assert audit(laptop) == FOUND
    out = capsys.readouterr().out
    assert ("FAIL  .ssh/coding_agent" in out, "FAIL  .git-credentials" in out) == (True, True)


def test_an_operator_name_that_holds_a_software_key_fails(laptop, capsys):
    write_tree(laptop[0], {".ssh/operator_a": _keys.SOFTWARE_KEY})
    assert audit(laptop) == FOUND
    assert "FAIL  .ssh/operator_a  ssh-private-key (named as a security-key handle, but is not one)" in capsys.readouterr().out


def test_a_tree_with_no_files_is_not_a_pass(tmp_path, capsys):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["--windows-profile", str(empty), "--wsl-home", str(write_tree(tmp_path / "home", {"a": "a"}))]) == COULD_NOT_LOOK
    assert str(empty) in capsys.readouterr().err


def test_the_windows_profile_is_found_through_windows_when_not_given(tmp_path, capsys):
    profile = write_tree(tmp_path / "win", {**INNOCENT, ".ssh/id_rsa": "k"})

    def windows(argv):
        return "C:\\Users\\me\n" if argv[0] == "cmd.exe" else f"{profile}\n"

    assert main(["--wsl-home", str(write_tree(tmp_path / "home", {"a": "a"}))], run=windows) == FOUND
    assert "FAIL  .ssh/id_rsa" in capsys.readouterr().out


def test_no_windows_profile_stops_the_audit_instead_of_passing_it(tmp_path, capsys):
    def no_windows(argv):
        raise CommandFailed("cmd.exe did not run")

    assert main(["--wsl-home", str(write_tree(tmp_path, {"a": "a"}))], run=no_windows) == COULD_NOT_LOOK
    assert "cannot find the Windows profile (cmd.exe did not run)" in capsys.readouterr().err
