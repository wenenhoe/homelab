import pytest
from _tree import write_tree
from workstation_audit.assistants import ASSISTANTS, Assistant, Present, find_in_wsl, find_on_windows, path_directories

CLAUDE_DESKTOP = Assistant("Claude Desktop", windows_programs=("Claude",), windows_paths=("AppData/Roaming/Claude",))
EDITOR = Assistant("An editor", windows_programs=("Editor*",), linux_packages=("editor",), linux_commands=("editor",), linux_paths=(".editor",))


class TestFindOnWindows:
    def test_an_installed_program_is_found_whatever_its_case(self, tmp_path):
        assert find_on_windows(tmp_path, ["Git", "CLAUDE"], [CLAUDE_DESKTOP]) == [Present("Claude Desktop", "windows", 'installed as "CLAUDE"')]

    def test_a_pattern_matches_a_whole_name_with_a_suffix(self, tmp_path):
        assert [item.evidence for item in find_on_windows(tmp_path, ["Editor (User)"], [EDITOR])] == ['installed as "Editor (User)"']

    @pytest.mark.parametrize("name", ["Claudette Notes", "Not Claude", "Claude Helper"])
    def test_a_name_that_only_contains_the_pattern_is_not_found(self, tmp_path, name):
        assert find_on_windows(tmp_path, [name], [CLAUDE_DESKTOP]) == []

    def test_a_directory_in_the_profile_is_found_though_nothing_is_installed(self, tmp_path):
        write_tree(tmp_path, {"AppData/Roaming/Claude/config.json": "{}"})
        assert find_on_windows(tmp_path, [], [CLAUDE_DESKTOP]) == [Present("Claude Desktop", "windows", "AppData/Roaming/Claude exists")]

    def test_nothing_is_found_on_a_clean_profile(self, tmp_path):
        assert find_on_windows(tmp_path, ["Git"], ASSISTANTS) == []


class TestFindInWsl:
    def test_a_package_is_found(self, tmp_path):
        assert find_in_wsl(tmp_path, ["bash", "editor"], [], [EDITOR]) == [Present("An editor", "wsl", 'package "editor" is installed')]

    def test_a_command_in_a_directory_of_path_is_found(self, tmp_path):
        write_tree(tmp_path / "bin", {"editor": ""})
        assert find_in_wsl(tmp_path / "home", [], [tmp_path / "bin"], [EDITOR]) == [Present("An editor", "wsl", f"command {tmp_path / 'bin' / 'editor'}")]

    def test_a_command_in_a_users_own_directory_is_found_without_path(self, tmp_path):
        write_tree(tmp_path, {".local/bin/editor": ""})
        assert [item.evidence for item in find_in_wsl(tmp_path, [], [], [EDITOR])] == [f"command {tmp_path / '.local/bin/editor'}"]

    def test_a_directory_with_the_command_name_is_not_a_command(self, tmp_path):
        (tmp_path / "bin" / "editor").mkdir(parents=True)
        assert find_in_wsl(tmp_path / "home", [], [tmp_path / "bin"], [EDITOR]) == []

    def test_a_path_in_the_home_is_found(self, tmp_path):
        write_tree(tmp_path, {".editor/settings.json": "{}"})
        assert find_in_wsl(tmp_path, [], [], [EDITOR]) == [Present("An editor", "wsl", ".editor exists")]

    def test_nothing_is_found_on_a_clean_home(self, tmp_path):
        assert find_in_wsl(tmp_path, ["bash"], [tmp_path], ASSISTANTS) == []


def test_path_directories_leave_out_the_empty_entries():
    assert [str(entry) for entry in path_directories("/usr/bin::/opt/bin:")] == ["/usr/bin", "/opt/bin"]


class TestTheList:
    def test_each_product_is_listed_once(self):
        names = [assistant.name for assistant in ASSISTANTS]
        assert sorted(names) == sorted(set(names))

    @pytest.mark.parametrize("assistant", ASSISTANTS, ids=lambda assistant: assistant.name)
    def test_each_product_can_be_told_by_at_least_one_trace(self, assistant):
        traces = (assistant.windows_programs, assistant.windows_paths, assistant.linux_packages, assistant.linux_commands, assistant.linux_paths)
        assert any(traces)

    @pytest.mark.parametrize("assistant", ASSISTANTS, ids=lambda assistant: assistant.name)
    def test_a_path_is_relative_and_uses_forward_slashes(self, assistant):
        paths = (*assistant.windows_paths, *assistant.linux_paths)
        assert [path for path in paths if path.startswith(("/", "\\")) or "\\" in path or path.endswith("/")] == []

    @pytest.mark.parametrize("assistant", ASSISTANTS, ids=lambda assistant: assistant.name)
    def test_each_way_a_product_is_listed_finds_it(self, assistant, tmp_path):
        # A listed trace that nothing can match is a product the audit would never report.
        for relative in assistant.windows_paths:
            write_tree(tmp_path / "win", {f"{relative}/marker": ""})
        for relative in assistant.linux_paths:
            write_tree(tmp_path / "home", {f"{relative}/marker": ""})
        for command in assistant.linux_commands:
            write_tree(tmp_path / "bin", {command: ""})
        programs = [pattern.replace("*", "x") for pattern in assistant.windows_programs]
        packages = [pattern.replace("*", "x") for pattern in assistant.linux_packages]
        found = (
            *find_on_windows(tmp_path / "win", programs, [assistant]),
            *find_in_wsl(tmp_path / "home", packages, [tmp_path / "bin"], [assistant]),
        )
        listed = len(assistant.windows_paths) + len(assistant.linux_paths) + len(assistant.linux_commands)
        listed += len(programs) > 0
        listed += len(packages) > 0
        assert len(found) == listed
