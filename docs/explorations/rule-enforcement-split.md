---
id: EXP-rule-enforcement-split
title: "For each rule the repo holds, should a script, a reviewer or nobody hold it?"
type: exploration
status: open
summary: "Whether the repo's checks, tests and written rules still earn their cost, which of the rules only a reader can judge belong to read-only review subagents, and what test a check has to pass to stay."
topic: repository-tooling
related: [ADR-0037, ADR-0122, ADR-0123]
---

# The question

A rule in this repo is held in one of three ways: a script fails the change (a pre-commit hook, a CI gate, a test that reads the tree), a written rule that a person reviews, or nothing. A fourth way has been sketched for the rules only a reader can judge: read-only review subagents. Which rule belongs where, and which should go? It cannot be answered rule by rule, because a reviewer's list is what the scripts do not hold, so every check that is added, merged or dropped moves a rule to or from a reviewer.

## What bears on it

**Size.** There are 31 pre-commit hooks, 14 from third parties and 17 local, and 10 of the local ones run on every commit whatever changed. The Python under `tools/` is about 31,000 lines. The doc checks are about 5,300 lines with 7,300 of tests, `tools/ci` is about 8,700 with 14,400 of tests, delivery and landing about 3,400, the workflows about 2,700, and the docs about 35,000.

**What it costs a commit.** The local checks that run on every commit each take under a second, except the drift check, which takes about five seconds with its environment set up. The Docker hooks and gitleaks were not timed. Moving whole-repo checks to CI would save little.

**Overlaps.** The same rule runs twice where a gate is a hook and also has a test that runs it over the real tree: playbook tiers, compose hardening, `docker_container` hardening and the app catalog are four; 23 test classes are named `TestReal*`. A real-tree test also guards a gate's parsing against real data, so some are not only duplicates. Beyond duplicates, one invariant is spread over several files: two tests check the inventory's timezone against two other files, and tests in two files each assert that one family of paths is in the unit-test path filter.

**Checks that state no reason.** Several tests of the repo's own config say what they hold and not what would break without them, for example the Renovate release-age and Caddy-module tests. A check that does state its reason names a failure: a volume playbook run without `--limit` empties the same volume on every host, a task that returns a secret without `no_log` shows it in `-v` output.

**Warnings nobody acts on.** The reliance, project-size, active-project and added-stage checks only warn. `check_doc_drift --strict`, which would make the first fail, runs in no hook and no workflow.

**What scripts leave to a reader.** The rules that no script decides include whether a test asserts an outcome the code decides, whether a Molecule control matches the real message, whether a record's title names the problem, whether an edit to a frozen section is editorial, and whether a comment states a fact and why it matters.

**What a reviewer would have to be.** A session starts only the subagents the repo defines, and a test holds `repo-reader` to `Read`, `Grep` and `Glob` ([hosted sessions](../topics/engineering/hosted-sessions.md#read-only-subagents)). Anthropic's guidance names read-only subagents for review and sets no count ([subagents](https://code.claude.com/docs/en/subagents)). Evidence on AI review precision is from vendors and agrees only that false positives are the main cost. Pre-commit guidance keeps hooks fast and file-local ([Thoughtworks](https://www.thoughtworks.com/en-au/insights/blog/pre-commit-don-t-git-hooked)). Five reviewers were sketched, each judging only the rules in one rulebook that no script holds: delivery shape, Molecule, unit tests, decision and project records, and docs with comments.

**Where it touches the other question.** The decision-record machinery is the largest bespoke group of checks, and whether it stays is [ADR 0037 revision 6's (Decision and project workflow)](../decisions/0037-decision-and-project-documentation-workflow/revision-006.md).

**Not known.** How often a reviewer would be right, since none has run; the runtime of the Docker hooks and gitleaks; and whether shellcheck reads `.bats` files, which its configuration only assumes.

## Options

1. **Keep adding checks as gaps appear, no reviewers.** The judgment rules stay prose that depends on the author and the maintainer; the suite keeps growing.
2. **Set a test for what a check must earn, and trim to it.** A check stays if it guards security, data or delivery, or is a standard tool, or is cheap, quiet and not duplicated; the rest is merged, moved to a written rule or dropped. A warning that never fails is made to fail or removed. No reviewers. The risk is dropping a guard whose reason was not written down.
3. **Option 2, then read-only reviewers for the judgment that remains,** split by rulebook so no two judge the same rule, and none repeats a script. It costs usage and review noise, a revision of ADR 0122, and a check that each new agent holds only read tools.
4. **Option 3 with a way out:** a finding that recurs becomes a script check, and a reviewer whose findings are mostly dismissed is dropped.

A subagent that writes tests lost: it needs write tools, and the repo's rule is that the session alone edits, commits and delivers.

## Leaning

Option 2 first, because it needs no reviewer and is a fair test of what the audit found; then option 4 with one or two reviewers where the judgment list is longest, the Molecule scenarios and the delivery shape, kept only if their findings are acted on. What would change it: a guard turns out to have been dropped without a reason anyone can state, or a reviewer's findings are mostly dismissed.
