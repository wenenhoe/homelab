---
id: EXP-doc-site-phone-overview
title: "How does a phone reader get the overview a desktop table gives?"
type: exploration
status: open
summary: "Weighs compact rows, an overview matrix and a pinned-column table against one card per row"
topic: documentation-process
related: [ADR-0117, ADR-0119]
---

# The question

Under 992 pixels each table row is a card. A card reads well and shows little: comparing rows or seeing the whole takes many screens. The planning page opens there on an overview with its tables folded below ([ADR 0119 (Docs as site pages)](../decisions/0119-reading-the-documentation-tree-away-from-github/revision-002.md)). The other views, and the tables in documents, are cards alone. What do they show instead, or first?

## What bears on it

- The coverage view's 18 apps take 3257px as cards at a 390px width. As rows that open for detail they take 904px with one open, and as a matrix of one line each, 534px.
- A page is read without a script, a fold is open in the markup, and a reading aid hides nothing (ADR 0119).
- The layout check fails sideways scrolling, text under 12px and content wider than its box.
- The views are built from rows (`doc_scripts/view_model.py`), so a second form of a view can be made from them without writing anything twice. A table in a document has no such rows to tell a name from a measure.

## Options

- **Tighter cards.** Name and status on one line, the other fields in one flow. Cheap, applies to every table, and still no comparison.
- **Rows that open.** One line per record with its two most telling fields, the rest on tap. Needs a rule per view for which fields those are, and the script to close the folds.
- **Overview matrix above the cards.** Short columns of marks, counts and states. Best for comparing, needs a legend and a rule per view, and repeats what the cards say.
- **Table with the first column pinned, scrolled sideways.** Keeps every column and fits any table, but wordy cells leave room for about one column, and the layout check would need an exception.

## Leaning

A matrix for coverage and rows that open for the decision index, a list with a few fields that matter. Tighter cards for tables in documents.
