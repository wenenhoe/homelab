---
id: ADR-0128
revision: 0
type: adr
title: How NIST SP 800-53 guides the security posture
short: NIST-guided posture
solution: "A stated family-level scope, a validated control file of in-place controls and their evidence, and the ranked gaps kept privately"
summary: How NIST SP 800-53 orients what the lab implements and what more it could, which controls are in scope, and what a public mapping may show without recording a gap.
topic: security-hardening
status: working
---

# 0128. How NIST SP 800-53 guides the security posture

## Problem

The lab has no compliance driver, yet NIST SP 800-53 is a useful measure of what the security posture covers and what it leaves out. A page that only names practices which happen to resemble a control cannot do that: it has no scope, so a control it omits and a control nobody looked at read the same, and nothing checks it beyond the revision of the decisions it links. What has to be true: a reader sees which controls the lab measures itself against, which of them the repository shows evidence for, and the maintainer can see what more could be done, without the public repository ever recording that a control is unmet.

## Context

[ADR 0028 (Doc metadata)](0028-doc-metadata.md) first kept NIST alignment as one narrative page, without tagging decisions. That page is retrospective and carries no scope. Doc metadata and NIST orientation are separate problems, and a different answer to this one leaves ADR 0028 standing.

**The classification bounds the public side.** [Data classification](../topics/security/policy/data-classification.md#placing-information) puts a gap, an accepted risk with its reason and a current state of weakness in the private class, and classifies a combination of public facts by what it adds up to. A public control marked partial, planned or accepted risk is that combination. A reader who can compare a published scope with the controls shown in place can also find the ones that are not, so the scope has to be coarse enough that the comparison shows nothing.

[ADR 0082 (Choosing the next project)](0082-choosing-the-next-project.md) forbids a stored priority on a project or decision, so a control record may link to a project and may not rank it.

## Decision

NIST SP 800-53 Rev 5 is a self-assessment guide. Nothing here is an attestation, an assessment or an authorisation.

- **Scope is stated by family**, not by control. A family is in scope or it is out of scope, with a reason that names a design choice. The families are named in the topic doc that describes the mapping.
- **One machine-readable control file** lists each control the repository shows evidence for, with a status of `in place`, `not applicable` or `out of scope`, and the decision, topic doc or check that is the evidence. A check validates it and the doc site renders it. A control with no evidence is absent from the public file, not listed as unmet.
- **The gap analysis is private.** What more could be done, ranked, lives in the private repository, which reads this one by path. Public never cites it. Closing a gap is an ordinary public change described by what it does, and the control enters the public file in that change.
- **No tags on decisions.** A decision is never stamped with a control; the control file links to decisions, and it states what each evidence covers and what it does not.

## Alternatives considered

- **The narrative page with more mappings.** Cheapest and stays public, but it has no scope and gives what more could be no place, so it does not meet the problem.
- **A scope in prose only.** A person reads it and nothing checks it, so it drifts as the page did.
- **A public file with partial, planned and accepted-risk statuses.** It would carry the whole picture, and it records gaps in public.
- **A `nist_controls` field in each decision's frontmatter.** Tried first under ADR 0028 and dropped: nothing rendered it, and stamping a compliance claim on an accepted record is a heavier edit than structural metadata.

## Assumptions

- **Claim:** Publishing the family scope with the control file shows no gap, because a family has controls both in place and not, and the file lists none as unmet.
  **Breaks if wrong:** A reader can diff scope against file and find an unmet control, so the scope is coarser still or the file is private.
  **Checked by:** The maintainer's placement of the published scope against question 4 of the data classification, before this record is approved.

## Consequences

The control file and its check are built in a project. Until then the narrative page stays as the mapping. The private gap analysis needs its own upkeep, outside this repository.

## Invariants

- The public repository never states that a control is unmet, partial or planned.
- A control is `in place` only while the evidence it cites exists at the revision reviewed.
- No decision carries a control tag, and the control file ranks nothing.

## Non-goals

No compliance program, no assessor, no authorisation, and no coverage score.

## Reconsideration triggers

- NIST publishes a revision of SP 800-53 that changes a family in scope.
- A compliance driver, such as a customer or a regulator, appears.
- The published scope is found to show a gap.

## Revision log

Newest first, one sentence a cell. The old text is in git.

| Rev | Accepted | What changed | Why |
| :--- | :--- | :--- | :--- |
| 0 | | The first solution. | |
