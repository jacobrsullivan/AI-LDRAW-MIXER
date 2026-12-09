# investigations/

Dated, targeted research: one sharp question per document, answered with
evidence. Unlike architecture/ (kept current), investigations are snapshots —
finished, then left alone; later work supersedes rather than edits them.

- Name files `YYYY-MM-DD-<slug>.md`, started from
  [../_templates/investigation.md](../_templates/investigation.md).
- State the question first and the conclusion right under it.
- Show the method: the exact commands run (grep, search tooling, tests) and at
  which commit, so findings can be re-checked.
- A finding that changes how the system is built or run gets carried into the
  matching architecture/ or operations/ document in the same change; the
  investigation records how it was learned.
- List every investigation in [INDEX.md](INDEX.md) (newest first) and the
  [root INDEX](../INDEX.md).
