from __future__ import annotations

from land_from_vm import steps


def test_the_ready_command_tests_the_file_the_startup_script_creates() -> None:
    assert f"test -f {steps.READY_FILE}" == steps.READY_COMMAND
    assert f"touch {steps.READY_FILE}" in steps.STARTUP_SCRIPT
    assert "gh" not in steps.STARTUP_SCRIPT.split("install -y -qq")[1].split()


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
    assert lines.index("apt-get install -y -qq git curl ca-certificates") < lines.index(f"touch {steps.READY_FILE}")


def test_the_swap_file_is_readable_by_root_only() -> None:
    lines = steps.STARTUP_SCRIPT.splitlines()

    assert lines.index("chmod 600 /swapfile") < lines.index("mkswap -q /swapfile")


def test_the_vm_installs_no_compiler_and_no_docker_and_only_the_land_environment() -> None:
    assert "build-essential" not in steps.STARTUP_SCRIPT
    assert "docker" not in steps.STARTUP_SCRIPT
    assert "uv sync --locked --only-group land" in steps.CHECKOUT_SCRIPT.splitlines()


def test_the_land_command_runs_in_the_land_environment() -> None:
    assert " uv run --only-group land python -m land_from_vm.on_host " in steps.land_command("Iv1.abc", "Ada", "a@example.org")


def test_gh_is_installed_from_the_pinned_release_after_its_checksum_is_checked() -> None:
    lines = steps.CHECKOUT_SCRIPT.splitlines()
    check = f'echo "{steps.GH_SHA256}  $gh_tar" | sha256sum -c'

    assert lines.index(check) < next(i for i, line in enumerate(lines) if line.startswith('tar -xzf "$gh_tar"'))
    assert f"releases/download/v{steps.GH_VERSION}/gh_{steps.GH_VERSION}_linux_amd64.tar.gz" in steps.CHECKOUT_SCRIPT


def test_every_first_boot_phase_is_marked_before_the_vm_counts_as_ready() -> None:
    lines = steps.STARTUP_SCRIPT.splitlines()

    for phase in ("started", "swap", "apt-update", "apt-install"):
        assert lines.index(f"mark {phase}") < lines.index(f"touch {steps.READY_FILE}")
    assert steps.TIMING_FILE in steps.TIMING_COMMAND


def test_timing_lines_give_each_phase_its_own_seconds_and_drop_what_is_not_a_phase() -> None:
    output = "started 40.2\nswap 41.0\nnot a phase line\napt-update x\napt-install 300.4\n"

    assert steps.timing_lines(output) == ["started: 40s since boot (+40s)", "swap: 41s since boot (+1s)", "apt-install: 300s since boot (+259s)"]
