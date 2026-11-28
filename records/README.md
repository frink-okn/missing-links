# Records

One YAML file per federation connection problem. Group records by
topic in a folder, for example `state-identifiers/`.

A record is a draft until a reviewer accepts it. Its `status`
says where it stands: `open`, `under_review`, `accepted`, or
`rejected`.

Do not invent a value. If a namespace, an example identifier, or a
count is not verified yet, write `to_be_confirmed` and add a note
saying what still needs checking.

Every record carries a `connection_map` block: what the crosswalk
catalog and the computed connection map in `data/` say about the
pair. Generate it, do not write it:

```bash
python3 scripts/connection_map.py pair geoconnex sockg --scheme state_FIPS --yaml
```

Queries a record cites live under `evidence/<record id>/`, or in
`data/live/` when they come from the saved live audit.
