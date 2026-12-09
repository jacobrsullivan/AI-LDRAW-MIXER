# architecture/

How AI-LDRAW-MIXER is built: the system's shape, its data, and the engineering
conventions for changing it. Documents here describe what is true of the code
now; one-off findings and history belong in
[../investigations/](../investigations/README.md).

Core documents, seeded in every repo:

- [system-design.md](system-design.md) — components, boundaries, dependencies
  and key flows
- [data-model.md](data-model.md) — records, schemas, storage and lifecycles
- [engineering-best-practices.md](engineering-best-practices.md) — conventions
  for working on this code

Add further documents from
[../_templates/architecture-doc.md](../_templates/architecture-doc.md) when a
subsystem deserves its own page. List every document in [INDEX.md](INDEX.md)
and the [root INDEX](../INDEX.md).

When editing, verify claims against the code before bumping `last-verified`.
