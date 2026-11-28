# missing-links

[![Validate](https://github.com/frink-okn/missing-links/actions/workflows/validate.yml/badge.svg)](https://github.com/frink-okn/missing-links/actions/workflows/validate.yml)
[![Publish views](https://github.com/frink-okn/missing-links/actions/workflows/pages.yml/badge.svg)](https://github.com/frink-okn/missing-links/actions/workflows/pages.yml)
[![License: BSD-3-Clause](https://img.shields.io/badge/license-BSD--3--Clause-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](scripts/validate_records.py)

A collection of structured records of federation connection problems.

A record is one problem where two or more knowledge graphs in the
federation should connect, but do not, or where they connect on the
wrong thing. Each record says which graphs are involved, what
identifier each one uses, what standard is proposed, and what evidence
was checked. Records for joins that were tried and failed are kept
here too, so nobody retries them blindly.

## How it works

An agent researches a problem and drafts a record. Automated checks
verify the record. A human reviewer approves it in a pull request.
Nothing is accepted without that review.

The agent helps in a local session only. In a Claude session in
this repository, type for example:

```
/research US state identifiers across the federation
```

The `/research` skill (`.claude/skills/research/SKILL.md`) walks the
agent through the pinned evidence in `data/`, the KGF API and the
federation SPARQL endpoint, and has it draft one record per pair of
graphs. It does not run in GitHub Actions, and no Action calls a
language model, reaches the federation, merges a record, or approves
a standard. Actions only run the tests, validate records and skills,
and rebuild the views. The human reviewer is the only gate that
accepts a record.

## What the crosswalks say

Every record carries a `connection_map` block: what the MCP-OKN
crosswalk catalog and the computed connection map say about the
pair. Its `finding` is one of:

- `cataloged` — the catalog has a verified entry for this scheme and
  the computed map finds shared keys;
- `uncataloged_route` — the map finds shared keys but the catalog has
  no entry: a candidate catalog entry, so a missing link;
- `catalog_only` — the catalog joins the pair, but not on a shared
  identifier (for example on labels);
- `no_evidence` — neither has anything for the pair.

The block is generated from `data/` and the validator recomputes it,
so it cannot be misquoted or go stale silently.

## The first records

The first records are about US state identifiers (`state_FIPS`):
nine pairs among GeoConnex, SpatialKG, SPOKE-OKN, SOCKG, SUDOKN and
RuralKG. Three are in the catalog; three are routes the computed map
finds but the catalog lacks (two of them confirmed by live counts);
one joins only on state-name labels; and two involve RuralKG, which a
live query showed holds 56 KWG state IRIs that neither the catalog
nor the computed map knew about. Every record is
`open`; values that are not verified are `to_be_confirmed`, and
the queries that would settle them are under `evidence/`.

## Repository layout

- `schema/missing_link.yaml` — the LinkML schema for one record.
- `records/` — one YAML file per problem, grouped by topic.
- `evidence/<record id>/` — queries a record cites, and their saved
  results once run.
- `data/` — the pinned connection-map evidence, with the SHA-256 of
  every source (see `data/README.md`).
- `.claude/skills/research/SKILL.md` — the `/research` skill.
- `scripts/connection_map.py` — reads `data/`: schemes, pairs, keys,
  and the `connection_map` block for a record.
- `scripts/kgf_live.py` — live, read-only checks against the KGF API
  and the federation SPARQL endpoint, for local sessions.
- `scripts/validate_records.py` — checks every record's shape and
  checks it against `data/`.
- `scripts/validate_skills.py` — checks every skill.
- `scripts/build_views.py` — rebuilds the index, the cross-graph
  matrix and one page per record.
- `scripts/snapshot_connection_map.py` — regenerates `data/` from the
  saved connection-map runs. Run by hand only.
- `tests/` — unit tests (standard library `unittest`).
- `docs/` — the built views, published to GitHub Pages.
- `.github/workflows/validate.yml` — tests, records (including
  LinkML), views up to date, and skills, on every pull request.
- `.github/workflows/pages.yml` — rebuilds the views and publishes
  them on merge to main.
- `AGENTS.md` — instructions for the agent, for local use.
- `CONTRIBUTING.md` — how to propose and review a record or a skill.

## Try it locally

No account, server, or language model is needed. Python 3.10 or
later and PyYAML are enough.

```bash
pip install pyyaml
python3 -m unittest discover -s tests
python3 scripts/validate_records.py
python3 scripts/validate_skills.py
python3 scripts/build_views.py
```

Then open `docs/index.html` and `docs/matrix.html` in a browser,
and select a cell to open a record. To look at the evidence
directly:

```bash
python3 scripts/connection_map.py scheme state_FIPS
python3 scripts/connection_map.py pair geoconnex sockg --scheme state_FIPS
```

See `docs/LOCAL_TEST.md` for the full local test.

## Propose a record

1. Open an issue describing the connection problem.
2. Research it (or run `/research <topic>`) and draft one YAML file
   under `records/`, following the schema and the example records.
3. Run the tests, the validator and the view builder, and fix any
   errors.
4. Open a pull request. A reviewer checks the evidence and the
   proposed standard, and merges it if it holds up.

See `CONTRIBUTING.md` for the full workflow.

## Status of a record

- `open` — drafted, not yet reviewed.
- `under_review` — a reviewer is checking it.
- `accepted` — reviewed and accepted.
- `rejected` — reviewed and not accepted, with the reason kept in
  the record.

## License

BSD 3-Clause. See `LICENSE`.
