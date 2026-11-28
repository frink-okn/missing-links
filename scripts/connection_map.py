"""Read the pinned connection-map evidence in data/.

One module, used three ways:

- by the /research skill, to see what the federation evidence says
  about an identifier scheme or a pair of graphs;
- by scripts/validate_records.py, to check that a record's
  connection_map block says exactly what the pinned evidence says;
- by scripts/build_views.py, to show that evidence on record pages.

No network calls. Python standard library only.

Usage:
    python3 scripts/connection_map.py graphs
    python3 scripts/connection_map.py schemes
    python3 scripts/connection_map.py scheme state_FIPS
    python3 scripts/connection_map.py pair geoconnex sockg --scheme state_FIPS [--yaml]
    python3 scripts/connection_map.py keys state_FIPS [GRAPH ...]
    python3 scripts/connection_map.py export-catalog-query ENTRY_ID --out evidence/RECORD_ID
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPECIAL_NAMESPACES = {"to_be_confirmed", "none"}
FINDINGS = {
    "cataloged": "The catalog has a verified entry for this scheme and the computed map finds shared keys.",
    "uncataloged_route": "The computed map finds shared keys, but the catalog has no entry for this scheme.",
    "catalog_only": "The catalog has an entry, but the computed map finds no shared identifier keys.",
    "no_evidence": "Neither the catalog nor the computed map has anything for this pair and scheme.",
}


class Snapshot:
    """The pinned evidence: catalog, computed map, November re-extraction, live audit."""

    def __init__(self, data_dir: Path):
        self.dir = data_dir
        sources = json.loads((data_dir / "sources.json").read_text(encoding="utf-8"))
        self.sources = sources
        d = sources["default_snapshots"]
        self.catalog_id, self.map_id = d["catalog"], d["map"]
        self.ablation_id, self.live_id = d["ablation"], d["live"]
        self.catalog = self._load("catalog", self.catalog_id)
        self.map = self._load("map", self.map_id)
        self.ablation = self._load("ablation", self.ablation_id)
        self.live = json.loads((data_dir / "live" / self.live_id / "live.json").read_text(encoding="utf-8"))

    def _load(self, kind: str, sid: str) -> dict:
        return json.loads((self.dir / kind / f"{sid}.json").read_text(encoding="utf-8"))

    # ---- graphs -------------------------------------------------------
    def graph_names(self) -> set[str]:
        names = set(self.map["graphs"])
        for e in self.catalog["verified_crosswalks"]:
            names.update(x for x in (e.get("left_kg"), e.get("right_kg"), e.get("bridge_kg")) if x)
        return names

    def release(self, graph: str) -> dict:
        return self.map["releases"].get(graph, {})

    # ---- per pair -----------------------------------------------------
    def catalog_entries(self, a: str, b: str, scheme: str | None = None) -> list[dict]:
        pair = {a, b}
        out = [e for e in self.catalog["verified_crosswalks"]
               if {e.get("left_kg"), e.get("right_kg")} == pair]
        if scheme is not None:
            out = [e for e in out if e.get("shared_key") == scheme]
        return sorted(out, key=lambda e: e["id"])

    def computed_shared(self, a: str, b: str, scheme: str) -> int | None:
        for d in self.map["direct"]:
            if {d["a"], d["b"]} == {a, b} and d["scheme"] == scheme:
                return d["shared"]
        return None

    def november(self, a: str, b: str, scheme: str) -> dict | None:
        for r in self.ablation["pair_scheme_coverage"]:
            if {r["graph_a"], r["graph_b"]} == {a, b} and r["scheme"] == scheme:
                return {"raw_exact_keys": r["raw_exact_keys"],
                        "canonical_direct_keys": r["canonical_direct_keys"]}
        return None

    def route_fate(self, a: str, b: str, scheme: str) -> dict | None:
        for r in self.live["route_fate"]:
            if {r["left_kg"], r["right_kg"]} == {a, b} and r["scheme"] == scheme:
                return r
        return None

    def saved_queries(self, a: str, b: str, scheme: str | None = None) -> list[str]:
        """Repo paths of saved live queries that touch this pair."""
        qdir = self.dir / "live" / self.live_id / "queries"
        ids = {e["id"] for e in self.catalog_entries(a, b, scheme)}
        out = []
        for req in self.live["requests"]:
            qf = req.get("query_file")
            if not qf:
                continue
            pair = req.get("pair", "")
            hit = req.get("id") in ids or (
                set(pair.split("|")) == {a, b} and (scheme is None or req.get("scheme") == scheme))
            if hit:
                p = qdir / Path(qf).name
                if p.exists():
                    out.append(str(p.relative_to(ROOT)).replace("\\", "/"))
        return sorted(set(out))

    def expected_connection_map(self, a: str, b: str, scheme: str) -> dict:
        """The connection_map block a record for this pair and scheme must carry."""
        entries = self.catalog_entries(a, b, scheme)
        others = [e["id"] for e in self.catalog_entries(a, b) if e.get("shared_key") != scheme]
        shared = self.computed_shared(a, b, scheme)
        nov = self.november(a, b, scheme)
        fate = self.route_fate(a, b, scheme)
        if entries and shared:
            finding = "cataloged"
        elif shared:
            finding = "uncataloged_route"
        elif entries:
            finding = "catalog_only"
        else:
            finding = "no_evidence"
        catalog: dict = {
            "snapshot": self.catalog_id,
            "entries": [{"id": e["id"], "verified_count": e.get("verified_count"),
                         "skeleton_verified": bool(e.get("skeleton_verified"))} for e in entries],
            "other_entries_for_pair": others,
        }
        if fate:
            catalog["tool_status"] = fate["current_tool_status"]
            if fate.get("refusal_basis"):
                catalog["refusal_basis"] = fate["refusal_basis"]
        block: dict = {
            "scheme": scheme,
            "finding": finding,
            "catalog": catalog,
            "computed": {"snapshot": self.map_id, "shared_keys": shared},
            "november": ({"snapshot": self.ablation_id, **nov} if nov else None),
        }
        if fate:
            block["live_witness"] = {
                "snapshot": self.live_id,
                "sample_key": fate["sample_key"],
                "result": fate["validation_status"],
            }
        return block

    def scheme_pairs(self, scheme: str) -> list[tuple[str, str]]:
        pairs = set()
        for d in self.map["direct"]:
            if d["scheme"] == scheme:
                pairs.add(tuple(sorted((d["a"], d["b"]))))
        for e in self.catalog["verified_crosswalks"]:
            if e.get("shared_key") == scheme and e.get("left_kg") and e.get("right_kg"):
                pairs.add(tuple(sorted((e["left_kg"], e["right_kg"]))))
        for r in self.ablation["pair_scheme_coverage"]:
            if r["scheme"] == scheme:
                pairs.add(tuple(sorted((r["graph_a"], r["graph_b"]))))
        return sorted(pairs)

    def scheme_graphs(self, scheme: str) -> dict[str, dict]:
        """Graphs with an endpoint for this scheme, and their key counts."""
        out: dict[str, dict] = {}
        for e in self.map["endpoints"]:
            if scheme in e.get("hints", []):
                g = out.setdefault(e["graph"], {"endpoints": [], "max_keys": 0})
                n = (e.get("scheme_keys") or {}).get(scheme, 0)
                g["endpoints"].append({"id": e["id"], "status": e.get("status"), "keys": n,
                                       "crosswalks": e.get("crosswalks", [])})
                g["max_keys"] = max(g["max_keys"], n)
        return dict(sorted(out.items()))

    def keys(self, scheme: str) -> dict[str, list[str]]:
        return self.map.get("keys", {}).get(scheme, {})

    # ---- namespaces ---------------------------------------------------
    def namespace_texts(self, graph: str) -> list[str]:
        """Every pinned text that describes how this graph spells identifiers."""
        texts: list[str] = []
        for e in self.catalog["verified_crosswalks"]:
            if graph in (e.get("left_kg"), e.get("right_kg"), e.get("bridge_kg")):
                texts.extend(str(e.get(k) or "") for k in
                             ("key_namespace", "iri_normalization", "skeleton_query",
                              "left_predicate", "right_predicate"))
        for e in self.map["endpoints"]:
            if e["graph"] == graph:
                texts.append(e.get("fragment") or "")
        return texts

    def kgf_namespaces(self, graph: str) -> list[str]:
        return [n["namespace"] for n in self.release(graph).get("kgf_namespaces", [])]


def load(data_dir: Path | None = None) -> Snapshot:
    return Snapshot(data_dir or ROOT / "data")


def to_yaml(block: dict, indent: int = 0) -> str:
    """Small YAML writer for the connection_map block (stable key order)."""
    pad = "  " * indent
    lines = []
    for k, v in block.items():
        if isinstance(v, dict):
            lines.append(f"{pad}{k}:")
            lines.append(to_yaml(v, indent + 1))
        elif isinstance(v, list):
            if not v:
                lines.append(f"{pad}{k}: []")
            elif all(isinstance(x, dict) for x in v):
                lines.append(f"{pad}{k}:")
                for x in v:
                    sub = to_yaml(x, indent + 2).splitlines()
                    lines.append(f"{pad}  - {sub[0].strip()}")
                    lines.extend(sub[1:])
            else:
                lines.append(f"{pad}{k}: [{', '.join(str(x) for x in v)}]")
        elif v is None:
            lines.append(f"{pad}{k}: null")
        elif isinstance(v, bool):
            lines.append(f"{pad}{k}: {'true' if v else 'false'}")
        else:
            lines.append(f"{pad}{k}: {v}")
    return "\n".join(lines)


# ---- CLI ---------------------------------------------------------------
def cmd_graphs(s: Snapshot, args) -> None:
    for g in sorted(s.graph_names()):
        r = s.release(g)
        print(f"{g:<28} kgf {r.get('kgf_version') or '?':<8} federation {r.get('federation_version') or '?'}")


def cmd_schemes(s: Snapshot, args) -> None:
    from collections import Counter
    cat = Counter(e.get("shared_key") for e in s.catalog["verified_crosswalks"] if e.get("shared_key"))
    mp = Counter(d["scheme"] for d in s.map["direct"])
    print(f"{'scheme':<40} {'catalog entries':>15} {'map pairs':>10}")
    for sc in sorted(set(cat) | set(mp), key=lambda x: (-(cat[x] + mp[x]), x)):
        print(f"{sc:<40} {cat[sc]:>15} {mp[sc]:>10}")


def cmd_scheme(s: Snapshot, args) -> None:
    sc = args.scheme
    print(f"Graphs with a {sc} endpoint in {s.map_id}:")
    for g, info in s.scheme_graphs(sc).items():
        st = ", ".join(f"{e['id']} {e['status']} {e['keys']}" for e in info["endpoints"])
        print(f"  {g:<20} up to {info['max_keys']} keys  [{st}]")
    print(f"\nPairs for {sc} (catalog {s.catalog_id}, map {s.map_id}, november {s.ablation_id}):")
    print(f"  {'pair':<30} {'finding':<18} {'catalog':<40} {'map':>5} {'nov':>5}  tool")
    for a, b in s.scheme_pairs(sc):
        blk = s.expected_connection_map(a, b, sc)
        cat = ", ".join(f"{e['id']}={e['verified_count']}" for e in blk["catalog"]["entries"]) or "-"
        nov = blk["november"]["canonical_direct_keys"] if blk["november"] else "-"
        print(f"  {a + ' x ' + b:<30} {blk['finding']:<18} {cat:<40} "
              f"{str(blk['computed']['shared_keys'] or '-'):>5} {str(nov):>5}  "
              f"{blk['catalog'].get('tool_status', '')}")


def cmd_pair(s: Snapshot, args) -> None:
    a, b, sc = args.a, args.b, args.scheme
    unknown = [g for g in (a, b) if g not in s.graph_names()]
    if unknown:
        sys.exit(f"Unknown graph(s): {', '.join(unknown)}. Run 'graphs' to list them.")
    blk = s.expected_connection_map(a, b, sc)
    if args.yaml:
        lines = to_yaml(blk, 2).splitlines()
        print("connection_map:")
        print("  - " + lines[0].strip())
        print("\n".join(lines[1:]))
        return
    print(json.dumps(blk, indent=1))
    print(f"\nFinding: {FINDINGS[blk['finding']]}")
    for e in s.catalog_entries(a, b, sc):
        print(f"\nCatalog {e['id']}:\n  key_namespace: {e.get('key_namespace')}\n"
              f"  iri_normalization: {e.get('iri_normalization')}")
    for g in (a, b):
        print(f"\n{g}: release {s.release(g).get('kgf_version')}, KGF namespaces: "
              f"{', '.join(s.kgf_namespaces(g)[:8]) or 'none listed'}")
    qs = s.saved_queries(a, b, sc)
    print("\nSaved live queries:" + ("".join(f"\n  {q}" for q in qs) if qs else " none"))


def cmd_keys(s: Snapshot, args) -> None:
    k = s.keys(args.scheme)
    if not k:
        sys.exit(f"No pinned keys for {args.scheme}. Re-run the snapshot with --key-schemes {args.scheme}.")
    graphs = args.graphs or sorted(k)
    for g in graphs:
        print(f"{g:<20} {len(k.get(g, []))} keys: {' '.join(k.get(g, []))}")
    if len(graphs) >= 2:
        print()
        for i, a in enumerate(graphs):
            for b in graphs[i + 1:]:
                A, B = set(k.get(a, [])), set(k.get(b, []))
                print(f"{a} x {b}: shared {len(A & B)}; only {a}: {sorted(A - B)}; only {b}: {sorted(B - A)}")


def cmd_export(s: Snapshot, args) -> None:
    e = next((e for e in s.catalog["verified_crosswalks"] if e["id"] == args.entry), None)
    if e is None or not e.get("skeleton_query"):
        sys.exit(f"No catalog entry with a skeleton query: {args.entry}")
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"catalog_{e['id']}.rq"
    p.write_text(
        f"# Skeleton query of catalog entry {e['id']} ({s.catalog_id}, commit "
        f"{s.catalog.get('catalog_commit')}).\n# Catalog verified_count: {e.get('verified_count')}.\n"
        f"# Run against https://apps.okn.us/federation/sparql\n" + e["skeleton_query"].rstrip() + "\n",
        encoding="utf-8", newline="\n")
    print((p.relative_to(ROOT) if p.is_relative_to(ROOT) else p).as_posix())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Read the pinned connection-map evidence.")
    ap.add_argument("--data", type=Path, default=None, help="data directory (default: data/)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("graphs")
    sub.add_parser("schemes")
    p = sub.add_parser("scheme"); p.add_argument("scheme")
    p = sub.add_parser("pair"); p.add_argument("a"); p.add_argument("b")
    p.add_argument("--scheme", required=True); p.add_argument("--yaml", action="store_true")
    p = sub.add_parser("keys"); p.add_argument("scheme"); p.add_argument("graphs", nargs="*")
    p = sub.add_parser("export-catalog-query"); p.add_argument("entry"); p.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    s = load(args.data)
    {"graphs": cmd_graphs, "schemes": cmd_schemes, "scheme": cmd_scheme, "pair": cmd_pair, "keys": cmd_keys,
     "export-catalog-query": cmd_export}[args.cmd](s, args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
