---
id: EXP-doc-site-diagram-readability
title: "How do the doc site's diagrams stay readable on a narrow screen?"
type: exploration
status: open
summary: "Weighs drawing settings, a minimum drawn size, simpler diagrams and another diagram tool"
topic: documentation-process
related: [ADR-0119]
---

# The question

A diagram is scaled to its column, so a wide one is drawn with text too small to read. What changes, and where: the diagram sources, the build's drawing, the page, or the tool?

## What bears on it

- GitHub draws Mermaid in the markdown, which stays the form the docs are read in there.
- [ADR 0119 (Docs as site pages)](../decisions/0119-reading-the-documentation-tree-away-from-github/revision-001.md) draws a shrunk diagram at its own width only on request, and keeps a source document free of markup for the site.
- The layout check reads the CSS font size, not the size after a drawing is scaled, so it passes a diagram whose text is far under its 12px minimum.
- Of 69 diagrams, the number drawn with text of at least 12px:

| Drawing | Phone, 358px column | Desktop, 848px column |
| :--- | :--- | :--- |
| As built | 8 | 38 |
| Left-to-right turned top-down | 22 | 59 |
| Turned, with tighter spacing and label wrapping | 35 | 67 |
| ELK layout | 11 | 34 |
| ELK layout, turned and tighter | 37 | 67 |
| The narrowest of the five for each diagram | 39 | 68 |

- Width alone does not show that a drawing reads well. Turning makes some diagrams wider, and tighter spacing clips or collides edge labels on the system overview.
- A system overview cut to its groups and four relationships is drawn at 8.6px on the phone column and 16px on the desktop one in Mermaid, against 3.8px and 9.0px as built. The same cut written in D2 gives 5.8px on the phone column and looks no cleaner.

## Options

- **Theme the drawing.** Mermaid's theme variables take the site's colours and font. Changes the look and not the size.
- **Draw each diagram for the column.** The build draws a second, narrower form as it draws a dark one, and keeps whichever is narrowest. Costs build time, page weight and a visual review of the settings.
- **Never draw under 12px.** A diagram that does not fit scrolls inside its frame. Every diagram becomes legible, and on a phone most scroll sideways, losing the shape at a glance. Changes what ADR 0119 decided.
- **Simpler diagrams.** Split or cut the large ones, one level of detail each. Helps GitHub's readers too, and is hand work that a later edit can undo unless a check holds it.
- **ELK layout.** Little gain in width for a second vendored bundle of several megabytes.
- **Another tool (D2, Graphviz, hand-drawn SVG).** A second source beside the Mermaid that GitHub shows, or diagrams GitHub no longer draws. Nothing measured justifies it.

## Leaning

Keep Mermaid. Theme it, draw the narrow form, simplify the architecture overviews, then scroll what is still too small, and have the layout check measure the drawn size. Reading the narrow forms diagram by diagram would change this if many read badly.
