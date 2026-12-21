---
id: EXP-monitor-liveness-receiver
title: "Which independent receiver confirms that the monitors themselves are still running?"
type: exploration
status: open
summary: "Whether a probe from another host, a heartbeat the monitors push out, mutual watching between Gatus and the Beszel hub, or an accepted gap should cover a monitor that stops, and which of those survives losing the monitoring host."
topic: monitoring-alerting
related: [ADR-0042, ADR-0049, ADR-0072]
---

# The question

Every alert the lab has comes from Gatus or the Beszel hub, so a stopped monitor
raises none. The service records leave open what notices either one stopping, and
a job heartbeat cannot answer it: a heartbeat is a push that Gatus waits for, and
a dead Gatus waits for nothing. Which receiver, outside both monitors, should
confirm they are alive, and does it have to survive the loss of the host they
run on?

## What bears on it

- **What exists.** Gatus's endpoints are job heartbeats, and its one regular
  endpoint probes its own `/health` and raises no alert, only because Gatus needs
  at least one ([`gatus.md`](../topics/records/gatus.md#observability)). The hub is the notifier
  for the host and container topic, so a failure that stops it raises no alert from
  there ([`beszel-hub.md`](../topics/records/beszel-hub.md#observability)). Beszel reports the
  container's state, but it reports it to the hub.
- **Timing.** A dead job is noticed between one and two intervals after its last
  push ([ADR 0072](../decisions/0072-job-heartbeats.md)), and a restarted Gatus
  waits one interval before its first check, so a receiver's interval sets how long a
  stopped monitor goes unnoticed.
- **Where the monitors are going.** [`monitoring-host-isolation.md`](../projects/monitoring-host-isolation.md)
  moves both onto a host of their own, which makes a process stopping and the host
  being lost two separate causes. [ADR 0049](../decisions/0049-site-loss-monitoring.md)
  (`working`) relocates monitoring off site and ends with a heartbeat that reaches
  Telegram when the homelab is unreachable; whether that heartbeat also covers a stopped
  monitor is not said.
- **Not examined.** What the off-site host can reach of the monitors' health
  endpoints, and whether the Telegram bot token a second sender needs can be a
  separate one from the first.

## Options

- **The off-site host probes the monitors.** It pulls each monitor's health
  endpoint over the existing tailnet route and alerts on a failure. It covers a
  stopped process and a lost host and site with one mechanism. It waits on the
  off-site host existing, and the host then holds a route to two services.
- **The monitors push a heartbeat out.** Each sends a periodic push to a receiver
  elsewhere, which alerts when the push stops. It needs no route into the lab. The
  receiver is either the off-site host or a hosted service, and a hosted one is a
  third party that learns the lab's monitoring is alive.
- **Gatus and the hub watch each other.** Beszel alerts on the Gatus container and
  a Gatus endpoint watches the hub. It is cheap and needs no new host, but both run
  on the same host, so it covers a stopped process and not a lost host, and each
  alert still travels through the monitor that failed.
- **Accept the gap.** The maintainer notices when something that depends on an
  alert fails. It costs nothing, and a monitor can be down for as long as nothing
  else goes wrong.

## Leaning

The first option once the off-site host exists, because one probe covers both
causes. Until then the third covers a stopped process cheaply. What would change
it: the off-site host's route turns out to need more reach than two health
endpoints, or a push receiver is found that holds nothing about the lab.
