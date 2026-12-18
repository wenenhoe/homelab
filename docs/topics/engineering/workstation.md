# Maintainer Workstation

The maintainer's laptop is the workstation: a WSL2 instance on Windows where the repo's checks run before a change is reviewed. A change lands from a VM built for the run ([`landing-from-a-vm.md`](landing-from-a-vm.md)), not from the laptop. What the laptop may hold, and what it may not, is decided in [ADR 0056 (Workstation credentials)](../../decisions/0056-credentials-held-by-the-maintainer-workstation/revision-000.md). The laptop is not provisioned or converged from this repository, so this page records what it needs and how to check that it works. The Python environment and the git hooks are set up as on the controller ([`controller-setup.md`](../deploy/controller-setup.md)), and only what differs is here.

## What it needs

- WSL2 with an Ubuntu distribution and systemd on (`systemd=true` under `[boot]` in `/etc/wsl.conf`), which Docker Engine's service needs.
- A memory cap for the WSL2 virtual machine, set in `.wslconfig` in the Windows user profile. A 16 GB laptop runs with half of it:

  ```ini
  [wsl2]
  memory=8GB
  swap=2GB

  [experimental]
  autoMemoryReclaim=gradual
  ```

  `wsl --shutdown` applies a change. A Molecule scenario that exhausts the cap is a reason to raise it or to run that scenario elsewhere, not to remove it.
- Docker Engine inside WSL2, installed from Docker's apt repository by the method in [Docker's install guide for Ubuntu](https://docs.docker.com/engine/install/ubuntu/), with the maintainer's account in the `docker` group. Docker Desktop is not used. The three `-docker` hooks and every Molecule scenario need a daemon. Membership of `docker` is root inside WSL2, which is no boundary from Windows, so WSL2 follows the same rules as the laptop.
- [`uv`](https://docs.astral.sh/uv/getting-started/installation/), installed inside WSL2.
- [Google Chrome](https://www.google.com/chrome/), the Linux `.deb`, installed inside WSL2. The [doc site](../documentation/doc-site.md#building-the-site) draws its diagrams and checks its layout in it.
- A clone of the repository in the WSL2 home directory, not under `/mnt/c`.

To check the setup, in WSL2:

```bash
systemctl is-system-running; systemctl is-active docker
docker run --rm hello-world
free -h; uv --version; google-chrome --version
```

## Running the checks

From the clone, once `uv sync` has created the environment:

Every hook and the unit tests, from the repository root:

```bash
uv run pre-commit run --all-files
uv run pytest ansible/tests/ tools/tests/ -n auto --dist worksteal
```

One role's Molecule scenarios, from the repository root:

```bash
role=apt
cd "ansible/roles/$role" && uv run molecule test
```

The checks need no credential: CI runs the same ones on hosted runners with no secrets. The `generate-doc-indexes` hook writes the generated views, which git ignores and no commit holds ([`pre-commit.md`](pre-commit.md)).

## What it must not hold

The laptop holds the coding-agent host key and a hardware-backed key to the operator host. It holds no GitHub push credential and no `gh` login, and no other infrastructure credential: no shared SSH key, no OpenBao credential, no Tofu credential, no backup GPG key and no cached `main-domain`. Anything that needs one runs on the operator host.

Software that handles untrusted content with local tool access, such as a desktop assistant with file or tool access, does not run on the laptop, in Windows or in WSL2.

## Auditing the laptop

[`tools/workstation_audit`](../../../tools/workstation_audit) walks the Windows profile and the WSL2 home and lists every credential-shaped path, then lists the desktop assistants with local tool access that are installed in Windows or in WSL2. It is a script the maintainer runs, not a check that holds between runs: the laptop is not converged from the repo, so nothing enforces the rule until the next run. It uses only the standard library and runs in WSL2, which reaches the Windows profile through `/mnt/c`, with `cmd.exe` and `wslpath` finding where it is and `reg.exe` and `powershell.exe` listing what is installed.

Run it from the clone in WSL2:

```bash
# WSL2, from the repository root: paste alone; it runs the audit
(cd tools && python3 -m workstation_audit)
```

The one file the laptop may hold besides the operator-host key handles is the coding-agent host key, once the laptop has one. The repo does not fix where it lives, so the person running the audit names it, as a path relative to the profile or the home:

```bash
# WSL2, from the repository root: paste alone; it waits for the path, then runs the audit
read -r -p 'coding-agent host key: ' agent_key && (cd tools && python3 -m workstation_audit --coding-agent-key "$agent_key"); unset agent_key
```

The exit status is 0 when nothing is beyond the allowed keys and no assistant is found, 1 when something is, and 2 when the audit could not look: no Windows profile was found (`--windows-profile` names it), a tree held no files, or a list of installed software could not be read. A tree with no files, or a list that failed, is never a pass.

| Shape | Looked for | Kind |
| :--- | :--- | :--- |
| SSH private keys | `id_rsa`, `id_dsa`, `id_ecdsa`, `id_ed25519` and their `_sk` forms; any file in a `.ssh` directory, or with a `.pem`, `.key`, `.ppk` or `.asc` suffix, that starts with a private key header; the shared key `proxmox_vm_servers` | `ssh-private-key`, `private-key`, `shared-ssh-key` |
| The backup GPG key | a PGP private key block; `private-keys-v1.d/` and `secring.gpg` | `gpg-private-key` |
| The file cache | `main-domain`, `openbao-controller-role-id`, `openbao-controller-secret-id` | `file-cache`, `openbao-approle` |
| OpenBao tokens | `.vault-token`, `.bao-token`, `.openbao-token` | `openbao-token` |
| Tofu and Proxmox | `*.tfvars`, `*.tfvars.json`, `state-backend.env`, `credentials.tfrc.json`, `*.tfstate` | `tofu-credential`, `tofu-state` |
| Other stores | `.aws/credentials`, `.kube/config`, `rclone.conf`, `application_default_credentials.json`, `.p12` and `.pfx` files | `cloud-credential`, `key-store` |
| A stored push credential or `gh` login | `.git-credentials`, `.netrc`, a token in `gh/hosts.yml` | `git-credential`, `github-token` |

A public key (`.pub`) is not a credential. The paths the laptop may hold are exactly these, and there is no allowance for a push credential or a `gh` token: naming one is a usage error, and each must exist as a regular file, not a link:

| Allowed | Path | Held as |
| :--- | :--- | :--- |
| The operator-host key handles | `.ssh/operator_a`, `.ssh/operator_b` | An OpenSSH file whose key type is `sk-…`: the handle of a hardware-backed key. A software key under one of these names fails |
| The coding-agent host key, once the laptop holds one | `--coding-agent-key` | Named when the audit is run |

A Windows path matches in any case, a WSL2 path does not. The audit does not look inside installed packages, Ansible collections, tool caches or git object stores, which carry other projects' test keys. It judges a file by its name, its place and the first bytes of its content. A directory it cannot list is printed as a note and not counted as clean.

### Assistants

[`assistants.py`](../../../tools/workstation_audit/assistants.py) is the repo's list of what counts as a desktop assistant with local tool access, kept as data: each entry names a product and every trace the audit can match. A trace is an installed program (the registry's display name, or a Store package name) or a directory under the profile in Windows, and a Debian package, a command or a directory under the home in WSL2. A name pattern matches the whole name, in any case, so `Claude` does not match `Claudette Notes`. Any entry found fails the audit, whether the product is installed or has only left its directory behind.

The list holds the desktop assistants (Claude Desktop, ChatGPT Desktop) and the editors and command-line agents that give a model the same reach: Claude Code, Codex, Gemini CLI, Cursor, Windsurf and Goose. A product that gives a model file or tool access is added as an entry, with a test that finds it, in the change that decides it counts.

The audit reads the installed programs from the three `Uninstall` registry keys, which hold per-machine and per-user installs, and the Store packages with `Get-AppxPackage`. A command that fails stops the audit with status 2: a list that is short because its probe broke is never read as clean. An entry also names the directory where its product keeps its files.
