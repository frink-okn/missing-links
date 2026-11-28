# Evidence

One folder per record, named by the record id. It holds the queries
a record cites that are not already in `data/live/`: a catalog
entry's own count query (exported with
`scripts/connection_map.py export-catalog-query`), or a new bounded
query written during research.

A query that has been run live with `scripts/kgf_live.py sparql`
has its result beside it (`<name>.csv`) and a log line in
`live_log.jsonl`. A query with no result beside it has not been run
yet; its header says what result is expected and the command to
run it.
