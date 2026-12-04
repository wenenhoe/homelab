---
id: EXP-molecule-apt-install-time
title: "Which of the apt installs that Molecule scenarios repeat on every run belong in the molecule-dind image?"
type: exploration
status: open
summary: "Whether baking test-only packages, including systemd-resolved, into the shared Molecule image cuts scenario time without hiding what a scenario tests."
topic: repository-tooling
---

# Which of the apt installs that Molecule scenarios repeat on every run belong in the molecule-dind image?

Some scenarios spend a large share of their time in `apt`, and the shared image
already bakes Docker, `fuse-overlayfs` and `python3-requests` for that reason.
Whether more belongs there depends on what each package is for, and on whether
a package the image carries changes how every other scenario's container
behaves. Neither is settled by reading the scenarios.

## What bears on it

- The image strips `/var/lib/apt/lists`
  ([`Dockerfile`](../../docker/molecule-dind/Dockerfile)), so the first `apt`
  task of every scenario on it pays an index update as well as its install.
- Two kinds of install repeat:
  - **Packages the role under test installs** (`cd_agent`'s runtime packages,
    the hardening role's `unattended-upgrades`). They are what the scenario
    tests; baking them would leave the install untested, the reason the
    [`docker` scenario](../topics/testing/molecule-fixtures.md#pre-baked-dind-image)
    stays on the bare base image.
  - **Packages only the fixture needs.** `dnsutils` and `systemd-resolved` in
    `bind9`'s `prepare.yml`, shared by `bind9/default` and `bind9/secondary`;
    `python3-cryptography`, installed by `start_lldap_test_target.yaml` for the
    scenarios that start the lldap target.
- The CI timing run with `ansible.posix.profile_tasks`, every scenario run one
  at a time, puts `apt` installs at about 290 s of 7000 s of summed scenario
  time, 4%. The installs only a fixture needs (`dnsutils`, `systemd-resolved`,
  `rclone` and `gnupg2`, `python3-cryptography`) are about 90 s of that, 1.3%.
  The largest shares of one scenario are installs the role under test makes:
  `tailscale_node` 25 to 36%, `docker` 31%, `apt` 29%, `cd_agent` 19%. Of the
  fixture installs, `bind9/secondary` loses the most, 44 s of 303 s. Creating
  and removing each scenario's container took 1330 s, 19%, more than four times
  the `apt` total.
- In a hosted session the same installs cost more and unevenly. `apt-get update`
  on the image, which has no index, fetched 27.8 MB and took 4, 30 and 40 s in
  three fresh containers. The index is the largest single transfer, and every
  scenario container fetches it again.
- The unevenness is in single downloads, not in caching. The same 13.9 MB
  package fetched from `archive.ubuntu.com` took either about 1.3 s (8 to
  30 MB/s) or 12 to 26 s (0.5 to 1 MB/s): 7 of 30 fetches were slow, whichever of
  the archive's twelve addresses answered. A package fetched for the first time
  was no slower than a repeat, in eight rounds that fetched a new one each time.
  The same file from `azure.archive.ubuntu.com` took 0.4 to 0.7 s in all 30
  fetches. In six paired runs of a full `apt-get update` and the two `bind9`
  installs, the default sources took 11 to 51 s (median 37 s, three runs over
  40 s) and the Azure mirror 8 to 71 s (median 11 s, one run over 30 s).
- Three interleaved rounds of the two scenarios on the default sources and on
  the Azure mirror:

  | Scenario | Sources | Seconds | Install tasks (seconds) |
  | :--- | :--- | :--- | :--- |
  | `bind9/secondary` | default | 347, 327, 370 | 57, 48, 61 |
  | `bind9/secondary` | Azure mirror | 316, 294, 317 | 18, 17, 17 |
  | `cd_agent/default` | default | 254, 256, 266 | 37, 33, 43 |
  | `cd_agent/default` | Azure mirror | 273, 259, 268 | 54, 35, 61 |

  `bind9/secondary` gained 39 s on average, all of it in its two fixture
  installs, in every round. `cd_agent` did not: its package install took 19 to
  45 s on the mirror and 17 to 25 s on the default sources, and its
  `unattended-upgrades` install took 16 to 17 s on both. The mirror's
  `-updates` index was 3 hours older than the archive's when read; its
  `-security` and `-backports` were identical.
- `molecule_helpers`' `python3-cryptography` task installs nothing, since the
  image has the package; its 8 s in CI is the index update alone. Most role
  tasks that install (`tailscale_node`, `docker`, `apt`, `qemu_guest_agent`,
  `cd_agent`, `seaweedfs_bucket`) set `update_cache` as well.
- Scenarios run twice each in a hosted session, on the current image and on
  one with the index kept, interleaved:

  | Scenario | Image | Seconds | Install tasks (seconds) |
  | :--- | :--- | :--- | :--- |
  | `bind9/secondary` | current | 385, 316 | 73, 21 |
  | `bind9/secondary` | index kept | 325, 332 | 21, 22 |
  | `cd_agent/default` | current | 259, 288 | 31, 67 |
  | `cd_agent/default` | index kept | 262, 276 | 37, 53 |

  The same image varied by 30 to 70 s between runs, more than the images
  differ, and the slow runs are the ones whose install tasks hit a slow
  download (one run on the current image spent 53 s on `dnsutils` alone,
  against 12 s with the index). The table therefore says nothing about the
  index; each run drew its own stalls.
- The helpers `dind_storage_driver.yaml` and `install_docker_api_requests.yaml`
  set `update_cache` on packages the image already has, but only `docker`'s
  scenario runs them. They cost the prebuilt scenarios nothing.
- A change to the image reaches the scenarios in two steps: the weekly or
  on-push build publishes it, then the regex manager in
  [`renovate.json5`](../../.github/renovate.json5) moves the digest in every
  `molecule.yml`.

### `systemd-resolved` in the image: what a spike showed

The package was installed into a container started the way a scenario starts
it, then the container was restarted so the unit ran from boot.

- The package enables the unit but does not start it in the running container;
  after a restart it runs and listens on `127.0.0.53:53` and `127.0.0.54:53`.
- Name resolution does not change. `/etc/resolv.conf` stays the bind mount
  Docker provides (`resolvectl` reports the mode as `foreign`), and
  `nsswitch.conf` keeps `hosts: files dns`.
- `systemctl is-system-running` reports `degraded` with and without the
  package; the failed unit is `systemd-modules-load` in both.
- With the stub listener on, binding `0.0.0.0:53` fails for UDP and TCP with
  "Address already in use". With `DNSStubListener=no` it succeeds. Only
  `bind9`'s compose file publishes port 53 (`docker/bind9/compose.yaml.j2`), and
  the `bind9` role already turns the stub off before it deploys.
- Baking the stub off would remove what `bind9`'s scenario proves: the role's
  task that turns it off would find nothing to change.

### `bind9` on an image with `dnsutils` and `systemd-resolved` baked in

`bind9/default` and `bind9/secondary` were run unchanged, apart from the image,
on a local build of the current image plus the two packages (the scenarios'
`prepare.yml` still ran its install tasks, which then found nothing to do).
Both passed the full sequence, idempotence and verify included, and the role's
"Disable systemd-resolved DNS Stub Listener" task reported `changed` on the
first converge in each. So the role still has something to change when the
package is present. This answers the `bind9` role question and the `bind9` part
of option 2 only.

The full suite then ran on that image (`-j 4`, every role). 66 scenarios
passed and 9 failed. The six roles that failed were run again on the current
image, and every scenario that ran there failed the same way, so none failed
only with the package. The `docker` scenario, which stays on the bare base
image, passed. The causes, from the session that ran them:

- **No IPv6 in the session's kernel.** lldap binds `[::]` and exits with
  "Address family not supported by protocol", which the scenarios report as
  the `lldap-test` container being paused. This took out `lldap_bootstrap`,
  `tinyauth` and `tinyauth_ca_trust`; `backup_agent/docker_api_rules` and
  `tailscale_node/client_node` fail on the same missing IPv6 (haproxy cannot
  bind `:::2375`; `sysctl net.ipv6.conf.all.forwarding`). With lldap's
  `LLDAP_LDAP_HOST` and `LLDAP_HTTP_HOST` set to `0.0.0.0` for the run, the
  three lldap scenarios pass on both images.
- **DNS.** `tailscale_node/default` and `drift` download from
  `pkgs.tailscale.com`, which the scenario containers cannot resolve there.
- **Idempotence.** `backup_agent/default` (task "Deploy backup-agent") and
  `step_ca_cert/default` (the compose deploy of lldap and the restart it owes)
  fail the idempotence run on both images. The cause is not known; for
  `step_ca_cert` it may be the same lldap exit.

Six scenarios are therefore not shown to pass with the package. The
scenarios past a role's first failure, such as `backup_agent/varying_cron`,
ran on the baked image only because `-j` finishes what is already started; they
passed. A search of the other scenarios' playbooks, verify files and the shared
`molecule_helpers` role for port 53, `is-system-running`, listener or socket
inspection found none outside `bind9`.

## Options

1. **Bake `dnsutils` and `python3-cryptography`.** No effect on how a container
   behaves; removes two installs from the scenarios that use them. The cost is
   one more place to keep in step with the fixtures that need them.
2. **Bake `systemd-resolved` with its default configuration as well.** Removes
   the second install of `bind9`'s prepare. Every scenario container then runs the
   daemon and holds a listener on the loopback address of port 53, so a
   scenario that binds that port, or asserts on listeners or on the system
   state, can change outcome. The spike found no effect on resolution.
3. **Leave `systemd-resolved` in `bind9`'s prepare** and bake the others only.
   Keeps the image's behavior as it is; the `bind9` prepare stays the slowest.
4. **A second tag of `molecule-dind` for `bind9`** (`molecule-dind:bind9`),
   built from the shared one with `dnsutils` and `systemd-resolved` added.
   `bind9` is the only scenario that needs the resolver, and its two scenarios
   (`default` and `secondary`) would be the only users, so no other
   scenario's container changes. The stub listener stays on, so the role's task
   that turns it off still has something to change. The repository stays one:
   the Renovate rule already takes any tag and the provenance entry is keyed by
   the repository, so neither changes. What it adds is a Dockerfile target, a
   build step and a second reference in `ci.images.registry`, which models one
   reference for an image today, and a digest pin per tag in the scenarios that
   use it.
5. **Keep the apt index in the image.** Measured on a build with the index
   (44 MB on 2.1 GB): `apt-get update` fetched 74 kB in 1 to 2 s where it took
   4 to 40 s, so the first `apt` task of every scenario, and every role task
   that sets `update_cache`, skips the index transfer, and with it most of
   its chances of drawing a slow download. It changes no container's behavior
   and leaves the role's own install in place, so it reaches the installs
   options 1 to 4 cannot. Package downloads stay as they are. The index goes
   stale between weekly builds, but a task that sets `update_cache` fetches only
   the difference; a task without it that needs a package whose entry moved
   fails until something refreshes it.
6. **An apt cache for sessions.** A service to run; worth weighing only if
   the downloads still matter once options 5 and 7 are in place.
7. **Point the image's Ubuntu sources at `azure.archive.ubuntu.com`.** One edit
   to `/etc/apt/sources.list.d/ubuntu.sources` in the Dockerfile. Every
   `apt` task of every scenario then fetches from the mirror that showed no
   slow download in 30 fetches, the role installs included, without baking any
   package. No role or scenario reads or rewrites that file (the tailscale files
   are separate entries), so no role's logic changes. What changes is which
   server answers, and a mirror can lag the archive. Measured at scenario
   level it saved 39 s on `bind9/secondary` and nothing on `cd_agent`, and one of
   six paired `apt` runs stalled on the mirror too.

## Outcome

What each option became, and what was measured on the way.

- **Where the time goes.** In CI, `apt` installs are about 4% of summed scenario
  time and the installs only a fixture needs 1.3%; creating and removing each
  scenario's container is 19%, and most of that is the first scenario of each
  leg pulling the 2.1 GB image on a runner that has never had it (a median 26 s
  against 5.5 s for the scenarios after it). In a hosted session the cost is
  in single downloads, which either finish in about a second or stall for 12 to
  26 s: 7 of 30 fetches from `archive.ubuntu.com`, with no difference between a
  first fetch and a repeat.
- **Options 1 to 3, bake the fixture packages.** `python3-cryptography` is in
  the image already, so the lldap helper's task installed nothing and paid for
  the whole apt index with `update_cache`; the task is gone and the image's
  smoke test imports the library. `dnsutils` and `systemd-resolved` are not in
  the general image, since `systemd-resolved` runs in every container that has
  it. Nothing else a fixture installs is worth baking: `rclone` and `gnupg2`
  are one scenario and about 15 s, and `rclone` in the image would let
  `cd_agent`'s check for its own downloaded one pass without it.
- **Option 4, a second tag.** Done: `molecule-dind:bind9` carries the two
  packages with the stub listener on, the general image is
  `molecule-dind:general`, scenarios pin the tag they need and `latest` is no
  longer published. The `bind9` scenarios pass the full sequence on it, and the
  role's stub-listener task reports `changed` on the first converge.
- **Option 5, keep the apt index in the image.** Not taken. `apt-get update`
  fell from 4 to 40 s to 1 to 2 s, but scenario runs on it differed from runs on
  the current image by less than runs of one image differ from each other, and
  it adds 44 MB to an image whose cold pull is already a cost.
- **Option 6, an apt cache for sessions.** Done, as a Squid container in
  intercept mode and one `iptables` redirect that `cloud_session.prepare` sets
  up, so no image or scenario changes. A repeat `apt-get update` takes about
  2.3 s and the two `bind9` installs 4.5 s; `cd_agent`'s package install went
  from 38 s cold to 13 s warm. Only the Ubuntu archive is stored: HTTPS
  downloads, such as Docker's and Tailscale's apt repositories, are not seen.
- **Option 7, a different mirror.** Not taken. `azure.archive.ubuntu.com` had no
  slow download in 30 fetches, but at scenario level it saved 39 s on
  `bind9/secondary` and nothing on `cd_agent`, one of six paired `apt` runs
  stalled on it too, and its `-updates` index was 3 hours behind the archive's.
- **The six scenarios the session could not run on a baked image** are not
  needed: the choice that depended on them, baking `systemd-resolved` into
  every container, was not taken.
- **What is left, and not this question.** The base image is 1.64 GB of the
  2.1 GB: about 470 MB is `pip install ansible` and about 330 MB a C toolchain.
  Molecule's Docker driver connects to an instance with
  `community.docker.docker` and runs the controller's Ansible, so an instance
  needs `python3` and not Ansible, and nothing in the roles or scenarios runs
  Ansible inside one. A smaller base would shorten each leg's cold pull; the
  layers of the current base cannot be removed from our Dockerfile, so it means
  building from `ubuntu:26.04`.
