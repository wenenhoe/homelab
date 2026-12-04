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
- In one measured run the slowest single tasks were `cd_agent`'s own package
  install (about 530 s of a 630 s converge) and `bind9`'s prepare (`systemd-resolved`
  about 127 s, `dnsutils` about 60 s), through an environment whose package
  traffic is proxied. Installing `systemd-resolved` again in a fresh container
  later took well under a minute including the index update, so part of that is
  network variance. The CI timing run records per-scenario
  totals only, so how much of CI's time is `apt` is not known.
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
   the largest `bind9` prepare task. Every scenario container then runs the
   daemon and holds a listener on the loopback address of port 53, so a
   scenario that binds that port, or asserts on listeners or on the system
   state, can change outcome. The spike found no effect on resolution.
3. **Leave `systemd-resolved` in `bind9`'s prepare** and bake the others only.
   Keeps the image's behavior as it is; the `bind9` prepare stays the slowest.
4. **A separate image for `bind9`**, built from the shared one with
   `dnsutils` and `systemd-resolved` added. `bind9` is the only scenario that
   needs the resolver, and its two scenarios (`default` and `secondary`) would
   be the image's only users, so no other scenario's container changes. The
   stub listener stays on, so the role's task that turns it off still has
   something to change. The cost is a second image to keep: its own build
   workflow and smoke test, a digest pin and a Renovate rule for it, and an
   entry in the provenance check, all of which the shared image has today.
5. **Keep the apt index in the image** so the first `apt` task skips the
   update. Costs image size, and the index goes stale between weekly builds: a
   package whose entry moved fails to download until the task refreshes it.
6. **An apt cache or mirror for CI.** The only option that speeds the installs
   a role under test makes. It is a service to run, and worth weighing only if
   the per-task CI timings show `apt` dominating.

## What has to be checked first

- **Where CI's time goes.** One `molecule-timings` run with
  `ansible.posix.profile_tasks` enabled gives per-task numbers for CI. If `apt`
  is a small share there, options 1 to 5 are not worth an image change.
- **The six scenarios the session could not run.** Run
  `backup_agent` (`default`, `docker_api_rules`), `step_ca_cert/default` and
  `tailscale_node` (`default`, `drift`, `client_node`) where the network and
  IPv6 work (CI), on the baked image and the current one, before option 2 is
  chosen.
- **Whether option 4 is worth its upkeep.** Count what a second image adds to
  the build, the smoke test, the digest rules and the provenance check, against
  the roughly three minutes `bind9`'s prepare spends on installs in the
  measured run, once the CI profile says what that is in CI.

## Leaning

Option 1, if the CI profile shows an `apt` share worth removing. Option 2 on
top of it only if the full-suite comparison passes without overrides; a
scenario that fails under it moves the question to option 3, or to option 4 if
the saving on `bind9` still justifies a second image.
