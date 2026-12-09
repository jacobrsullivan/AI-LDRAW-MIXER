---
title: <the question, short form>
type: investigation
status: draft
created: YYYY-MM-DD
last-verified: YYYY-MM-DD
---

# <Title: the question>

<!-- File name: YYYY-MM-DD-<slug>.md. One investigation = one sharp question.
     Investigations are snapshots: finish at status `current` and do not edit
     after the fact — later work supersedes (set `superseded` +
     `superseded-by`). -->

**Question:** <one sentence>

**Conclusion:** <one or two sentences — written last, read first>

## Why now

<!-- What triggered this: a bug, a review finding, a design choice to make. -->

## Method

<!-- What you did, concretely: the commands run and from where (grep, search
     tooling, tests, which files read) and at which commit(s). Enough for
     someone to re-run it. Record each command with the gist of its result
     (e.g. "`grep -rn resolveConfig src/`: 7 call sites in 4 files"). -->

## Findings

<!-- Facts with evidence: paths, line references, command-output excerpts.
     Keep observation separate from interpretation. -->

## Recommendations / follow-ups

<!-- What should change and where that work is tracked. A finding that changes
     how the system is built or run gets carried into the matching
     architecture/ or operations/ document in the same change — link it here. -->
