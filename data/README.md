# Pinned evidence

A small, read-only copy of the federation evidence that records
cite, so that what a record says about a pair can be checked by
anyone, offline, and in CI. `sources.json` names each snapshot,
where it came from, and the SHA-256 of the original files.

| Folder | Snapshot | What it is |
|---|---|---|
| `catalog/` | `catalog-2026-11-18` | The MCP-OKN verified crosswalk catalog (commit `e302685`, verified_on 2026-11-09), pair-level fields only: "what the crosswalks say". |
| `map/` | `map-2026-10-15c` | The computed connection map: shared keys per pair and scheme, each endpoint's query fragment, the state_FIPS key sets, and each graph's KGF release and KGF namespace inventory. |
| `ablation/` | `ablation-2026-11-19` | The November re-extraction: raw and canonical shared keys per pair, and each endpoint's status. |
| `live/` | `live-2026-11-18` | The live audit: route fate for routes outside the catalog, every live request with its response, and the query files. |

Read it with `scripts/connection_map.py`. Never edit these files by
hand: regenerate them with

```bash
python3 scripts/snapshot_connection_map.py \
    --run PATH/TO/okn_connection_map/runs/2026-10-15c \
    --new-analysis PATH/TO/okn_connection_map/NewAnalysis
```

Note that the values in a connection-map run's `raw/` files have
already been rewritten by the catalog's BIND patterns. They are not
a graph's native identifiers, so they are not copied here.
