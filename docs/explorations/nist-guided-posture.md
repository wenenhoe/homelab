---
id: EXP-nist-guided-posture
title: "How should NIST SP 800-53 guide the security posture, beyond naming practices that resemble a control?"
type: exploration
status: open
summary: "Which controls are in scope, whether the mapping of controls to evidence gains a machine-readable form, and which statuses a public mapping may show without recording a gap."
topic: documentation-process
related: [ADR-0028, ADR-0082, ADR-0100]
---

# How should NIST SP 800-53 guide the security posture, beyond naming practices that resemble a control?

[ADR 0028](../decisions/0028-doc-metadata.md) keeps NIST alignment as one narrative page that names practices adopted for their own reasons and says it is not a compliance program. The maintainer wants NIST to orient the posture: what is implemented, and what more could be. The page cannot do that now. It has no scope, so a control it omits and a control nobody looked at read the same, and it has no field a check could validate beyond the revision a linked decision was reviewed at.

## What bears on it

- **The nearest lineage is 0028, and its two halves are two problems.** `suggest_adr_siblings` on a draft of this question, in the topic `documentation-process`, ranked 0028 first, on `nist` and `machine-readable`. The others (0078, 0082, 0100, 0119) shared only common words. 0028 decides two things: how docs carry machine-readable metadata and generated indexes, and how NIST alignment is shown. A new solution for the second would leave the first standing, which is [lineage test 3](../decisions/README.md): a second problem is a second lineage. The question therefore ends in two records, not one widened revision (see [How it ends](#how-it-ends)).
- **The page today** covers seven sections and eight control IDs, with a `Reviewed at` table that `check_nist_alignment_currency` enforces: a linked decision at a later revision than its row, or with no row, fails the build.
- **Control wording** is in the OSCAL catalog of SP 800-53 Rev 5 (release 5.2.0). Most Rev 5 controls leave their parameters to the organisation, so a scope has to say what each parameter means here or it is not testable.
- **A public status can record a gap.** [Data classification](../topics/security/policy/data-classification.md#placing-information) puts "a gap", "an accepted risk with its reason" and a current state of weakness in the private class, and says a combination of public facts that shows what is broken is classified by what it adds up to. A public file that marks a control `partial`, `planned` or `accepted risk` is that combination. The page's present limits ("what it isn't") are public only because each states what a decision covers, not what a host lacks.
- **No stored priority.** [ADR 0082](../decisions/0082-choosing-the-next-project.md) forbids a priority on a project or decision. A control record may link to a project but must not rank it.
- **Every decision's mapping rests on its text.** A record's Decision is about reasons, not flags, so a mapping cites what the record decides and says what it does not cover.

## Options

**A. Keep the narrative page; add mappings.** Add the controls that decisions accepted since the last review now back, fix the stale text, and add a `Reviewed at` row for each. Cheapest, and it stays public with no new gap risk. It still does not say what is in scope or give "what more could be" a place, so it does not meet the request.

**B. A scope stated in the narrative page.** Name a defined subset, such as a tailored Low baseline or the families CM, SR, CP, SC, AC and IA, and give every control outside it a one-line reason in prose. No new tooling. The scope is read by a person and checked by nobody, so it drifts the way the page's own "a new ADR that should be added" case does now.

**C. One control file, validated and rendered.** A machine-readable file keyed by control, holding a status and the evidence (decision, topic doc or check) each cited, validated by the drift check and rendered into the doc site in place of the hand-written sections. It makes the scope checkable and lets the check flag a decision that became `accepted` since the page cited it. Its cost is the public-status problem above: the public file can carry only statuses that show no gap (for example `in place`, `not applicable`, and `out of scope`, each with a reason that names a design choice), while `partial`, `planned` and `accepted risk` live with the ranked gap analysis on the private side. Tooling to write and test, and a rule for what a public reader sees where the private file says more.

**D. C plus the private gap analysis.** As C, with the ranked gaps kept in the private repository and referred to nowhere in public. A gap closes as an ordinary public change described by what it does, and the public file moves from absent to `in place` in that change. The private side reads public by path, as the one-way rule allows.

## How it ends

Two records in one change:

- **A new lineage** for NIST orientation of the security posture, which carries the chosen option's Decision, boundary, invariants, lost options and triggers, and links 0028 as the record it was split from.
- **A revision of 0028** (`0028-doc-metadata.next.md`, revision 1) that drops the NIST half and condenses the frontmatter schema, which is specification for a topic doc, so that 0028 decides doc metadata and generated indexes only. The revision log says why. Opening the new lineage in the same change as the narrowing is what lets 0028 stand unchanged against the new one ([lineage test 4](../decisions/README.md)).

The `Reviewed at` table of the NIST page then links the new lineage, and its row for 0028 moves to revision 1 in that change.

## Leaning

D, with a public vocabulary of statuses that never says a control is unmet: a control is `in place`, `not applicable` or `out of scope`, and everything else is absent from the public file and held privately. Open before it is written: whether "absent" itself reveals a gap when the scope is published (a reader can diff the scope against the file), and so whether the scope should be a family-level subset rather than a control list. That is the one fact to check against the classification before either record is drafted. If it does reveal one, B with the file kept private is the fallback.
