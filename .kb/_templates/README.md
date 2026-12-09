# _templates/

Copy the matching template when creating a document; don't write from a blank
page. Guidance lives in HTML comments (`<!-- like this -->`): replace them
with content and delete whatever guidance is left when the document is done.

| Template | For | Lands in |
|---|---|---|
| [architecture-doc.md](architecture-doc.md) | design, data-model and practices documents | `architecture/` |
| [operations-guide.md](operations-guide.md) | a runnable, topic-specific guide | `operations/` |
| [product-doc.md](product-doc.md) | use cases, UX, principles | `product/` |
| [investigation.md](investigation.md) | dated research into one question | `investigations/YYYY-MM-DD-<slug>.md` |
| [folder-readme.md](folder-readme.md), [folder-index.md](folder-index.md) | README + INDEX for any new subfolder | the new subfolder |

## Frontmatter

Every document begins with:

```yaml
---
title: <short name, matching the H1>
type: architecture | operations | product | investigation
status: stub | draft | current | needs-review | superseded
created: YYYY-MM-DD
last-verified: YYYY-MM-DD
---
```

- `last-verified` is the date someone last checked the document's claims
  against the code — not the date of the last edit.
- Optional keys when they apply: `owner`, `verified-against: <commit>`,
  `supersedes: <path>`, `superseded-by: <path>`.

## Status lifecycle

| status | meaning | reader's move |
|---|---|---|
| stub | scaffold only: headings and prompts | don't rely on it; fill it |
| draft | partially written | use with care |
| current | accurate as of `last-verified` | trust it |
| needs-review | the code has moved underneath it | verify before relying on it |
| superseded | kept for history | follow `superseded-by` |

Flipping a status is a one-line frontmatter edit plus the two INDEX lines —
cheap enough to do the moment accuracy changes.

If a seeded document does not apply to this repo (a headless library has no
UX), replace its body with one line saying why and set it `current`: an
explicit "not applicable" beats an eternal stub.

## Adding a subfolder

Only when a folder outgrows a flat list (say, ten operations guides across
three topics). Seed it with [folder-readme.md](folder-readme.md) and
[folder-index.md](folder-index.md), and list the new subfolder in the parent
INDEX and the root [INDEX](../INDEX.md).
