# Contributing to missing-links

## The workflow

1. **Open an issue.** Describe the connection problem in plain
   words: which graphs, which identifier, and what goes wrong.
   One issue per problem.
2. **Research it locally.** Check what each graph actually uses.
   Do not invent a namespace, an identifier, or a count. If a
   value is not known yet, write `to_be_confirmed` and say what
   still needs checking. In a Claude session in this repository,
   `/research <topic>` walks through this (see
   `.claude/skills/research/SKILL.md`).
3. **Draft one record.** Add one YAML file under `records/`,
   in the folder for its topic. Copy the closest example record
   and change it. Follow `schema/missing_link.yaml`.
4. **Validate locally.** Run these and fix every error:
   ```bash
   python3 scripts/validate_records.py
   python3 scripts/build_views.py
   python3 -m unittest discover -s tests
   ```
   Commit the rebuilt `docs/` with the record; CI checks it is up
   to date.
5. **Open a pull request.** The pull request is the review. A
   reviewer checks the evidence, the namespaces, and the proposed
   standard. The reviewer may ask for more evidence, or reject
   the record with a reason. The reason is kept in the record.
6. **Merge.** Once a reviewer approves, the record is merged.
   GitHub Actions rebuild the index, the cross-graph matrix and the
   record pages, and publish them.

## What a reviewer checks

- Every graph named in the record is a real graph in the
  federation, and the namespace listed for it is the one it
  actually uses, or is honestly marked to be confirmed.
- The evidence is enough to repeat the check: a query, a count
  with a date, or a pointer to where it came from.
- The proposed standard is one namespace, not several, and the
  record says why that one was chosen.
- A failed match says what was tried and why it did not work.
- The `connection_map` finding is read correctly: a pair the map
  finds but the catalog lacks (`uncataloged_route`) is a candidate
  catalog entry, not yet a verified join.

## The agent's part

An agent may help in a local session: researching a problem and
drafting a record. It must not invent evidence, and it must mark
anything it could not verify as `to_be_confirmed`. It does not
decide whether a record is accepted. That decision belongs to
the human reviewer, in the pull request.

No language model runs in GitHub Actions in this repository, and
no Action reaches the federation. Actions only run the tests,
validate records and skills, and rebuild views.

## Adding or changing a skill

Skills live in `.claude/skills/<name>/SKILL.md`. Run
`python3 scripts/validate_skills.py` before opening a pull request.
It checks the front matter, that every path and command the skill
names exists, and runs the skill's offline example commands. CI
runs the same check on every pull request.

## Updating the pinned evidence

`data/` is a pinned copy of the connection-map outputs. Regenerate
it only with `scripts/snapshot_connection_map.py`, from a machine
that has the saved runs, and say in the pull request which runs it
came from. The validator then shows every record whose
`connection_map` no longer matches; regenerate those blocks with
`scripts/connection_map.py pair ... --yaml` and re-read each finding.

## Naming a record

The file name is the record id, for example
`states-geoconnex-ruralkg.yaml`. Use lower-case letters, numbers,
and hyphens only.
