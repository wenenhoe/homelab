---
id: EXP-unverified-image-containment
title: "How far should a container be contained at runtime when nothing ties its image to its publisher?"
type: exploration
status: open
summary: "Whether images the provenance check cannot verify should run under limits beyond the hardening baseline, on their network reach, secrets, mounts or host access, and how each limit would be enforced."
topic: security-hardening
related: [ADR-0107, ADR-0108, ADR-0116]
---

# How far should a container be contained at runtime when nothing ties its image to its publisher?

The [provenance check](../topics/engineering/ci/image-provenance-check.md) shows that a pinned
digest is one its publisher signed or attested, where the publisher offers a statement. For the
rest, what stands between an image and the lab is how the container runs. The question is whether
those images should run under limits the verified ones do not, and which limits are worth their
cost. It cannot be answered until what each one needs to reach, and is given, has been listed.

The scope is what runs on a host: the compose services and the helper containers that roles,
units and operator scripts start. CI and test images are left out.

## What bears on it

- **The list exists.** The unsigned entries of [`registry.py`](../../tools/ci/provenance/registry.py)
  are it, so a limit keyed on them cannot drift from the check.
- **The baseline is the same for every image.** Compose services and `docker_container` tasks drop
  all capabilities and set `no-new-privileges`, each widening listed and reasoned in a check
  ([`container-hardening.md`](../topics/deploy/container-hardening.md)). Those checks do not read the
  `docker run` lines in unit and script templates.
- **Networks.** No compose file sets `internal: true`. Most apps join `caddy-proxy`, the one network
  they share with Caddy and each other.
- **Some containers hold more than their own data.** `docker-socket-proxy` mounts the Docker socket,
  with rules that narrow what its clients may ask ([ADR 0004](../decisions/0004-docker-api-access.md))
  and nothing that limits the proxy image itself. `docker-volume-backup` mounts every backed-up
  volume read-only and is given an `.env` of its own. `rclone`, started by `docker run`, is given cloud
  or storage credentials by the relay, the freshness check and the secrets store's snapshot scripts.
  `beszel-agent` runs on the host network.
- **Some helpers are already contained.** The compose role's seed container runs with no network and a
  read-only root filesystem, which is the shape for a job that needs neither.
- **Renovate's three-day delay is partial.** It holds a new tag or digest where the registry gives a
  release time, and security-alert updates skip it ([`renovate.json5`](../../.github/renovate.json5)).
- **A forward proxy exists for other zones.** [ADR 0116](../decisions/0116-egress-for-default-deny-zones.md)
  gives default-deny zones an allowlist proxy; the application hosts' VLAN is not one of them.
- **A limit that blocks something the app needs shows as an outage**, so each costs a test of the
  app under it.
- **Not examined.** For each unverified image: whether it needs the Internet, which lab addresses it
  needs, which secrets and volumes it is given beyond what it reads, and whether it can run as a
  non-root user with a read-only root filesystem. The service records answer parts and leave others
  `Unknown`.

## Options

- **Nothing beyond the baseline.** No new cost, and the exposure of an unverified image stays what the
  baseline leaves.
- **An internal network for an app that needs no outbound.** `internal: true` gives a container no
  route out, and the compose check could require it or a reasoned exception. It is a redesign of the
  shared network, since Caddy has to join each internal network, and it does not apply to host
  networking or to a container started by `docker run`.
- **A host firewall rule for the containers' network.** It allows the Internet and the named lab
  addresses and refuses the rest of the lab. It works inside one VLAN and needs no redesign, but a
  container can still send anything to the Internet.
- **An egress allow-list.** A forward proxy or host rule limits an app to the hosts it names. It costs
  one list per app and does not fit an app whose destinations cannot be listed.
- **Less to take.** Only the secrets and volumes the image uses, a read-only root filesystem and a
  non-root user where the image allows, required for the unverified images.
- **Replace or build what holds the most.** For the containers that hold the socket, every volume or the
  cloud credentials, a verified alternative or an image built and attested in this repository.

## Leaning

The containers that hold the socket, the backed-up volumes or the cloud credentials first and one at a
time, since a network rule helps them least. For the rest, an internal network or a reasoned exception
as a standing check, once the redesign and a live test show it holds. Allow-lists and rebuilds go only
where the listing shows the need. What would change it: most unverified apps turn out to need outbound
reach, which makes the host firewall rule the broader control.
