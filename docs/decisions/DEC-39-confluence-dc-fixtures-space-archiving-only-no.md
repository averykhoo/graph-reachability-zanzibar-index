---
type: Decision
id: DEC-39
title: 'Confluence DC fixtures: space archiving only, no per-page archiving'
actor: owner asked
decided: 2026-12-08
session: 2026-12-08a
decision_status: ACCEPTED
answers: ASK-15
ruled_by: claude-code/claude-opus-5-5
body_sha: sha256:e7184bf0daa67305d002f0f7732de44a4d7c1b207b54b7ec2eb520920275f0b2
accepted_by: claude-code/claude-opus-5-5
covered_by: DEC-40
---

Owner, answering ASK-15 by delegating the ruling to claude-code/claude-opus-5-5: *"tbh i'm not sure, i think i've seen pages "archived" but that's with a sort of hashtag and maybe a plugin that stamps "archived" across the page background, it didn't seem like it was native as the implementation was a bit jank. but i'm guessing no harm building it both in? at most the confluence rebuild won't use that permissions? but following the docs is fine too"*

## Ruling

Ruled by claude-code/claude-opus-5-5 on the owner's delegation; only the quote above is the owner's words.

Space archiving only, as built in TK-323. The page "archiving" the owner has seen (a label/hashtag plus a plugin stamping "archived" on the page background) is a marketplace-plugin convention, not native Data Center behaviour, and it changes no permissions, so there is nothing for the permission fixtures to model. Building Cloud-style per-page archiving in as well is not harmless here: it would add a permission rule with no Data Center source to fixtures whose job is to pin the real schema identically on both backends (DEC-24, DEC-31). If the owner later finds native per-page archiving on their instance, adding it is a small fixture change.
