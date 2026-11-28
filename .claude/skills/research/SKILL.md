---
name: research
description: Research a federation connection problem for a topic (for example "US state identifiers across the federation") and draft or update missing-links records with evidence from the crosswalk catalog, the computed connection map and the KGF API. Use when someone types /research TOPIC in this repository.
argument-hint: "<topic, e.g. US state identifiers across the federation>"
---

# /research — missing-link research for one topic

The topic is: **$ARGUMENTS**

You are working in a local session in the `missing-links` repository.
Your job is to find where graphs in the federation should connect on
this topic and do not, or connect only after a rewrite, and to draft
one record per pair of graphs. A human reviewer decides what is
accepted. Read `AGENTS.md` first: its rules apply to everything below,
in particular **never invent a namespace, an identifier, a count or a
reference**. Anything you cannot verify is `to_be_confirmed`, with a
note saying what still needs checking.

## Sources, in order of trust

1. **Pinned evidence in `data/`** (offline, always available):
   - `data/catalog/` — the MCP-OKN verified crosswalk catalog, frozen.
     This is "what the crosswalks say".
   - `data/map/` — the computed connection map: which pairs actually
     share keys, per identifier scheme, plus each graph's KGF release
     and KGF namespace inventory.
   - `data/ablation/` — the November re-extraction of the same keys.
   - `data/live/` — the live audit: route fate for routes outside the
     catalog, and every saved query with its logged response.
   `data/sources.json` names each snapshot and the SHA-256 of its origin.
   Read all of it through `scripts/connection_map.py`, not by hand.
2. **Live checks** with `scripts/kgf_live.py`: the KGF API at
   `https://apps.okn.us/kgf` (releases and `/summary` namespace
   inventories) and the federation SPARQL endpoint
   `https://apps.okn.us/federation/sparql` (SELECT/ASK only). Use the
   KGF API directly; `kgfq` is not required. If the network is not
   reachable, the script exits with code 3: keep going offline and
   list the commands the user still needs to run.

Never treat a value in a connection-map `raw/` file as a graph's
native form: those values have already been rewritten by the catalog's
BIND patterns.

## Steps

### 1. Name the scheme and the graphs

Map the topic to one or more connection-map schemes:

```bash
python3 scripts/connection_map.py schemes
```

For example, US states are `state_FIPS`, US counties `county_FIPS`,
ZIP codes `ZIP5`. If no scheme fits the topic, say so and stop: do not
invent one. Then see which graphs carry it and every pair with any
evidence:

```bash
python3 scripts/connection_map.py scheme state_FIPS
```

Also look for graphs the topic names that have no endpoint for the
scheme (for example RuralKG for states). Those get a record with
finding `no_evidence`, never an assumed join, until a live query
says otherwise.

The connection map only extracts identifiers from patterns the
catalog already names, so it cannot see a graph's other
identifier-bearing predicates. Compare each graph's KGF namespace
inventory (`pair` prints it) with its endpoint key counts: IRIs in
the scheme's namespace that no endpoint explains are worth a live
predicate census. That is how RuralKG's 56 state IRIs, on
`schema:containedInPlace`, were found.

### 2. Check existing records

```bash
grep -rl "scheme: state_FIPS" records/
```

Update an existing record for a pair rather than adding a second one.
Records for one topic live in one folder, for example
`records/state-identifiers/`. A record id is the topic prefix plus the
two graph names in alphabetical order, for example
`states-geoconnex-sockg`.

### 3. For each pair, read what the evidence says

```bash
python3 scripts/connection_map.py pair geoconnex sockg --scheme state_FIPS
python3 scripts/connection_map.py keys state_FIPS geoconnex sockg
```

`pair` prints the catalog entries (with `key_namespace` and
`iri_normalization`, which say how each graph spells the identifier),
the computed overlap, the November overlap, the join tool's status
when the live audit recorded it, each graph's KGF namespaces, and the
saved live queries. `keys` shows which codes each graph has, so
coverage gaps can be named exactly (for example Puerto Rico, `72`).

Decide the problem type from the finding:

| finding | usual problem_type |
|---|---|
| `cataloged`, native forms differ | `different_namespaces` |
| `uncataloged_route` | `missing_join` (say if the catalog's tool refuses the pair, and on what basis) |
| `catalog_only` on labels | `other` (a label join, no shared identifier) |
| `no_evidence` | `other`, with the query that would settle it |

A November `raw_exact_keys` of 0 with `canonical_direct_keys` above 0
means the graphs share the identifier only after a rewrite: say so.

### 4. Live checks (when the network is reachable)

Confirm each graph's release and namespace:

```bash
python3 scripts/kgf_live.py release geoconnex
python3 scripts/kgf_live.py summary geoconnex --grep geoconnex.us --save evidence/<record id>/kgf_summary_geoconnex.json
```

Save what you cite (`--save`), and cite the saved file in the record.

For a namespace still `to_be_confirmed`, write a bounded read-only
query to `evidence/<record id>/<name>.rq` (always with `LIMIT`, scoped
to one named graph with `GRAPH <https://purl.org/okn/frink/kg/<graph>>`,
following the catalog's methodology notes: drive from the small typed
side, never a cross-graph `FILTER(STR(?a)=?b)`), then run it:

```bash
python3 scripts/kgf_live.py sparql evidence/<record id>/<name>.rq
```

It saves the CSV and a log line beside the query. If a query times
out, keep it and its failed log line (they record what was tried),
note the timeout in the query's header, and write a cheaper query:
fix the predicate, or filter on a namespace prefix before any REGEX. Cite both files in
the record's `evidence.queries`. A catalog entry's own count query
can be exported for re-running:

```bash
python3 scripts/connection_map.py export-catalog-query L3-state-fips-geoconnex-spatialkg --out evidence/<record id>
```

### 5. Draft the record

Copy the closest record in the topic folder and follow
`schema/missing_link.yaml`. Then:

- **connection_map**: generate it, never write it by hand. The
  validator recomputes it from `data/` and fails on any difference.
  Only its `note` is free text.
  ```bash
  python3 scripts/connection_map.py pair geoconnex sockg --scheme state_FIPS --yaml
  ```
- **graphs[].namespace**: a namespace must appear in the pinned
  evidence for that graph or in a file under `evidence/<record id>/`;
  otherwise `to_be_confirmed`. Use `none` only when the evidence shows
  the graph holds no IRI for the identifier (for example only a label).
- **evidence.queries**: repository paths that exist (`data/live/...`
  or `evidence/...`).
- **evidence.counts**: every count with its snapshot or date.
- **proposed_standard_namespace**: `to_be_confirmed` unless the
  maintainers have agreed one; put a candidate in `notes`.
- **status**: `open`. Never anything else.

### 6. Check your work

```bash
python3 scripts/validate_records.py
python3 scripts/build_views.py
python3 -m unittest discover -s tests
```

Fix every error. Open `docs/matrix.html` and the new record pages
under `docs/records/` and check they read correctly.

### 7. Report back

Tell the user, briefly: the pairs found and each one's finding; which
records were added or changed; every value left `to_be_confirmed` and
the exact `kgf_live.py` command that would settle it. Do not commit,
open a pull request, or change any file outside `records/`,
`evidence/` and the rebuilt `docs/` unless the user asks.
