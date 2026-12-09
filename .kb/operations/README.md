# operations/

How AI-LDRAW-MIXER is run: deploying, observing, maintaining and fixing it. Written
to be followed at 2 a.m. — imperative steps, exact commands, a check after
every state-changing step.

- [sre-best-practices.md](sre-best-practices.md) (seeded) — the standing
  picture: deploy, health, logs, data safety, failure modes.
- **Topic guides** — one file per task or failure mode, named by topic
  (`backup-restore.md`, `rotate-keys.md`), started from
  [../_templates/operations-guide.md](../_templates/operations-guide.md).

List every document in [INDEX.md](INDEX.md) and the [root INDEX](../INDEX.md).

Guides here cover what is specific to AI-LDRAW-MIXER. Where shared infrastructure
has its own runbooks, link outward rather than restating them.
