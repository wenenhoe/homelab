"""Every container a Molecule scenario starts besides its own platform sets both hardening defaults.

`cap_drop: [ALL]` and `no-new-privileges:true` are the standing pair for every service and helper container
(docs/topics/deploy/container-hardening.md). The `check-compose-hardening` and `check-docker-container-hardening`
hooks hold production and leave Molecule out, so this module holds what a scenario starts: the compose fixtures that
are not symlinks, the `community.docker.docker_container` tasks that start a container, and the `docker run` strings
in `command` and `shell` tasks. The scenario platforms are not read: their `molecule.yml` is a driver setting, not a
task, and they are privileged systemd containers by design.
"""

from __future__ import annotations

import os
import shlex
from pathlib import Path

import pytest
import yaml

ROLES = Path(__file__).resolve().parents[1] / "roles"

CONTAINER_MODULES = ("community.docker.docker_container", "docker_container")
SHELL_MODULES = (
    "ansible.builtin.command",
    "ansible.builtin.shell",
    "ansible.legacy.command",
    "ansible.legacy.shell",
    "command",
    "shell",
)
NO_NEW_PRIVILEGES = ("no-new-privileges:true", "no-new-privileges=true")


class _TaskLoader(yaml.SafeLoader):
    """Reads a task file as text-valued YAML: a tag such as `!vault` keeps its scalar and is not a parse error."""


_TaskLoader.add_multi_constructor("!", lambda loader, suffix, node: loader.construct_scalar(node))


def _load(text: str):
    """`text` as YAML, tags ignored; `_TaskLoader` is a `SafeLoader`, so no object is built."""
    return yaml.load(text, Loader=_TaskLoader)  # noqa: S506


def _is_derived_from(value, key: str) -> bool:
    """A Jinja expression that reads the rendered compose service's own `key`, such as `{{ svc.cap_drop }}`."""
    return isinstance(value, str) and "{{" in value and value.rstrip("} ").endswith(f".{key}")


def _sets_cap_drop_all(value) -> bool:
    """`cap_drop` is exactly `[ALL]`, or one Jinja expression that the scenario derives from a rendered compose file."""
    if _is_derived_from(value, "cap_drop"):
        return True
    return isinstance(value, list) and [str(item).upper() for item in value] == ["ALL"]


def _sets_no_new_privileges(value) -> bool:
    if _is_derived_from(value, "security_opt"):
        return True
    return isinstance(value, list) and any(str(item) in NO_NEW_PRIVILEGES for item in value)


def compose_violations(text: str) -> list[str]:
    """The services of a compose file that lack either default, by name."""
    services = (_load(text) or {}).get("services") or {}
    missing = []
    for name, service in services.items():
        if not _sets_cap_drop_all(service.get("cap_drop")):
            missing.append(f"service {name} does not set cap_drop: [ALL]")
        if not _sets_no_new_privileges(service.get("security_opt")):
            missing.append(f"service {name} does not set security_opt: [no-new-privileges:true]")
    return missing


def _task_nodes(node):
    """Every mapping in a parsed task file, at any depth, so `block`, `rescue`, `always` and plays are all reached."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _task_nodes(value)
    elif isinstance(node, list):
        for item in node:
            yield from _task_nodes(item)


def _verb_after(words: list[str], docker_at: int) -> str | None:
    """The word after `docker`, or after `docker container`."""
    rest = words[docker_at + 1 : docker_at + 3]
    if rest[:1] == ["container"]:
        rest = rest[1:]
    return rest[0] if rest else None


def _docker_run_tokens(args) -> list[str] | None:
    """The words of a `command` or `shell` task's command line, or None for an argument form with no command."""
    if isinstance(args, str):
        return shlex.split(args)
    if isinstance(args, dict):
        if isinstance(args.get("argv"), list):
            return [str(word) for word in args["argv"]]
        if isinstance(args.get("cmd"), str):
            return shlex.split(args["cmd"])
    return None


def _run_has_pair(words: list[str]) -> bool:
    """One `docker run` (its words up to the next `docker`) carries `--cap-drop ALL` and `--security-opt no-new-privileges:true`."""
    drops, opts = False, False
    for index, word in enumerate(words):
        following = words[index + 1] if index + 1 < len(words) else ""
        if word == "--cap-drop":
            drops = drops or following.upper() == "ALL"
        elif word.startswith("--cap-drop="):
            drops = drops or word.partition("=")[2].upper() == "ALL"
        elif word == "--security-opt":
            opts = opts or following in NO_NEW_PRIVILEGES
        elif word.startswith("--security-opt="):
            opts = opts or word.partition("=")[2] in NO_NEW_PRIVILEGES
    return drops and opts


def task_violations(text: str) -> list[str]:
    """The tasks of a scenario file that start a container without the pair, by task name.

    A `docker_container` task starts a container when it names an `image` and its state is not `absent`; one that
    gives only a name and `restart: true` acts on a container something else defined, and setting the pair there
    would recreate it with other settings, so it is left alone.
    """
    missing = []
    for node in _task_nodes(_load(text)):
        label = node.get("name", "<unnamed task>")
        for module in CONTAINER_MODULES:
            args = node.get(module)
            if not isinstance(args, dict) or "image" not in args or args.get("state") == "absent":
                continue
            if not _sets_cap_drop_all(args.get("cap_drop")):
                missing.append(f"task {label!r} does not set cap_drop: [ALL]")
            if not _sets_no_new_privileges(args.get("security_opts")):
                missing.append(f"task {label!r} does not set security_opts: [no-new-privileges:true]")
        for module in SHELL_MODULES:
            words = _docker_run_tokens(node.get(module))
            if words is None:
                continue
            starts = [i for i, word in enumerate(words) if word == "docker" and _verb_after(words, i) in ("run", "create")]
            for start in starts:
                end = next((i for i in range(start + 1, len(words)) if words[i] == "docker"), len(words))
                if not _run_has_pair(words[start:end]):
                    missing.append(f"task {label!r} starts a docker run without --cap-drop ALL and --security-opt no-new-privileges:true")
    return missing


def _files(*patterns: str, skip_names: tuple[str, ...] = ()) -> list[Path]:
    """The regular files under the roles that match, symlinks left out: a symlinked fixture is a production or
    shared file that is held where it lives, and a symlinked directory would list its files twice."""
    found = []
    for directory, _, names in os.walk(ROLES, followlinks=False):
        for name in names:
            path = Path(directory) / name
            if path.is_symlink() or name in skip_names:
                continue
            if any(path.match(pattern) for pattern in patterns):
                found.append(path)
    return sorted(found)


def compose_fixtures() -> list[Path]:
    return _files("*/molecule/*/files/*/compose*.y*ml", "*/molecule/*/files/*/*/compose*.y*ml", "molecule_helpers/fixtures/*/compose*.y*ml")


def scenario_task_files() -> list[Path]:
    """The playbooks and task files of the scenarios and of `molecule_helpers`; `molecule.yml`, `host_vars` and `group_vars` define no task."""
    scenarios = _files("*/molecule/*/*.y*ml", "*/molecule/*/tasks/*.y*ml", skip_names=("molecule.yml", "molecule.yaml"))
    helpers = _files("molecule_helpers/tasks/*.y*ml", "molecule_helpers/playbooks/*.y*ml")
    return [path for path in scenarios + helpers if "host_vars" not in path.parts and "group_vars" not in path.parts]


def file_violations(path: Path, check) -> list[str]:
    """`check` over one file, as lines that name it. A file that does not parse is a violation, not a skip."""
    name = str(path.relative_to(ROLES.parent)) if path.is_relative_to(ROLES.parent) else path.name
    try:
        return [f"{name}: {line}" for line in check(path.read_text())]
    except yaml.YAMLError as error:
        return [f"{name}: does not parse ({type(error).__name__})"]


def test_every_container_a_scenario_starts_sets_both_defaults():
    compose, tasks = compose_fixtures(), scenario_task_files()

    offenders = [line for path in compose for line in file_violations(path, compose_violations)]
    offenders += [line for path in tasks for line in file_violations(path, task_violations)]

    assert offenders == []
    assert compose, "no compose fixture was found: the search no longer reaches the scenarios' files/docker directories"
    assert tasks, "no scenario playbook was found"


def test_the_search_reaches_each_kind_of_container_it_holds():
    """A glob or a parse that stopped matching would leave the test above passing on nothing."""
    texts = [path.read_text() for path in scenario_task_files()]

    assert any("community.docker.docker_container:" in text for text in texts)
    assert any("docker run" in text for text in texts)
    assert any(path.name == "start_openbao_test_target.yaml" for path in scenario_task_files())
    assert any(path.name == "compose.yaml" and "molecule_helpers" in path.parts for path in compose_fixtures())
    assert any("molecule_helpers" not in path.parts and path.name.startswith("compose") for path in compose_fixtures())
    assert any("molecule_helpers" not in path.parts and path.name == "converge.yml" for path in scenario_task_files())
    assert any("molecule_helpers" not in path.parts and "tasks" in path.parts for path in scenario_task_files())


def test_a_symlinked_fixture_is_held_where_it_lives_and_not_through_the_link():
    linked = [path for path in ROLES.glob("*/molecule/*/files/*/*/compose*.y*ml") if path.is_symlink()]

    assert linked
    assert not set(linked) & set(compose_fixtures())


HARDENED_TASK = """
- name: Start a helper
  community.docker.docker_container:
    name: helper
    image: alpine
    cap_drop:
      - ALL
    security_opts:
      - no-new-privileges:true
"""


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(HARDENED_TASK, [], id="both-set"),
        pytest.param(HARDENED_TASK.replace("    cap_drop:\n      - ALL\n", ""), ["cap_drop"], id="cap_drop-dropped"),
        pytest.param(HARDENED_TASK.replace("      - ALL", "      - NET_RAW"), ["cap_drop"], id="cap_drop-names-another-capability"),
        pytest.param(HARDENED_TASK.replace("    security_opts:\n      - no-new-privileges:true\n", ""), ["security_opts"], id="security_opts-dropped"),
        pytest.param(HARDENED_TASK.replace("no-new-privileges:true", "seccomp=unconfined"), ["security_opts"], id="security_opts-names-another-option"),
        pytest.param(HARDENED_TASK.replace("no-new-privileges:true", "no-new-privileges:false"), ["security_opts"], id="no-new-privileges-false"),
        pytest.param(
            "- name: Neither\n  docker_container:\n    name: helper\n    image: alpine\n",
            ["cap_drop", "security_opts"],
            id="neither-set-under-the-short-module-name",
        ),
        pytest.param(
            HARDENED_TASK.replace("      - ALL", "      - all"),
            [],
            id="capability-case-is-not-significant",
        ),
        pytest.param(
            "- name: Derived\n  community.docker.docker_container:\n    image: x\n"
            "    cap_drop: '{{ svc.cap_drop }}'\n    security_opts: '{{ svc.security_opt }}'\n",
            [],
            id="values-derived-from-a-rendered-compose-file",
        ),
        pytest.param(
            "- name: Hidden\n  community.docker.docker_container:\n    image: x\n    cap_drop: '{{ [] }}'\n    security_opts: '{{ svc.cap_drop }}'\n",
            ["cap_drop", "security_opts"],
            id="expression-that-does-not-read-the-service-setting",
        ),
        pytest.param(
            "- name: Gone\n  community.docker.docker_container:\n    name: helper\n    state: absent\n    image: alpine\n",
            [],
            id="removal-starts-nothing",
        ),
        pytest.param(
            "- name: Restart tinyauth\n  community.docker.docker_container:\n    name: tinyauth\n    restart: true\n",
            [],
            id="restart-of-an-existing-container-has-no-image",
        ),
        pytest.param(
            "- name: Nested\n  block:\n    - name: Inner\n      community.docker.docker_container:\n        image: alpine\n",
            ["cap_drop", "security_opts"],
            id="a-task-inside-a-block",
        ),
    ],
)
def test_a_docker_container_task_that_starts_a_container_must_keep_both_defaults(text, expected):
    found = task_violations(text)

    assert len(found) == len(expected)
    assert all(setting in line for setting, line in zip(expected, found, strict=True))


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        pytest.param("docker run --rm --cap-drop ALL --security-opt no-new-privileges:true alpine ls", 0, id="both-flags"),
        pytest.param("docker run --rm --cap-drop=ALL --security-opt=no-new-privileges:true alpine ls", 0, id="equals-form"),
        pytest.param("docker run --rm --security-opt no-new-privileges:true alpine ls", 1, id="cap-drop-missing"),
        pytest.param("docker run --rm --cap-drop ALL alpine ls", 1, id="security-opt-missing"),
        pytest.param("docker run --rm --cap-drop NET_RAW --security-opt no-new-privileges:true alpine ls", 1, id="cap-drop-names-another-capability"),
        pytest.param("docker run --rm alpine ls", 1, id="neither"),
        pytest.param("docker run --rm --cap-drop ALL --security-opt no-new-privileges:true a && docker run --rm b", 1, id="second-run-unhardened"),
        pytest.param("docker run --rm a && docker run --rm --cap-drop ALL --security-opt no-new-privileges:true b", 1, id="first-run-unhardened"),
        pytest.param("docker container run --rm alpine ls", 1, id="container-run-form"),
        pytest.param("docker create --name x alpine", 1, id="create-starts-nothing-yet-but-takes-the-same-settings"),
        pytest.param("docker compose ls", 0, id="not-a-run"),
        pytest.param("docker exec box ls --cap-drop", 0, id="exec-is-not-a-start"),
    ],
)
@pytest.mark.parametrize("module", [pytest.param("ansible.builtin.command", id="command"), pytest.param("shell", id="shell")])
def test_a_docker_run_string_must_keep_both_defaults(module, command, expected):
    text = yaml.safe_dump([{"name": "Run it", module: command}])

    assert len(task_violations(text)) == expected


def test_a_docker_run_given_as_an_argv_list_is_read_by_its_words():
    hardened = [
        {
            "name": "argv",
            "ansible.builtin.command": {"argv": ["docker", "run", "--rm", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "alpine"]},
        }
    ]
    bare = [{"name": "argv", "ansible.builtin.command": {"argv": ["docker", "run", "--rm", "alpine"]}}]

    assert task_violations(yaml.safe_dump(hardened)) == []
    assert len(task_violations(yaml.safe_dump(bare))) == 1


def test_a_docker_run_given_as_cmd_is_read_as_a_string():
    bare = [{"name": "cmd", "ansible.builtin.command": {"cmd": "docker run --rm alpine"}}]

    assert len(task_violations(yaml.safe_dump(bare))) == 1


def test_a_task_file_with_a_vault_tag_still_parses():
    text = "- name: Secret\n  ansible.builtin.set_fact:\n    value: !vault |\n      $ANSIBLE_VAULT;1.1;AES256\n"

    assert task_violations(text) == []


COMPOSE = """
services:
  app:
    image: alpine
    cap_drop:
      - ALL
    security_opt:
      - no-new-privileges:true
"""


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(COMPOSE, 0, id="both-set"),
        pytest.param(COMPOSE.replace("    cap_drop:\n      - ALL\n", ""), 1, id="cap_drop-dropped"),
        pytest.param(COMPOSE.replace("    security_opt:\n      - no-new-privileges:true\n", ""), 1, id="security_opt-dropped"),
        pytest.param(COMPOSE + "  second:\n    image: alpine\n", 2, id="second-service-bare"),
        pytest.param("services: {}\n", 0, id="no-services"),
    ],
)
def test_every_service_of_a_compose_fixture_must_keep_both_defaults(text, expected):
    assert len(compose_violations(text)) == expected


@pytest.mark.parametrize("check", [pytest.param(task_violations, id="task-file"), pytest.param(compose_violations, id="compose-file")])
def test_a_file_that_does_not_parse_fails_by_name_and_is_not_skipped(tmp_path, check):
    broken = tmp_path / "converge.yml"
    broken.write_text("- name: broken\n  key: [unclosed\n")

    assert file_violations(broken, check) == ["converge.yml: does not parse (ParserError)"]
