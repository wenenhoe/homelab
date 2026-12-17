import os

import _keys
import pytest
from _software import FakeSoftware
from _tree import write_tree
from workstation_audit.__main__ import COULD_NOT_LOOK, FOUND, OK, main
from workstation_audit.windows import CommandFailed

INNOCENT = {"Documents/notes.txt": "notes", "Desktop/todo.txt": "todo"}


@pytest.fixture
def laptop(tmp_path):
    """A Windows profile and a WSL2 home with nothing credential-shaped in them."""
    return write_tree(tmp_path / "win", INNOCENT), write_tree(tmp_path / "home", {"projects/readme.md": "hi"})


def audit(laptop, *extra, software=None, path=()):
    profile, home = laptop
    argv = ["--windows-profile", str(profile), "--wsl-home", str(home), *extra]
    return main(argv, run=software or FakeSoftware(), environ={"PATH": os.pathsep.join(map(str, path))})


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


def test_the_two_allowed_keys_pass_and_are_listed(laptop, capsys):
    profile, home = laptop
    write_tree(profile, {".ssh/operator_a": _keys.SECURITY_KEY, ".ssh/operator_b": _keys.SECURITY_KEY})
    write_tree(home, {".ssh/coding_agent": _keys.SOFTWARE_KEY})
    assert audit(laptop, "--coding-agent-key", ".ssh/coding_agent") == OK
    out = capsys.readouterr().out
    assert [label for label in ("operator-host key handle", "coding-agent host key") if f"allowed as the {label}" in out] == [
        "operator-host key handle",
        "coding-agent host key",
    ]


@pytest.mark.parametrize(
    ("relative", "content"),
    [
        pytest.param(".git-credentials", "https://user:token@github.com", id="git-credentials"),
        pytest.param(".netrc", "machine github.com login x password y", id="netrc"),
        pytest.param(".config/gh/hosts.yml", "github.com:\n    oauth_token: ghu_example\n", id="gh-login"),
    ],
)
def test_a_stored_push_credential_or_gh_login_fails_the_audit(laptop, capsys, relative, content):
    write_tree(laptop[1], {relative: content})
    assert audit(laptop) == FOUND
    assert f"FAIL  {relative}" in capsys.readouterr().out


def test_a_push_credential_cannot_be_allowed_by_naming_it(laptop):
    write_tree(laptop[1], {".git-credentials": "https://u:t@github.com"})
    with pytest.raises(SystemExit) as stopped:
        audit(laptop, "--push-credential", ".git-credentials")
    assert stopped.value.code == 2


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
    home = write_tree(tmp_path / "home", {"a": "a"})
    assert main(["--windows-profile", str(empty), "--wsl-home", str(home)], run=FakeSoftware(), environ={}) == COULD_NOT_LOOK
    assert str(empty) in capsys.readouterr().err


def test_the_windows_profile_is_found_through_windows_when_not_given(tmp_path, capsys):
    profile = write_tree(tmp_path / "win", {**INNOCENT, ".ssh/id_rsa": "k"})

    software = FakeSoftware()

    def windows(argv):
        if argv[0] == "cmd.exe":
            return "C:\\Users\\me\n"
        return f"{profile}\n" if argv[0] == "wslpath" else software(argv)

    assert main(["--wsl-home", str(write_tree(tmp_path / "home", {"a": "a"}))], run=windows, environ={}) == FOUND
    assert "FAIL  .ssh/id_rsa" in capsys.readouterr().out


def test_no_windows_profile_stops_the_audit_instead_of_passing_it(tmp_path, capsys):
    def no_windows(argv):
        raise CommandFailed("cmd.exe did not run")

    assert main(["--wsl-home", str(write_tree(tmp_path, {"a": "a"}))], run=no_windows, environ={}) == COULD_NOT_LOOK
    assert "cannot find the Windows profile (cmd.exe did not run)" in capsys.readouterr().err


class TestAssistants:
    def test_a_laptop_with_programs_that_are_not_assistants_passes(self, laptop, capsys):
        assert audit(laptop, software=FakeSoftware(programs=["Git", "7-Zip"], store=["Microsoft.WindowsCalculator"], packages=["bash", "git"])) == OK
        assert "assistants: none found" in capsys.readouterr().out

    @pytest.mark.parametrize(
        ("software", "named"),
        [
            pytest.param(FakeSoftware(programs=["Claude"]), 'Claude Desktop  windows: installed as "Claude"', id="installed-in-windows"),
            pytest.param(FakeSoftware(store=["OpenAI.ChatGPT-Desktop"]), 'ChatGPT Desktop  windows: installed as "OpenAI.ChatGPT-Desktop"', id="store-package"),
            pytest.param(FakeSoftware(packages=["bash", "goose"]), 'Goose  wsl: package "goose" is installed', id="package-in-wsl"),
        ],
    )
    def test_an_assistant_that_is_installed_fails_the_audit_and_is_named(self, laptop, capsys, software, named):
        assert audit(laptop, software=software) == FOUND
        out = capsys.readouterr().out
        assert (f"FAIL  {named}" in out, "audit failed" in out) == (True, True)

    def test_a_command_in_wsl_fails_the_audit(self, laptop, tmp_path, capsys):
        write_tree(tmp_path / "bin", {"codex": "#!/bin/sh\n"})
        assert audit(laptop, path=[tmp_path / "bin"]) == FOUND
        assert f"FAIL  Codex  wsl: command {tmp_path / 'bin' / 'codex'}" in capsys.readouterr().out

    def test_what_an_assistant_leaves_in_the_profile_fails_the_audit(self, laptop, capsys):
        write_tree(laptop[0], {"AppData/Roaming/Claude/claude_desktop_config.json": "{}"})
        assert audit(laptop) == FOUND
        assert "FAIL  Claude Desktop  windows: AppData/Roaming/Claude exists" in capsys.readouterr().out

    def test_the_same_laptop_passes_once_the_assistant_is_removed(self, laptop, tmp_path):
        write_tree(tmp_path / "bin", {"codex": "#!/bin/sh\n"})
        before = audit(laptop, path=[tmp_path / "bin"])
        (tmp_path / "bin" / "codex").unlink()
        assert (before, audit(laptop, path=[tmp_path / "bin"])) == (FOUND, OK)

    @pytest.mark.parametrize("failing", ["reg.exe", "powershell.exe", "dpkg-query"])
    def test_a_list_of_installed_software_that_cannot_be_read_stops_the_audit(self, laptop, capsys, failing):
        assert audit(laptop, software=FakeSoftware(failing=[failing])) == COULD_NOT_LOOK
        assert f"cannot list the installed software ({failing} exited 1: failed)" in capsys.readouterr().err
