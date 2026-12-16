import sys

import pytest
from _software import HKCU, FakeSoftware
from workstation_audit.windows import UNINSTALL_KEYS, CommandFailed, installed_packages, installed_programs, run_command, windows_profile


class FakeWindows:
    """Answers the two commands that find the profile, and records what was asked."""

    def __init__(self, profile_value, linux_path):
        self.profile_value = profile_value
        self.linux_path = linux_path
        self.asked = []

    def __call__(self, argv):
        self.asked.append(list(argv))
        if argv[0] == "cmd.exe":
            return f"{self.profile_value}\r\n"
        if argv[0] == "wslpath":
            return f"{self.linux_path}\n"
        raise CommandFailed(f"unexpected {argv}")


class TestWindowsProfile:
    def test_it_asks_windows_for_the_profile_and_converts_the_path(self, tmp_path):
        windows = FakeWindows("C:\\Users\\me", tmp_path)
        assert windows_profile(windows) == tmp_path
        assert windows.asked == [["cmd.exe", "/c", "echo %USERPROFILE%"], ["wslpath", "-u", "C:\\Users\\me"]]

    def test_a_variable_cmd_could_not_expand_is_refused(self, tmp_path):
        with pytest.raises(CommandFailed, match="no user profile"):
            windows_profile(FakeWindows("%USERPROFILE%", tmp_path))

    def test_a_profile_that_is_not_a_directory_here_is_refused(self, tmp_path):
        with pytest.raises(CommandFailed, match="is not a directory"):
            windows_profile(FakeWindows("C:\\Users\\me", tmp_path / "missing"))


class TestRunCommand:
    def test_it_returns_what_the_command_printed(self):
        assert run_command([sys.executable, "-c", "print('hello')"]) == "hello\n"

    def test_a_non_zero_exit_raises_with_the_status_and_the_error_output(self):
        with pytest.raises(CommandFailed, match=r"exited 3: bad news"):
            run_command([sys.executable, "-c", "import sys; sys.stderr.write('bad news'); sys.exit(3)"])

    def test_a_command_that_is_not_there_raises(self):
        with pytest.raises(CommandFailed, match="did not run"):
            run_command(["no-such-program-for-the-audit-test"])


class TestInstalledSoftware:
    def test_programs_are_read_from_every_registry_key_and_the_store(self):
        software = FakeSoftware(programs={UNINSTALL_KEYS[0]: ["Git"], UNINSTALL_KEYS[1]: ["7-Zip"], HKCU: ["Claude"]}, store=["Microsoft.Paint"])
        assert (installed_programs(software), [call[2] for call in software.asked if call[0] == "reg.exe"]) == (
            ["Git", "7-Zip", "Claude", "Microsoft.Paint"],
            list(UNINSTALL_KEYS),
        )

    def test_a_display_name_with_spaces_and_a_version_is_kept_whole(self):
        assert installed_programs(FakeSoftware(programs=["Microsoft Visual Studio Code (User)"])) == ["Microsoft Visual Studio Code (User)"]

    @pytest.mark.parametrize("failing", ["reg.exe", "powershell.exe"])
    def test_a_source_that_fails_is_not_read_as_an_empty_one(self, failing):
        with pytest.raises(CommandFailed, match=f"{failing} exited 1"):
            installed_programs(FakeSoftware(programs=["Claude"], failing=[failing]))

    def test_packages_are_the_names_dpkg_prints(self):
        software = FakeSoftware(packages=["bash", "git"])
        assert (installed_packages(software), software.asked) == (["bash", "git"], [["dpkg-query", "-W", "-f=${Package}\\n"]])
