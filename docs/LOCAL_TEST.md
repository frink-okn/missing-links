# Test missing-links locally, before pushing

Do this on your own computer, in the repository folder, before you
push a branch. Nothing here needs an account, a server, or a
language model. You need Python 3.10 or later and PyYAML. The
optional LinkML step needs `pip install linkml`.

In Anaconda Prompt (or any terminal):

```bash
cd missing-links
conda activate OKN          # or any environment with Python 3.10+
pip install pyyaml
```

If `python3` does not work on Windows, use `python` below.

## 1. Run the tests

```bash
python3 -m unittest discover -s tests -v
```

Every test should pass (`OK` at the end). The tests cover the pinned
evidence, the validator (including one test per kind of broken
record), the views, the skill validator, the snapshot script, and
the live client against a local stand-in server. No test reaches
the real federation.

## 2. Validate the records

```bash
python3 scripts/validate_records.py
```

You should see `OK: 9 record(s) valid against catalog-2026-11-18,
map-2026-10-15c, ablation-2026-11-19, live-2026-11-18.`

## 3. Validate the skill

```bash
python3 scripts/validate_skills.py
```

You should see `OK: 1 skill(s) valid: research.` This also runs
the skill's offline example commands.

## 4. Build and look at the views

```bash
python3 scripts/build_views.py
```

Open `docs/matrix.html` in a browser. Each cell names the records
for a pair, with a finding badge and status. Select a record id: it
opens `docs/records/<id>.html`, with the graphs and what each uses,
what the crosswalk catalog and the connection map say, the cited
queries (select "show"), and the counts.

Then check git sees no change to `docs/` beyond what you meant
(`git status docs`). CI fails if the committed `docs/` does not
match a fresh build.

## 5. Check that a bad record fails

1. Copy a record, for example
   `records/state-identifiers/states-geoconnex-sockg.yaml`, and in the
   copy change `shared_keys: 18` to `shared_keys: 19`.
2. Run `python3 scripts/validate_records.py`. It must fail, name the
   file, and say the pinned evidence says 18, with the command to
   regenerate the block.
3. Restore the value (or delete the copy) and run it again. It
   passes.

## 6. Optional: LinkML, as CI runs it

```bash
pip install "linkml>=1.9,<2"
linkml-lint schema/missing_link.yaml
linkml-validate -s schema/missing_link.yaml -C MissingLinkRecord records/state-identifiers/*.yaml
linkml-validate -s schema/missing_link.yaml -C MissingLinkRecord tests/fixtures/bad_record_linkml.yaml
```

The first two should report no problems; the last must fail.

## 7. Optional: the live checks

These need the network and are never run by CI. Each one settles a
value that is still `to_be_confirmed`, and saves its result beside
the query:

```bash
python3 scripts/kgf_live.py sparql evidence/states-geoconnex-ruralkg/ruralkg_state_codes.rq
python3 scripts/kgf_live.py sparql evidence/states-geoconnex-ruralkg/witness_state_fips_count.rq
python3 scripts/kgf_live.py sparql evidence/states-ruralkg-spatialkg/witness_state_count.rq
```

These finish the RuralKG state records: which 56 state codes RuralKG
holds, and how many it shares with GeoConnex and with SpatialKG. The
earlier checks (the two witness counts, 52 and 18, and the RuralKG
predicate census) were run on 2026-11-28 and are saved under
`evidence/`. Update the records from what these return, re-run steps
1 to 4, and commit the saved `.csv` and `live_log.jsonl` files with
them.

## 8. Try the skill

Start a Claude session in this folder and type:

```
/research US state identifiers across the federation
```

It should find the same nine pairs and report that the records are
up to date, listing what is still `to_be_confirmed`.
