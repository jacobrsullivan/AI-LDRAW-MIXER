# AI-LDRAW-MIXER knowledge base

Curated knowledge about AI-LDRAW-MIXER for human and agent developers: the intent,
invariants, decisions and operating knowledge the code cannot show. This
`.kb/` follows a shared convention — the same structure and templates in
every repo that adopts it — and stands alone: everything needed to use and
maintain it is in this folder.

**Start at [INDEX.md](INDEX.md).**

## Layout

- [architecture/](architecture/README.md) — how it is built: system design,
  data model, engineering practices
- [operations/](operations/README.md) — how it is run: SRE practices and
  topic-specific guides
- [product/](product/README.md) — why it exists: first principles, use cases,
  UX
- [investigations/](investigations/README.md) — dated, targeted research with
  evidence
- [_templates/](_templates/README.md) — document templates, the frontmatter
  spec and the status lifecycle

Every folder has a README (what belongs there) and an INDEX (one line per
document, with status).

## Rules

1. **Enter through INDEX.md.** Every document is listed, with its status, in
   its folder INDEX and the root INDEX; update both in the same change that
   adds, renames or re-statuses a document.
2. **Start from a template.** Copy the matching file in
   [_templates/](_templates/README.md) and keep its frontmatter; the status
   lifecycle is specced there.
3. **Facts carry dates; claims go stale.** Write absolute dates ("as of
   2026-11-21"). Bump `last-verified` only after checking a document's claims
   against the code. Trust a `current` document; verify a `needs-review` one
   before relying on it.
4. **Update with the change.** A change that alters architecture, the data
   model, external APIs or operational behaviour updates the matching document
   in the same commit — or at minimum flips its status to `needs-review`.
5. **Capture what code cannot show.** Intent, invariants, trade-offs,
   decisions and their whys, failure lore. Don't paraphrase code or duplicate
   generated reference; link to it by path instead.
6. **Paths are precise.** Code references are repo-relative
   (`src/verifier.ts`).
7. **No secrets.** Keys, tokens, credentials and personal data never go in
   `.kb/`.
8. **Show your evidence.** In investigations (and when verifying any
   document), cite the commands you ran and the commit and date you ran them
   at, so findings can be re-checked.
