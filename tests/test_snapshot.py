"""The snapshot script, on small synthetic inputs shaped like the real ones."""
from __future__ import annotations

import csv
import gzip
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import _util  # noqa: F401
import connection_map as cm
import snapshot_connection_map as snap


def write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj), encoding="utf-8")


def write_csv(p: Path, rows: list[dict]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


class Snapshot(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            run = t / "runs" / "2099-01-01"
            na = t / "NewAnalysis"
            write(run / "map.json", {"graphs": {"g1": {}, "g2": {}},
                                     "direct": [{"a": "g1", "b": "g2", "scheme": "state_FIPS", "shared": 2}]})
            write(run / "plan.json", {"endpoints": [
                {"id": "e1", "graph": "g1", "hints": ["state_FIPS"], "crosswalks": ["X1"], "fragment": "F1"},
                {"id": "e2", "graph": "g2", "hints": ["state_FIPS"], "crosswalks": ["X1"], "fragment": "F2"}]})
            write(run / "keysets_state.json", {"endpoints": {"e1": {"status": "ok", "schemes": {"state_FIPS": 3}},
                                                             "e2": {"status": "ok", "schemes": {"state_FIPS": 2}}}})
            write(run / "profile.json", {"at": "2099-01-01T00:00:00+00:00", "graphs": {
                "g1": {"kgf_version": "v1", "federation": {"version": "v1"}, "triples": 10, "namespaces": []},
                "g2": {"kgf_version": "v2", "federation": None, "triples": 5, "namespaces": [
                    {"prefix": "p", "namespace": "https://g2.example/", "distinct_iris": 2}]}}})
            for eid, keys in (("e1", ["01", "02", "72"]), ("e2", ["01", "02"])):
                (run / "keys").mkdir(exist_ok=True)
                with gzip.open(run / "keys" / f"{eid}.txt.gz", "wt", encoding="utf-8") as f:
                    f.write("".join(f"state_FIPS:{k}\n" for k in keys) + "county_FIPS:01001\n")
            cat = na / "live_catalog_2026-11-18"
            write(cat / "current_crosswalks.json", {"verified_on": "2099-01-01", "verified_crosswalks": [
                {"id": "X1", "left_kg": "g1", "right_kg": "g2", "shared_key": "state_FIPS",
                 "key_namespace": "https://g2.example/{FIPS2}", "verified_count": 2,
                 "skeleton_verified": True, "skeleton_query": "SELECT 1 {}", "extra": "dropped"}],
                "known_non_joins": [{"kg": "g1", "attempted_key": "k", "result": 0, "diagnosis": "d"}]})
            write(cat / "snapshot_manifest.json", {"catalog_url": "https://x", "catalog_last_file_commit": "abc"})
            write_csv(cat / "candidate_route_fate.csv", [{
                "pair": "g1|g2", "left_kg": "g1", "right_kg": "g2", "scheme": "state_FIPS",
                "current_tool_status": "unknown", "refusal_basis": "", "sample_key": "state_FIPS:01",
                "validation_status": "found+found"}])
            (cat / "live_query_log.jsonl").write_text(json.dumps({"name": "q1", "query_file": "queries/q1.rq",
                                                                  "pair": "g1|g2", "scheme": "state_FIPS"}) + "\n",
                                                      encoding="utf-8")
            (cat / "queries").mkdir()
            (cat / "queries" / "q1.rq").write_text("SELECT 1 {}", encoding="utf-8")
            abl = na / "ablation_release_2026-11-19"
            write_csv(abl / "pair_scheme_coverage.csv", [{"graph_a": "g1", "graph_b": "g2", "scheme": "state_FIPS",
                                                          "raw_exact_keys": "0", "canonical_direct_keys": "2"}])
            write_csv(abl / "endpoint_status_change.csv", [{"endpoint_id": "e1", "graph": "g1"}])

            out = t / "data"
            with redirect_stdout(io.StringIO()):
                self.assertEqual(snap.main(["--run", str(run), "--new-analysis", str(na), "--out", str(out)]), 0)

            s = cm.load(out)
            self.assertEqual(s.map_id, "map-2099-01-01")
            self.assertEqual(s.keys("state_FIPS"), {"g1": ["01", "02", "72"], "g2": ["01", "02"]})
            self.assertNotIn("extra", s.catalog["verified_crosswalks"][0])
            b = s.expected_connection_map("g1", "g2", "state_FIPS")
            self.assertEqual(b["finding"], "cataloged")
            self.assertEqual(b["november"]["canonical_direct_keys"], 2)
            self.assertEqual(b["live_witness"]["result"], "found+found")
            self.assertEqual(b["catalog"]["tool_status"], "unknown")
            self.assertNotIn("refusal_basis", b["catalog"])
            self.assertTrue((out / "live" / "live-2026-11-18" / "queries" / "q1.rq").is_file())
            src = json.loads((out / "sources.json").read_text(encoding="utf-8"))
            self.assertEqual(len(src["sources"]["catalog-2026-11-18"]["sha256"]), 64)
            self.assertIn("https://g2.example/", s.kgf_namespaces("g2"))


if __name__ == "__main__":
    unittest.main()
