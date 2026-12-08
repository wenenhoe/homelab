# Conventions

Naming and structural rules that hold across more than one component.
Not a decision record (no fork was weighed — these are patterns
already consistent across the repo) and not a topic doc (no single
component owns them). If a convention here ever needs a real trade-off
made about it, that becomes its own ADR and this doc links to it,
same as [`docs/README.md`](../../README.md) describes for any other topic.

## Naming case: Ansible-world vs Docker/systemd-world

| World | Case | Examples |
| :--- | :--- | :--- |
| Ansible: role names (`ansible/roles/*`), most playbook filenames | `snake_case` | `backup_agent`, `caddy_cert_expiry`, `step_ca_cert` |
| Docker and systemd: `docker/<app>/` directories, compose service names, unit filenames | `kebab-case` | `beszel-agent`, `step-ca`, `cloud-sync.timer` |

Match the world being named, not the file format: a `.yaml` playbook is Ansible's, and a `.service.j2` template's rendered filename is systemd's though the template sits under a role. One exception: `ansible/playbooks/ci_boot_test.yaml` has not been renamed.

## Where compose files live

A stack the `compose` role deploys through `compose_apps` keeps its
`compose.yaml` (or `compose.yaml.j2`) in `docker/<app>/`
([`adding-an-app.md`](../deploy/adding-an-app.md)). CI reads every compose
file under `docker/` as an app, so that directory holds nothing else
([`change-scoping.md`](ci/change-scoping.md)).

A stack whose content depends on data its own role derives per host keeps its
compose file under `docker/<app>/` like any other, as a `compose.yaml.j2`. The
host lists it in `compose_apps`, and the role deploys it through the `compose`
role's `init` and `deploy` as a self-managed app (`compose_self_managed_apps`):
`backup-agent` is the one today.

A Molecule scenario's compose files live in its `files/docker/<app>/`. A
fixture for an app that exists under `docker/` is a symlink to it, not a
copy ([`molecule-fixtures.md`](../testing/molecule-fixtures.md)).

## Vault KV paths

`secret/data/hosts/<hostname>/<concern>/<name>` mirrors
`host_vars/<hostname>.yaml`; `secret/data/hosts/all/<concern>/<name>`
mirrors `group_vars/all/*.yaml` — see
[ADR 0021 (Ownerless secret paths)](../../decisions/0021-secret-path-layout-for-secrets-with-no-host-owner/revision-000.md)
for why the split follows the inventory structure. Cloud provider
credentials are the one exception, on their own top-level
`secret/data/cloud_credentials/{leaf,rotation}/*` family instead of
under any host, since they anticipate a consumer split
(deploy-only vs. rotation-only identity) that `hosts/*` has no reason
to model — see [ADR 0021 (Ownerless secret paths)](../../decisions/0021-secret-path-layout-for-secrets-with-no-host-owner/revision-000.md)
and [ADR 0023 (Cloud credential logic reuse)](../../decisions/0023-reusing-cloud-credential-logic-with-the-secrets-store/revision-000.md).

## systemd units

Named for the job they do, not the host or project running it — no
`homelab-` or hostname prefix (`cloud-sync.service`, not
`homelab-cloud-sync.service`). Templated straight to
`/etc/systemd/system/<name>.service` / `.timer` by the owning role
(e.g. `ansible/roles/cloud_sync/templates/cloud-sync.service.j2`), and
every task that writes one pairs it with a `notify: Reload systemd`
handler — a unit file changing without a reload is a real, non-obvious
way for a deploy to silently not take effect. The handler is defined once,
in the `systemd_reload` role; a role that writes units includes that role
(`include_role: {name: systemd_reload}`) before its first `notify` so the
handler exists (see
[`telegram-notifications.md`](../monitoring/telegram-notifications.md#wiring-it-into-this-repo)).

## Telegram topics

One Telegram topic per concern, shared across whichever apps alert
into it (Beszel, backups, cert-renewal all route through the
same scheme) rather than one topic per app — see
[ADR 0011 (Alert routing)](../../decisions/0011-alert-routing-and-noise/revision-000.md) and
[`telegram-notifications.md`](../monitoring/telegram-notifications.md) for the
concern → topic mapping itself.

## Role inputs

A role declares what it reads in `meta/argument_specs.yml`, one spec for each entry point that a role, a playbook or a scenario calls: the `tasks_from` file without its extension, `main` when there is none ([ADR 0125 (Role and scenario design)](../../decisions/0125-how-ansible-roles-and-scenarios-are-shaped/revision-000.md)). Ansible checks a spec at its entry point and nothing at one the file does not name, so [`test_role_call_specs.py`](../../../ansible/tests/test_role_call_specs.py) reads every `include_role`, `import_role`, play `roles:` entry and role dependency and fails on a call at an entry point with no spec. `ansible-lint` fails a role with no spec file and checks the format of each one ([`pre-commit.md`](pre-commit.md)).

A spec declares:

- **The inputs** the entry point reads, with their types: the role's defaults, each inventory variable it reads by its global name (`compose_deploy_dir`, `host_domain`), and each fact another role of the play sets that it reads. A name the entry point cannot run without is `required`. A name with a default is optional, and its default is in the description, since a spec does not apply one.
- **`no_log: true`** on a secret, so a failed check does not print its value.
- **Other hosts' data** (`hostvars[...]`, another host's `backup_plan`) in the description, not as an option, since a spec checks only the host it runs on.

A spec cannot share a fragment with another, so a name several roles read is declared in each, and [`test_role_spec_shared_names.py`](../../../ansible/tests/test_role_spec_shared_names.py) fails when two declare it with different types.

A spec cannot say what the role then asserts: an input required in one mode only (`bind9`'s secondary needs `dns_primary_address`), the shape of a value (an address, a user name, the fields inside a dictionary), or a list that is not empty. `required_if` and the other cross-option keys are ignored in a role spec, so none is written.

A spec is checked on the controller before the role's first task. A scenario therefore sets every required input of the entry point it calls, including one the role reads only after the guard the scenario tests.

A refusal that only a missing or mistyped input causes is tested through the spec, not by a scenario. A scenario that refuses what a spec cannot says so in a comment before its first play. Which test a refusal, a shape or a behavior needs is in [`ansible-tests.md`](../testing/ansible-tests.md).

## Filter plugins

A filter in `ansible/filter_plugins/` holds a rule that is a function of its arguments (when one belongs there, and how it is tested, is in [`ansible-tests.md`](../testing/ansible-tests.md#filter-plugins)). `ansible.cfg` names the one directory, and Molecule reads the same `ansible.cfg`, so playbooks, roles and scenarios share it.

- **One module per subject**, whose `FilterModule.filters()` returns a dict literal, since [change scoping](ci/change-scoping.md) reads the names from it. The module docstring says what the filter decides and why the role needs it.
- **Pure Python**, apart from `AnsibleFilterError`. The role's spec checks that an input has its type; a filter checks what a spec cannot and does not repeat it.
- **Two shapes**, and a new filter takes the first unless its caller needs a value:

  | Shape | Returns | The task | Examples |
  | :--- | :--- | :--- | :--- |
  | Errors, named `<subject>_errors` | A list of messages, empty when the value is fine | `assert: that: problems \| length == 0` with `fail_msg: "{{ problems \| join(' ') }}"`, so every problem is reported at once | `bind9_host_record_errors`, `cd_agent_input_errors`, `cd_agent_chain_errors` |
  | Transform | A value, raising `AnsibleFilterError` that names the filter on an input that is not its type | Uses the value | `backup_plan`, `app_deploy_plan`, `compose_mounts` |

- **A pattern is matched whole**, with `re.fullmatch`: a value with a trailing newline is refused, since written into an `sshd` or systemd file it would start a new line.

## Tasks that read state

A task that reads state to decide what to do next never reads a failure as an absence. `failed_when: false` on a read turns an unreadable record, a comparison that never ran or a daemon that is down into "nothing there", and the next task acts on it: the seed record read once copied the staged tree over what an app had changed.

- A read tolerates the one failure it expects (a missing file, a named exit status), as `compose`'s `seed_state.yaml` does for `file not found`, and stops on every other.
- A read that must use `failed_when: false` (a probe whose exit status is the answer) is followed by a task that stops when the probe never ran: `step_ca_cert`'s `inspect.yaml` fails when `status` is undefined, and `openbao`'s `wait.yaml` and `bootstrap-security.yaml` fail on an exit status outside the expected set.
- A failed read may stand for "differs" only where the next task repairs the difference and fails loudly when it cannot (`lldap_bootstrap`'s probe runs `bootstrap.sh`; `tailscale_node`'s preference read runs `tailscale set`). The task says so.

A role that reports `changed` on every run is a bug in the role. The role probes first and acts only on drift, and the scenario's idempotence run proves it ([`AGENTS.md`](../../../AGENTS.md#security-and-reliability-defaults)).

## Playbooks

A playbook holds its hosts, order, tags and guards, and calls roles for the work: a task with behaviour of its own is in a role, where its scenarios and coverage floor are. One that stays in a playbook is a short one-off operator action with no idempotence story, such as `restore-minecraft-world.yaml`. Every playbook is listed in [`playbook_tiers.toml`](../../../ansible/tests/playbook_tiers.toml) with the layer that tests it or its reason for none, and a playbook added without an entry fails `check-playbook-tiers`. Which layer, and why the role is the unit, is in [`ansible-tests.md`](../testing/ansible-tests.md#playbooks).

## Python unit tests

Tests under `ansible/tests/` and `tools/tests/` are written pytest-native
and run with `uv run pytest ansible/tests/ tools/tests/ -n auto --dist worksteal`; the choice is in
[ADR 0069 (Python test style)](../../decisions/0069-how-python-unit-tests-are-written-and-run/revision-000.md).
Which behaviours get a test, what each kind of test asserts and how coverage
is read are in [`python-tests.md`](../testing/python-tests.md); this section is
how a test is written.

- **Style.** Plain functions or `Test*` classes, plain `assert`, and
  `pytest.raises(..., match=)`. Setup and cleanup are fixtures
  (`tmp_path` and `monkeypatch` before anything hand-rolled), not
  `setUp`, `addCleanup` or a base class. Write no new `TestCase`.
- **Variants.** Cases of one behavior are one
  `@pytest.mark.parametrize` test with an explicit `id`. A loop over data
  read from the real tree at run time, or over cases that must share
  setup a parametrized test would repeat, uses the built-in `subtests`
  fixture (`with subtests.test(...)`), so each case still reports on its
  own. Write no `subTest`.
- **Parallel runs.** That command and CI run the suite across the machine's
  cores with `pytest-xdist`, so a test runs in any order and
  beside any other: it keeps its files under `tmp_path`, binds no fixed port,
  and leaves no state in the environment or the repo checkout for another to
  read. A test that cannot meet that is a bug in the test, not a reason to
  run the suite serially. CI runs the packages as separate jobs
  ([sharded unit tests](ci/pipeline.md#sharded-unit-tests)), so a test also
  assumes nothing about what else ran in its process, and `--shard N` runs
  one of them.
- **Import roots.** Declared once in `[tool.pytest]` in `pyproject.toml`;
  a test file adds nothing to `sys.path`. A new source directory that
  tests import from is added there. `strict = true` in that table makes
  an unknown option or marker, or a duplicate parametrize id, fail the
  run, and `empty_parameter_set_mark` does the same for a parametrize
  list that is empty.
- **Fixtures.** Use the shared ones:

  | Fixture | Defined in `tools/tests/` | Gives |
  | :--- | :--- | :--- |
  | `secrets_dir` | `conftest.py` | `utils.repo.SECRETS_DIR` pointed at an empty directory |
  | `fake_vault`, `vault`, `rotation_vault` | `cloud_credentials/conftest.py` | a stand-in for Vault I/O at the layer `secret_store.py` uses; the last two add `seed()`, `get()`, `delete()` for the `leaf` or `rotation` category |
  | `root` | `doc_scripts/conftest.py`, `ci/conftest.py` | an empty stand-in repository root |
  | `response(...)` | `_responses.py` | a real `requests.Response` |
  | `http_session`, `session_class` | `_sessions.py` helpers | a real `requests.Session` with autospec'd network methods; `session_class` also replaces the class. Set `.return_value` on the expected method |
  | `b2_api` | `conftest.py`, `_b2_objects.py` | a real `B2Api` over an in-memory account, with key and bucket builders |
  | `hvac_client` | `conftest.py` | a real `hvac.Client` with every request stubbed; `token` starts `None`, so `VAULT_TOKEN` never reaches a test |
  | `ssh_client` | `conftest.py`, `_ssh_objects.py` | a real `paramiko.SSHClient` with connect, exec and close stubbed, and builders for the exec streams |
  | `identity_domains_client` | `conftest.py`, `_oci_objects.py` | the OCI client the repo's factory builds, every service call stubbed, with SDK model builders. Its methods take `**kwargs`, so assert the call |

- **Shared doubles.** A fake or a builder that a test file imports lives in a
  helper module with a name of its own (`_series_repo.py`, `_responses.py`), and
  the `conftest.py` beside it holds fixtures. A test never imports `conftest`:
  that name is whichever `conftest.py` pytest imported last, so the import lands
  on another file when a run is given other directories.
  [`test_layout.py`](../../../tools/tests/ci/test_layout.py) fails on one.
- **Paths in error messages.** `tmp_path` embeds the test's own name in
  the directory it returns. When the code under test quotes a path in
  an error, create the directory with `tmp_path_factory.mktemp("name")`,
  so a `match=` regex can't pass on the path instead of the message.
- **Test doubles.** A test chooses a double in this
  order, from
  [ADR 0070 (Test doubles binding)](../../decisions/0070-what-a-unit-tests-doubles-are-bound-to/revision-000.md).
  The real object when it builds without I/O (a `requests.Response`, a
  `subprocess.CompletedProcess`, an SDK model object). When the object
  also does I/O (a session, a client, a channel), the real one with only
  its I/O methods replaced by `patch.object(obj, "method", autospec=True)`.
  Otherwise a double bound to the real interface: `autospec=True` on a
  replaced function or method, `create_autospec(Class, instance=True)`
  for an object that cannot be built (a `subprocess.Popen`),
  `create_autospec(fn, return_value=...)` for a function placed with
  `monkeypatch.setattr`, and `patch("builtins.name", autospec=True)` for
  a builtin. A bare `Mock` or `MagicMock` is only for a value handed back
  unchanged or a callback. A fake with behaviour of its own (`FakeVault`)
  and a plain value (a path, an argv list) are not doubles.
- **Assertions.** A test ends in an assertion on an outcome the code
  under test decides: a returned value, a raised error, or a side effect
  that happened. Three shapes do not meet that:
  - *No assertion.* A test whose behavior is "does not raise" asserts
    what the code did instead (a value returned, nothing sent), or it
    is not written.
  - *Pass-through.* A test that stubs a collaborator to return a value
    and asserts the code returns it uses a value the code could not
    produce by itself. A stub returning `0` with an assertion on `0`
    still passes when the code hard-codes `0`.
  - *Mock calls only.* A test that asserts only that a mock was called
    asserts the arguments too when it has any
    (`assert_called_once_with`), because the call is the effect under
    test. A bare `assert_called()` or `assert_called_once()` is not
    counted as an assertion by the script check below.
- **Inputs.** A test passes the states a caller can produce. A `None` or
  wrong-typed argument to an annotated parameter belongs only where the
  code reads data from outside the program, such as a parsed JSON
  document that is not an object.
- **Mutation testing.** It is run by hand, with tooling kept outside this repo, when a credential module's
  tests change, never in CI; see [`mutation-testing.md`](../testing/mutation-testing.md) for when and what stays private,
  and [`python-tests.md`](../testing/python-tests.md#mutation-testing) for how a survivor becomes a test.
- **Checked by script.** A test with no check (see
  [`python-tests.md`](../testing/python-tests.md#checks-that-hold-the-rules)
  for the names counted), a `sys.path` edit and a `TestCase` or `subTest` fail
  [`test_test_style.py`](../../../tools/tests/ci/test_test_style.py). Ruff fails a `pytest.raises` of a broad
  exception without `match=`, a `raises` block of more than one statement, an assertion on the exception inside an
  `except`, a unittest-style assertion and a fixture that yields with no teardown (`PT009`, `PT011`, `PT012`,
  `PT017` and `PT022` in `pyproject.toml`).

## Shell tests

Bats tests under `tools/tests/shell/` cover the shell scripts that decide an
outcome worth protecting; the choice is
[ADR 0086 (Shell script tests)](../../decisions/0086-testing-the-control-flow-of-shell-scripts/revision-000.md),
and how to run them and what the harness does is in
[`shell-tests.md`](../testing/shell-tests.md).

- **Which scripts.** A script gets a test file when it has a branch that
  decides an outcome worth protecting: a failure path, a cleanup guarantee,
  a confirmation, an exit status others rely on. A script that only
  assembles one `docker run` or `docker exec` invocation does not. One
  `.bats` file per script, named for it with underscores
  (`run_restore.sh` is `run_restore.bats`).
- **Setup.** Setup stays in `setup`, never at file level: Bats evaluates a
  test file more than once. `setup` loads `test_helper/harness` and calls
  `harness_setup`; `teardown` calls `harness_teardown`, which fails a test
  that ran a tool it did not stub
  ([the harness](../testing/shell-tests.md#the-harness)).
- **Stubs.** A test replaces the stubs it needs with `stub`, and varies one's
  behaviour with an environment variable set for one `run`, not with a second
  stub. A tool a script starts to call is added to `HARNESS_EXTERNAL_TOOLS`.
  A test that asserts on a call asserts the whole logged line, not that the
  call happened.
- **Assertions.** A test ends in an assertion on an outcome the script
  decides: an exit status (`run -N`), an output line, a file or directory
  that exists or does not, or the order of calls in the stub log. A negated
  check is `run !`, never a bare `!`, which does not fail a Bats test;
  `shellcheck` flags it. A test for a side effect asserts the side effect
  happened, as in the Python tests above.
- **What gets a test.** The rules written for Python hold here too: [which
  behaviours get none](../testing/python-tests.md#what-a-test-of-a-decision-covers),
  [when a test is redundant](../testing/python-tests.md#when-a-test-is-redundant)
  and [a search proving it found something and a new test being seen to
  fail](../testing/python-tests.md#building-a-test-and-keeping-the-suite-small).
- **A refusal needs a control.** `refute_output`, `refute_line` and `run !` on
  the call log also pass when nothing was recorded or the pattern is mistyped.
  Assert in the same test, or in another test of the file, that the log or
  output searched holds calls or lines written the way the pattern writes them.
- **Lint.** The `shellcheck` hook reads the `.bats` files and the harness
  as it reads the scripts; no other hook is involved.

## What a check must earn

A script, test or hook stays only if it passes the first line below that fits
it. A warning that never fails is made to fail or removed.

1. **Guardrail.** It protects security, data, delivery integrity or an
   agent-safety rule. It stays and states the failure it prevents.
2. **Industry practice.** A standard tool at its defaults stays. A practice the
   industry finds bad goes.
3. **Bespoke.** It stays when it names a failure that happens without it, runs
   quietly and nothing else holds the same rule. It goes when it hinders
   development: a warning nobody acts on, a false failure, or a cost on every
   commit larger than what it catches.
4. **Placement.** A rule that is fuzzy, noisy or rare is judged by a reviewer
   ([the checklists](agent-review.md)), not a script. A rule a reviewer keeps applying that a script can decide is
   made a script.

A test that runs a gate over the real tree stays only if it guards the gate's
parsing or its exception table. One that repeats the hook's own run is removed.

## Commits

Every patch the maintainer applies has one form, whichever repository it is for. A change to this repository is delivered as a series ([`writing-a-series.md`](writing-a-series.md)); the form below is what each of its commits carries.

- **Identity.** The author is the maintainer, as the history of `main` shows: the author of the newest commit that is not a bot's, from `git log --no-merges --format='%an|%ae' | grep -v '\[bot\]' | head -1`. The committer is `Claude <noreply@anthropic.com>`, the session's own, which the cloud session's hook asks for. A patch carries the author and not the committer, and `git am` sets the committer to the maintainer's, so the committer never reaches `main`. Set both for the one command (`GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME`, `GIT_COMMITTER_EMAIL`), so no repository's configuration changes. The history is needed, so clone with all of it, which [the checks need too](checks-without-docker.md#pre-commit).
- **Subject.** Conventional Commits, in the imperative and lowercase after the colon, at most 72 characters with its type and scope, and with no id, number or slug in it. A pull request's title is a subject of the same form: its first commit's, or the one its series names ([Naming a layer](writing-a-series.md#naming-a-layer)).
- **Scope.** The name of what the commit changes, spelled as it is on disk and without its extension: `scratch_run`, `cloud_sync`, `opnsense-vm`, never a respelling of it. `projects`, `decisions` and `explorations` scope a doc of that directory; a topic doc takes the component it describes, or its directory under `docs/topics` when it describes none. A change with no single name has no scope.
- **Dates.** `GIT_AUTHOR_DATE` and `GIT_COMMITTER_DATE` come from `TZ=Etc/GMT-8 date +%Y-%m-%dT%H:%M:%S+0800`. A bare `date` prints UTC.
- **Trailer.** The message ends with one `Co-Authored-By: <model name> <noreply@anthropic.com>` line, naming the model that wrote the work, and no other trailer, apart from one that a check reads: [`Plan-Confirmed:`](../../projects/README.md) as a project starts building, and [`Editorial-Fix:`](../../decisions/README.md#compacting-accepted-records). A session link does not go in a commit message or a pull request's text.

A session makes the commit with [`deliver_series.commit`](writing-a-series.md#committing), which sets all of the above and refuses a message that breaks it:

```bash
# paste alone; it waits for the subject, then the model name
read -r -p 'subject: ' subject; read -r -p 'model name: ' model
```

```bash
cd tools
python3 -m deliver_series.commit --model "$model" --all -m "$subject"
```

Where it cannot run, the same commit by hand, with the same two values:

```bash
IFS='|' read -r name email <<<"$(git log --no-merges --format='%an|%ae' | grep -v '\[bot\]' | head -1)"
now=$(TZ=Etc/GMT-8 date +%Y-%m-%dT%H:%M:%S+0800)
GIT_AUTHOR_NAME="$name" GIT_AUTHOR_EMAIL="$email" GIT_COMMITTER_NAME=Claude GIT_COMMITTER_EMAIL=noreply@anthropic.com \
  GIT_AUTHOR_DATE="$now" GIT_COMMITTER_DATE="$now" git commit -m "$subject" -m "Co-Authored-By: $model <noreply@anthropic.com>"
```

## Not yet a convention

AppRole naming has six real instances: `controller`, `vault-bootstrap` and the four
`cd-agent-*` roles of [`openbao-cd-agent-approles.md`](../security/openbao/openbao-cd-agent-approles.md),
which are named for the category of work. That is not yet a rule for the next one. Check the
actual OpenBao docs for what exists today.
