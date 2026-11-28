"""Pin connection-map evidence into data/, so records can cite it.

This is run by hand, on a machine that has the saved connection-map
outputs. It is never run by GitHub Actions, and it makes no network
calls. It reads:

- a connection-map run directory, for example
  okn_connection_map/runs/2026-10-15c (map.json, plan.json,
  keysets_state.json, profile.json, keys/*.txt.gz)
- the NewAnalysis directory (live_catalog_2026-11-18,
  ablation_release_2026-11-19)

and writes small, reviewable files under data/, with the SHA-256 of
every input in data/sources.json, so a reviewer can check that the
pinned copy matches the original.

Usage:
    python3 scripts/snapshot_connection_map.py \
        --run PATH/TO/runs/2026-10-15c \
        --new-analysis PATH/TO/NewAnalysis \
        [--key-schemes state_FIPS] [--out data]

Python standard library only.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import shutil
from pathlib import Path

MAP_LABEL = "map-{run}"
CATALOG_DIR = "live_catalog_2026-11-18"
ABLATION_DIR = "ablation_release_2026-11-19"
CATALOG_ID = "catalog-2026-11-18"
LIVE_ID = "live-2026-11-18"
ABLATION_ID = "ablation-2026-11-19"

CATALOG_FIELDS = (
    "id", "left_kg", "right_kg", "bridge_kg", "shared_key", "key_namespace",
    "left_predicate", "right_predicate", "iri_normalization", "verified_count",
    "skeleton_verified", "skeleton_query",
)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=False) + "\n",
                    encoding="utf-8", newline="\n")


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def snapshot_catalog(new_analysis: Path, out: Path, sources: dict) -> None:
    src = new_analysis / CATALOG_DIR / "current_crosswalks.json"
    manifest = json.loads((new_analysis / CATALOG_DIR / "snapshot_manifest.json").read_text(encoding="utf-8"))
    cat = json.loads(src.read_text(encoding="utf-8"))
    entries = [{k: e.get(k) for k in CATALOG_FIELDS} for e in cat["verified_crosswalks"]]
    non_joins = [
        {k: e.get(k) for k in ("kg", "left_kg", "right_kg", "attempted_key", "result", "diagnosis")
         if e.get(k) is not None}
        for e in cat.get("known_non_joins", [])
    ]
    write_json(out / "catalog" / f"{CATALOG_ID}.json", {
        "snapshot": CATALOG_ID,
        "description": "MCP-OKN verified crosswalk catalog, frozen copy (pair-level fields only).",
        "catalog_url": manifest.get("catalog_url"),
        "catalog_commit": manifest.get("catalog_last_file_commit"),
        "catalog_verified_on": cat.get("verified_on"),
        "verified_crosswalks": entries,
        "known_non_joins": non_joins,
    })
    sources[CATALOG_ID] = {
        "kind": "crosswalk catalog",
        "origin": f"NewAnalysis/{CATALOG_DIR}/current_crosswalks.json",
        "sha256": sha256(src),
        "catalog_url": manifest.get("catalog_url"),
        "catalog_commit": manifest.get("catalog_last_file_commit"),
        "catalog_verified_on": cat.get("verified_on"),
        "retrieved": "2026-11-18",
    }


def snapshot_map(run: Path, out: Path, key_schemes: list[str], sources: dict) -> str:
    label = MAP_LABEL.format(run=run.name)
    m = json.loads((run / "map.json").read_text(encoding="utf-8"))
    plan = json.loads((run / "plan.json").read_text(encoding="utf-8"))
    ks = json.loads((run / "keysets_state.json").read_text(encoding="utf-8"))["endpoints"]
    profile = json.loads((run / "profile.json").read_text(encoding="utf-8"))

    endpoints = []
    for e in plan["endpoints"]:
        st = ks.get(e["id"], {})
        endpoints.append({
            "id": e["id"], "graph": e["graph"], "hints": e.get("hints", []),
            "crosswalks": e.get("crosswalks", []), "fragment": e.get("fragment"),
            "status": st.get("status"), "scheme_keys": st.get("schemes", {}),
        })

    keys: dict[str, dict[str, list[str]]] = {}
    for scheme in key_schemes:
        per_graph: dict[str, set[str]] = {}
        for e in plan["endpoints"]:
            if scheme not in e.get("hints", []):
                continue
            p = run / "keys" / f"{e['id']}.txt.gz"
            if not p.exists():
                continue
            with gzip.open(p, "rt", encoding="utf-8") as f:
                vals = {line.strip().split(":", 1)[1] for line in f if line.startswith(scheme + ":")}
            per_graph.setdefault(e["graph"], set()).update(vals)
        keys[scheme] = {g: sorted(v) for g, v in sorted(per_graph.items())}

    releases = {
        g: {
            "kgf_version": r.get("kgf_version"),
            "federation_version": (r.get("federation") or {}).get("version"),
            "federation_last_updated": (r.get("federation") or {}).get("last_updated"),
            "triples": r.get("triples"),
            "kgf_namespaces": [
                {k: n.get(k) for k in ("prefix", "namespace", "distinct_iris")}
                for n in (r.get("namespaces") or [])
            ],
        }
        for g, r in sorted(profile["graphs"].items())
    }

    graphs = sorted(m["graphs"]) if isinstance(m["graphs"], dict) else sorted(m["graphs"])
    write_json(out / "map" / f"{label}.json", {
        "snapshot": label,
        "description": "Computed connection map: direct shared-key overlaps per pair and scheme.",
        "profiled_at": profile.get("at"),
        "graphs": graphs,
        "direct": sorted(m["direct"], key=lambda d: (d["scheme"], d["a"], d["b"])),
        "endpoints": endpoints,
        "keys": keys,
        "releases": releases,
    })
    sources[label] = {
        "kind": "computed connection map",
        "origin": f"okn_connection_map/runs/{run.name}",
        "sha256": {name: sha256(run / name) for name in
                   ("map.json", "plan.json", "keysets_state.json", "profile.json")},
        "profiled_at": profile.get("at"),
        "key_schemes_exported": key_schemes,
    }
    return label


def snapshot_ablation(new_analysis: Path, out: Path, sources: dict) -> None:
    base = new_analysis / ABLATION_DIR
    cov = base / "pair_scheme_coverage.csv"
    eps = base / "endpoint_status_change.csv"
    rows = read_csv(cov)
    for r in rows:
        for k in ("raw_exact_keys", "canonical_direct_keys"):
            r[k] = int(r[k]) if r.get(k, "").strip() not in ("",) else None
    write_json(out / "ablation" / f"{ABLATION_ID}.json", {
        "snapshot": ABLATION_ID,
        "description": "November re-extraction: shared keys per pair and scheme, raw and canonical, "
                       "and each endpoint's October vs November status.",
        "pair_scheme_coverage": rows,
        "endpoint_status": read_csv(eps),
    })
    sources[ABLATION_ID] = {
        "kind": "re-extraction (ablation)",
        "origin": f"NewAnalysis/{ABLATION_DIR}",
        "sha256": {cov.name: sha256(cov), eps.name: sha256(eps)},
    }


def snapshot_live(new_analysis: Path, out: Path, sources: dict) -> None:
    base = new_analysis / CATALOG_DIR
    fate = base / "candidate_route_fate.csv"
    logs = [base / "live_query_log.jsonl", base / "optimized_witness_log.jsonl"]
    log_rows = []
    for p in logs:
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    rec["log"] = p.name
                    log_rows.append(rec)
    qdir = out / "live" / LIVE_ID / "queries"
    if qdir.exists():
        shutil.rmtree(qdir)
    qdir.mkdir(parents=True)
    for q in sorted((base / "queries").glob("*.rq")):
        # Normalise line endings so the copy is identical on every platform.
        text = q.read_bytes().decode("utf-8").replace("\r\n", "\n")
        (qdir / q.name).write_text(text, encoding="utf-8", newline="\n")
    write_json(out / "live" / LIVE_ID / "live.json", {
        "snapshot": LIVE_ID,
        "description": "Live audit against the federation SPARQL endpoint: route fate for "
                       "candidate routes outside the catalog, and every live request.",
        "federation_endpoint": "https://apps.okn.us/federation/sparql",
        "route_fate": read_csv(fate),
        "requests": log_rows,
    })
    sources[LIVE_ID] = {
        "kind": "live query audit",
        "origin": f"NewAnalysis/{CATALOG_DIR}",
        "sha256": {p.name: sha256(p) for p in [fate, *logs] if p.exists()},
        "queries_copied": len(list(qdir.glob("*.rq"))),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", required=True, type=Path)
    ap.add_argument("--new-analysis", required=True, type=Path)
    ap.add_argument("--key-schemes", nargs="*", default=["state_FIPS"])
    ap.add_argument("--out", default="data")
    args = ap.parse_args(argv)
    out = Path(__file__).resolve().parent.parent / args.out
    sources: dict = {}
    snapshot_catalog(args.new_analysis, out, sources)
    label = snapshot_map(args.run, out, args.key_schemes, sources)
    snapshot_ablation(args.new_analysis, out, sources)
    snapshot_live(args.new_analysis, out, sources)
    write_json(out / "sources.json", {
        "note": "Pinned evidence. Regenerate with scripts/snapshot_connection_map.py; "
                "never edit these files by hand.",
        "default_snapshots": {"catalog": CATALOG_ID, "map": label,
                              "ablation": ABLATION_ID, "live": LIVE_ID},
        "sources": sources,
    })
    print(f"Wrote pinned evidence to {out}: {', '.join(sources)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
