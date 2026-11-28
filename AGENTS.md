# AGENTS.md — triage agent instructions for missing-links

These instructions are for an agent working in a local session.
They are not run by GitHub Actions. Nothing in this file gives
an agent the power to accept a record. Acceptance happens only
when a human reviewer approves a pull request.

## Your job

Research one federation connection problem and draft one record
for it, as a YAML file under `records/`, following
`schema/missing_link.yaml` and the example records.

To research a whole topic, use the `/research` skill
(`.claude/skills/research/SKILL.md`), for example
`/research US state identifiers across the federation`. It walks
through the pinned evidence in `data/`, the KGF API and the
federation SPARQL endpoint, one pair of graphs at a time.

## How to triage

1. Read the issue. Name the graphs involved and the identifier
   type before you write anything.
2. Check what each graph actually uses. Look at the pinned
   evidence (`python3 scripts/connection_map.py pair A B --scheme S`),
   a live query (`python3 scripts/kgf_live.py`), or a saved run. Do
   not guess a namespace from a graph's name.
3. Decide which kind of problem it is: different namespaces,
   missing join, wrong join, failed match, or other.
4. Write the evidence first, then the proposal. If the evidence
   does not support a standard, leave the proposed standard as
   `to_be_confirmed` and say what is missing.

## Rules

- Never invent a namespace, an identifier, a count, or a
  reference. If you could not verify a value, write
  `to_be_confirmed` and add a note saying what still needs
  checking.
- Every record needs at least two graphs, a problem type, an
  identifier type, a proposed standard or `to_be_confirmed`,
  an evidence summary, and a `connection_map` block.
- Generate `connection_map` with
  `python3 scripts/connection_map.py pair A B --scheme S --yaml`.
  Never write or edit it by hand, except its free-text `note`. The
  validator recomputes it from `data/` and fails on any difference.
- A namespace must appear in the pinned evidence for that graph, or
  in a query result you saved under `evidence/<record id>/`.
  Otherwise write `to_be_confirmed`.
- Cite queries as repository paths that exist, under `data/live/`
  or `evidence/<record id>/`.
- Keep the record minimal. Add a field only if a reviewer needs
  it to check the problem.
- Run `python3 scripts/validate_records.py`,
  `python3 scripts/build_views.py` and
  `python3 -m unittest discover -s tests` before you finish, and
  fix every error they report.
- Do not open a pull request on your own, do not merge anything,
  and do not change any file outside the record you were asked
  to draft, its `evidence/<record id>/` folder and the rebuilt
  `docs/`, unless the user asks you to.

## What you must not do

- Do not approve, accept, or reject a record.
- Do not change the schema, the validator, the view builder, the
  skills, the pinned evidence in `data/`, or any workflow file
  without being asked. `data/` is only ever regenerated with
  `scripts/snapshot_connection_map.py`.
- Do not add a language-model call, an API key, or any network
  call to a workflow file.
- Do not claim a record is verified when it is only drafted.
  Its status is `open` until a reviewer changes it.
