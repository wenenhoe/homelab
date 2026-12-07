---
id: ADR-0080
revision: 1
type: adr
title: Approved decisions that rest on unfinished ones
short: Reliance on working decisions
solution: A revision is approved or accepted only when every lineage it relies on has an accepted revision, a reliance added on any other target fails the check, and the reliances that already stand stay warnings until they settle
summary: How an approved decision's dependence on another decision is recorded, and why a decision may not be approved on a boundary that is not yet built.
topic: documentation-process
status: approved
supersedes: 0
related: [ADR-0037, ADR-0058]
---

# Relying only on accepted decisions

## Context

Revision 0 recorded a reliance as `relies_on:` and warned when the target was not settled enough. It let an `approved` revision rest on a target that was `approved` as well, and it left every new reliance a warning until the backlog cleared. Two things followed.

- **New reliances went on joining the backlog.** Nothing stopped a revision being approved on a `working` lineage, so the list of warnings was a list to settle that could also grow.
- **Approved on approved formed loops.** [ADR 0053 (Coding-agent network reach)](../0053-network-reach-of-the-coding-agent-host/revision-000.md) relies on [ADR 0116 (Egress for default-deny zones)](../0116-internet-egress-for-hosts-in-default-deny-zones/revision-000.md), which relies on [ADR 0089 (OPNsense configuration)](../0089-how-the-opnsense-gateway-is-configured/revision-000.md), which relies on ADR 0053. Each is `approved`, so each is met under revision 0, and none of the four lineages of that family has an `accepted` revision. [ADR 0058 (Operator work host)](../0058-where-operator-work-runs/revision-000.md) is `working` and has three `approved` revisions resting on it.

Ten reliances stand today on a target with no `accepted` revision: eight of them on `approved` or `working` targets from `approved` revisions, and two from `accepted` revisions on an `approved` target, which revision 0 already counted as unmet. Two `working` revisions declare reliance on ADR 0116, which is not accepted either.

An `approved` revision authorizes a project to build. Authorizing it on a boundary that another decision may still change is what the reliance was declared to expose, and a check that only warns lets it be done again.

## Decision

Everything in revision 0 stands except where this revision says otherwise.

**A revision rests only on accepted decisions.** An `approved` or `accepted` revision with a `relies_on:` entry needs every target lineage to have an `accepted` revision. This replaces revision 0's rule that an `approved` revision needs a target that is `approved` or `accepted`. A `working` revision may declare any reliance and is not checked, as before, but it cannot become `approved` until every target has an `accepted` revision.

**A reliance added on any other target fails.** The drift check compares with the base branch. An entry is identified by its revision and its target lineage, and its reason is not part of that, so correcting a reason does not make it new. An entry is new unless the same entry was already in a revision that was `approved` or `accepted` on the base. A new entry whose target has no `accepted` revision fails the change, naming the reliant revision, the target, the target's state and the reason. A revision that becomes `approved` in a change has its entries judged as new.

**The reliances that already stand stay warnings.** Those that were in an `approved` or `accepted` revision on the base are printed as warnings, as revision 0 prints them, until their targets have an `accepted` revision. The change that clears the last of them switches CI to `--strict`, which applies the rule above to every entry and ends the exemption.

**A cycle settles as one lineage, or one entry goes.** Reliances in a loop cannot all be met, since each waits on another that is not accepted. Its members are revised into one lineage under [ADR 0037 revision 6 (Decision and project workflow)](../0037-decision-and-project-documentation-workflow/revision-006.md), or an entry that was never a dependence is removed.

The "rests on" label in the planning view and the "Relies on" note in the decisions index stay while an entry stands. `relies_on:` is not removed by this revision.

## Alternatives considered

- **Make revision 0's rule fail from now on.** It would let a revision be `approved` on an `approved` target, which is how the loop in the network family formed. Rejected.
- **Fail every entry at once.** Revision 0 rejected this for the same reason: it stops the work of everyone resting on the ten entries until each target is accepted, and the fix would be demotions made to satisfy the tool. Rejected.
- **Leave the warnings and ask for care.** The list grew while it was only a warning. Rejected.
- **Remove `relies_on:` now.** Declared reliance is the only thing that finds the ten that stand, and the planning view reads it. With every target accepted the field can no longer fire, and it can go then; see the triggers. Rejected for now.
- **Keep it in prose.** Revision 0 rejected this: a reader finds it only by reading the record, and nothing is raised when the target changes.

## Consequences

- A decision cannot be approved while it presupposes a sibling that is not built. The author waits, or makes the case a revision of the sibling's lineage.
- The network family of ADR 0053, 0058, 0089 and 0116 has to settle before its reliances clear, as one set of builds or as fewer lineages.
- A reliance that exists only on paper is removed instead of kept, since a new one cannot be added on an unsettled target.
- Entries on the base are not re-judged by this revision, so the ten warnings do not change until their targets settle.

## Invariants

- An unmet reliance that already stands is a warning until CI is switched to `--strict`; it never changes a revision's state or a project's status by itself.
- No change makes a revision `approved` or `accepted`, or adds an entry to one, with a reliance on a lineage that has no `accepted` revision.
- `relies_on:` entries each carry a reason, and name a lineage that exists.
- The check reads declared reliance only, and never infers it from prose or from the links the generator derives.
- A lineage never relies on itself.

## Non-goals

- Dependences between projects, which `depends_on:` covers.
- Whether the target's decision is right; only its state.
- Settling the reliances that already stand. Each is settled by accepting its target, by a revision that drops the reliance, or by removing a declaration that was never a reliance.
- Removing `relies_on:`.

## Validation

- Unit tests over fixture lineages: a new entry on a target that is `working`, `approved` and `accepted`; an entry unchanged in a revision that was `approved` on the base, and one whose reason alone was edited, which stay warnings; a `working` revision with an entry on a non-accepted target that becomes `approved` in the change, which fails; an `accepted` revision on an `approved` target; a loop.
- A test that the warning does not change the exit status, and that `--strict` fails every entry on a target that is not accepted.
- The docs check run on the repository, whose ten warnings do not change.

## Reconsideration triggers

- The warnings are cleared: switch CI to `--strict`.
- Every target is `accepted`, CI is strict, and the generated cited-by view covers what a reader needs to find the records resting on a lineage: remove `relies_on:` in a new revision.
- The warnings are being ignored or are mostly noise: change what counts as reliance before making them fail.
- Authors fold a case into a sibling's lineage only to get past this rule, which makes the lineage worse: allow `approved` on `approved` for one family.
- A project gate is wanted on reliance: extend the lifecycle table, in a revision.

## Revision notes

Revision 1 makes `accepted` the only state a target may be in for an `approved` or `accepted` revision, fails a reliance added on any other target, and leaves the ten that stand as warnings. Revision 0 stands for the rest: the declared form, the visible notes and the warning until CI is strict. Revision 0's sentences that contrast `relies_on:` with `related:` no longer apply, since [ADR 0037 revision 8](../0037-decision-and-project-documentation-workflow/revision-008.md) removes `related:`.
