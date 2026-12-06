---
id: PROJ-challenge-resolver-rule
title: "Challenge resolver rule"
type: project
status: building
blocked: false
summary: "Admit plain DNS from the app hosts to the two public resolvers Caddy's DNS-01 challenge asks, above the gateway's direct-DNS deny, with the resolver list defined once for the Caddyfile and the rule."
decision: ADR-0127/0
allowed_paths:
  - ansible/roles/opnsense_gateway/**
  - ansible/roles/caddy/templates/Caddyfile.j2
  - ansible/roles/caddy/meta/argument_specs.yml
  - ansible/inventory/group_vars/all/main.yaml
  - ansible/tests/test_opnsense_policy.py
  - tools/tests/ci/gates/test_caddyfile_template.py
  - docs/topics/infra/tofu/opnsense-gateway.md
  - docs/topics/services/caddy.md
---

# Challenge resolver rule

Puts [ADR 0127 (DNS-01 challenge lookups)](../decisions/0127-public-dns-lookups-for-certificate-challenges/revision-000.md)
into practice. The resolver list has to exist before the gateway play can read it, and the two halves revert apart,
so they are two stages.

## Scope

- One variable, `caddy_dns_resolvers`, that the Caddyfile's `resolvers` line reads in place of the literal list.
- In the gateway play, an alias of the app hosts' addresses (the inventory's `app_hosts`), an alias of the resolvers, and one
  pass rule per Internet zone that holds an app host, at sequence 120, with its rule name, argument spec, tests and the
  removal's list of rules it keeps.
- The topic docs that describe both: [`caddy.md`](../topics/services/caddy.md) and
  [`opnsense-gateway.md`](../topics/infra/tofu/opnsense-gateway.md).

Not in: the direct-DNS deny and its sequence, port 853, the flow list of the boundary checks (see Open items), and the DNS provider.

## Decision

Implements [ADR 0127](../decisions/0127-public-dns-lookups-for-certificate-challenges/revision-000.md), `approved`, so this project is `building`.

## Execution plan

Update at the start and end of each PR that works a stage.

| # | Stage | Status | Exit condition |
| :-: | :--- | :--- | :--- |
| 1 | One variable for the resolver list, read by the Caddyfile | In progress | `Caddyfile.j2` renders its `resolvers` line from `caddy_dns_resolvers` and no literal address, a test renders it with other addresses, and `caddy.md` names the variable |
| 2 | The pass rule for the challenge resolvers in the gateway play | Not started | The play writes the two aliases and, for each Internet zone that holds an app host, the pass rule at sequence 120 between the zone service rules and the direct-DNS deny; the removal keeps it; the policy tests fail when the sequence, the port, the source or the destination changes; `opnsense-gateway.md` describes it |

## Acceptance criteria

- [ ] Only the app hosts' addresses are admitted, only to the resolvers Caddy is configured with, and only on port 53; port 853 and every other destination stay denied.
- [ ] The resolvers the rule admits and the resolvers Caddy asks are one variable.
- [ ] The rule is written by the play: `ansible-playbook playbooks/opnsense.yaml --check --diff` reports it as a change before the run and nothing after, and the hand-made rule that covered the security host is removed from the gateway.
- [ ] A wildcard challenge on an app host completes, shown by the certificate Caddy obtains and by `caddy_cert_expiry`.
- [ ] The resulting behavior is described in `opnsense-gateway.md` and `caddy.md`.

## Agent handoff

- **Allowed to change:** `allowed_paths` in the frontmatter, enforced.
- **Must not change:** the direct-DNS deny, its sequence and the other rule families' sequences; the flow list of the boundary checks.
- **Relevant files and interfaces:** `ansible/roles/opnsense_gateway/tasks/policy.yaml`, `ansible/roles/opnsense_gateway/defaults/main.yaml`, `ansible/roles/caddy/templates/Caddyfile.j2`, `ansible/inventory/group_vars/all/main.yaml`.
- **Required checks:** `pytest` over `ansible/tests/test_opnsense_policy.py` and `tools/tests/ci/gates/test_caddyfile_template.py`, and `pre-commit run --all-files`.

## Risks

- The play now reads the app hosts' addresses from the generated `tofu-hosts.yaml` and stops without it, so a run on a machine that has not generated it (a scratch run, for one) fails at the first task of the policy until it does.

## Open items

- ADR 0127's Validation says the canaries keep showing that an outside resolver is refused. The flow list holds no such flow: a deny needs a control to the same destination, port and kind, and no canary can pass one ([`network-boundary-checks.md`](../topics/infra/network-boundary-checks.md#tags)). The ADR or the flow list has to give that check a form before the project closes.
- Applying the play to the gateway and the certificate that follows are operations, and the acceptance criteria above wait on them.

## Closing checklist

Before deleting this doc, work through the [closing checklist](README.md#closing-checklist). It is the only copy.
