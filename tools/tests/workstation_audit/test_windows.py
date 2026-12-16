import sys

import pytest
from workstation_audit.windows import CommandFailed, run_command, windows_profile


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
