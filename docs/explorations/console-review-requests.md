---
id: EXP-console-review-requests
title: "How could an automated review of a pull request be requested and followed from the landing console, and by what credential?"
type: exploration
status: open
summary: "Whether the request, status and sync of a pull request's review can be offered from the landing console without a standing credential for the repository the review runs from, and where the code would sit."
topic: deployment-platform
related: [ADR-0061, ADR-0114]
---

# How could an automated review of a pull request be requested and followed from the landing console, and by what credential?

A review of a pull request is requested by hand from a checkout of the repository the review runs from, under
the maintainer's own `gh` login ([ADR 0061](../decisions/0061-automated-code-review.md)). The landing console of
[ADR 0114](../decisions/0114-remote-series-landing.md) pushes one pull request per layer, which is where a
review would be asked for, away from the laptop. Whether the console can offer the request and its progress,
and what credential that takes, is not decided.

## What bears on it

- **What the commands touch.** Requesting a review reads and dispatches workflow runs and lists, comments on and
  closes Issues on the repository the review runs from. On this repository they only read the pull request, its
  check runs and its branch rules. A token for the other repository therefore needs Actions and Issues
  permissions as well as metadata.
- **The limits are the workflow's.** The workflow enforces its per-pull-request, daily, weekly and cooldown caps
  again when it runs, so a holder of the dispatch permission cannot exceed them. Each dispatch still spends the
  shared allowance.
- **Who can dispatch is the control.** ADR 0061 has only the maintainer ask. A standing token on a service is
  arguably another holder, and a user token the maintainer authorizes for a session acts as the maintainer.
- **The review text is derived from untrusted text.** A console would render output about a pull request on a
  host that handles untrusted content, so it has to be escaped and cut.
- **The console's host holds no credential for the review repository**, and this repository can reference
  nothing from it. The operator host reads this repository anonymously and holds no read credential for the
  other.
- **The review is advisory.** Nothing blocks a merge on it, so a series need not wait on one.
- **Not examined.** The least permission set that request, status and sync need, whether a GitHub App user
  token with Actions write can dispatch the workflow and record the maintainer as the actor, and how a
  hash-checked archive of the module could reach the console's host without that host reading the review
  repository.

## Options

- **A. Keep the commands on the laptop.** Nothing reaches the phone, and a forgotten request stays forgotten.
- **B. Link out from the console.** It shows the pull request number and head SHA with copy buttons and a link to
  the workflow's form. The host holds no credential and no code from the review repository. The cost is typing
  two inputs on a phone and no status in the console.
- **C. A panel using a second GitHub App's user token.** The token comes from device flow for the length of a
  series, is held in memory and revoked with the series, and is limited to Actions and Issues of the review
  repository. It gives the request button and the review's progress inside the landing flow. It costs a second
  App, a path for the module to reach the host, and review text rendered on the exposed host.
- **D. A panel with a standing fine-grained token in its own worker.** No new sign-in, and a standing credential
  on an exposed host that can spend the allowance. Rejected unless C proves impractical.
- **E. A read-only panel.** A standing read token shows progress and nothing else, and still puts review text
  and a standing credential on the host.

## Leaning

B first, since it holds nothing, and C if the console exists and the manual step proves to be the one skipped.
What would change it: a permission set for C wider than Actions and Issues, or no way to carry the module to the
host.
