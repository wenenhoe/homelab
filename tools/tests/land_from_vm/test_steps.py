from __future__ import annotations

from land_from_vm import steps


def test_the_ready_command_tests_the_file_the_startup_script_creates() -> None:
    assert f"test -f {steps.READY_FILE}" == steps.READY_COMMAND
    assert f"touch {steps.READY_FILE}" in steps.STARTUP_SCRIPT
    assert "gh" in steps.STARTUP_SCRIPT.split("install -y -qq")[1].split()


def test_the_checkout_script_has_its_placeholders_filled_and_its_shell_variables_kept() -> None:
    assert 'git clone --quiet "$REPO_URL" "$HOME/homelab"' in steps.CHECKOUT_SCRIPT
    assert '"https://github.com/astral-sh/uv/releases/download/${version}/uv-x86_64-unknown-linux-gnu.tar.gz"' in steps.CHECKOUT_SCRIPT
    assert 'echo "${sha256}  $dir/uv.tar.gz" | sha256sum -c' in steps.CHECKOUT_SCRIPT
    assert "{checkout}" not in steps.CHECKOUT_SCRIPT


def test_the_checkout_command_quotes_the_repository_address() -> None:
    assert steps.checkout_command("https://example.org/a b.git") == "REPO_URL='https://example.org/a b.git' bash -s"


def test_the_upload_command_quotes_a_file_name_with_a_space() -> None:
    assert steps.upload_command("one two.series") == "mkdir -p series && cat > series/'one two.series'"


def test_the_land_command_passes_the_identity_and_client_id_quoted_and_names_the_series_directory() -> None:
    command = steps.land_command("Iv1.abc", "Ada Lovelace", "ada@example.org")

    assert "GIT_COMMITTER_NAME='Ada Lovelace' GIT_COMMITTER_EMAIL=ada@example.org" in command
    assert 'python -m land_from_vm.on_host --client-id Iv1.abc --dir "$HOME/series"' in command
    assert command.startswith('export PATH="$HOME/.local/bin:$PATH" && cd "$HOME/homelab/tools" && ')


def test_the_vm_is_sized_as_the_decision_says_with_the_free_tier_machine_first() -> None:
    assert steps.MACHINE_TYPES == ("e2-micro", "e2-small")


def test_the_first_boot_sets_up_swap_before_it_installs_anything_and_before_the_vm_counts_as_ready() -> None:
    script = steps.STARTUP_SCRIPT
    lines = script.splitlines()

    assert "fallocate -l 4G /swapfile" in lines
    assert lines.index("swapon --priority 1 /swapfile") < lines.index("apt-get update -qq")
    assert lines.index('apt-get install -y -qq zram-config || echo "no zram: swap is the file alone"') < lines.index(f"touch {steps.READY_FILE}")


def test_the_swap_file_is_readable_by_root_only() -> None:
    lines = steps.STARTUP_SCRIPT.splitlines()

    assert lines.index("chmod 600 /swapfile") < lines.index("mkswap -q /swapfile")


def test_the_first_boot_installs_a_compiler_for_the_dependencies_that_are_built_on_install() -> None:
    install = next(line for line in steps.STARTUP_SCRIPT.splitlines() if "gh" in line.split() and line.startswith("apt-get install"))

    assert "build-essential" in install.split()
