---
id: EXP-security-event-pipeline
title: "How should the lab collect security events and alert on them?"
type: exploration
status: open
summary: "Whether the single-purpose alerting scripts give way to one event pipeline, what feeds it, and where it runs."
topic: security-hardening
related: [ADR-0026, ADR-0035, ADR-0047, ADR-0049, ADR-0071]
---

# How should the lab collect security events and alert on them?

Alerting today is narrow code written where it was needed: the watcher that alerts on reads
of a high-value secret ([ADR 0026 (High-value secret read alerts)](../decisions/0026-high-value-secret-read-alerts.md)),
the credential-expiry check's Telegram call, the `telegram_notify` and `telegram_topic_pins`
roles and `uptime_kuma_push`. No SIEM or audit-log tooling exists in the repository. The
question is whether a general event pipeline should take over some or all of that, what
it would read, and where it would run.

## What bears on it

- **The pattern is real.** Several pieces of alerting code have the same shape and do not
  generalise. Whether that justifies a new service, or only a shared helper, is the first
  thing to settle: the real question is what should feed a pipeline, not whether everything
  moves to it.
- **The leading candidate is Wazuh.** Its documented minimum for one node holding manager,
  indexer and dashboard is 4 cores, 8 GB of RAM and 50 GB of disk. Its Docker images were
  documented for AMD64 only until recently, and ARM64 appears from the 5.0 beta docs.
- **Where it could run.**
  - *The off-site Ampere A1 allowance.* Oracle's Always Free allowance for it was reduced in
    2026 to 2 OCPU and 12 GB, so it clears the RAM floor and meets half the cores. The host
    would not share the box with the monitoring stack, which
    [ADR 0049 (Site-loss monitoring)](../decisions/0049-site-loss-monitoring.md) plans to
    place on a GCP e2-micro instead. The pipeline has no need to survive a site outage, so
    this is a preference for not adding an always-on service to the one machine the lab
    depends on, not a requirement for site independence.
  - *A VM on the Proxmox node.* A 4 vCPU, 8 GB, 50 GB VM fits the headroom that
    [ADR 0035 (Container orchestration)](../decisions/0035-container-orchestration.md)
    accounts for, on x86 with no ARM64 question. It oversubscribes the node's six physical
    cores and puts another always-on service on the same consumer hardware.
- **Credentials for an off-site host.** [ADR 0047 (First-credential bootstrap)](../decisions/0047-first-credential-bootstrap.md)
  gives such a host no OpenBao identity and pushes only the secrets it needs. Its hardening
  pass is a separate gate that has to exist before a production credential reaches it.
- **Shipping the secret store's audit log.** [ADR 0026](../decisions/0026-high-value-secret-read-alerts.md)
  keeps that log on its host because no service ships logs anywhere. Every operation's path,
  policy name, entity and timestamp is plaintext in it and values are hashed, so the plaintext
  side is a map of which credentials exist and who reads them. A pipeline that ingests it
  ends that containment, wherever the pipeline runs.
- **What a rule would have to match.** The present watcher's check is narrow, low-volume and
  high-signal. Whether the same detection written as a generic rule is as reliable is not
  known.
- **An outage of the collector.** The watcher's heartbeat says it stopped but not that
  what happened meanwhile is still recoverable. Whatever collects next should either keep
  and replay events across an outage of realistic length, or alert when a gap is longer than
  can be recovered, so a loss is visible.
- **Not examined.** Whether 2 OCPU runs the pipeline for this lab's host count and log
  volume, whether its images run on ARM64, and whether a single e2-micro carries what
  [ADR 0049](../decisions/0049-site-loss-monitoring.md) puts there, which this plan
  depends on. Host package scanning, which
  [ADR 0071 (Image vulnerability assessment)](../decisions/0071-image-vulnerability-assessment.md)
  leaves out, might fall to it.

## Options

- **No pipeline; a shared alerting helper.** The existing scripts keep their narrow checks and
  call one notification path. Cheapest, and it leaves host and log telemetry uncovered.
- **Wazuh on the off-site Ampere host.** Keeps the node unloaded and ARM64 and 2 OCPU
  adequacy unverified. Costs a hardening pass for the host and a decision on the audit log.
- **Wazuh in a VM on the node.** Clears the documented minimum with no guesswork. Costs
  CPU oversubscription and a new service on the node.
- **A lighter collector than Wazuh.** Smaller footprint, with less out of the box.
  Not evaluated.

## Leaning

First decide what should feed a pipeline, starting with the one narrow watcher and the
host logs. Settle whether the audit log may leave its host before any placement is chosen,
and spike the pipeline on a 2 OCPU Ampere instance only after that and the hardening gate.
What would change it: the spike showing 2 OCPU cannot run the stack for the real host count,
which moves the choice to a VM on the node.
