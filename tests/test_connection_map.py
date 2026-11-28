"""The pinned evidence and the lookup that reads it."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import yaml

from _util import ROOT, SNAP, cm


class PinnedData(unittest.TestCase):
    def test_sources_list_every_snapshot(self):
        src = json.loads((ROOT / "data" / "sources.json").read_text(encoding="utf-8"))
        for kind, sid in src["default_snapshots"].items():
            self.assertIn(sid, src["sources"], kind)

    def test_catalog_is_the_pinned_commit(self):
        self.assertEqual(SNAP.catalog["catalog_commit"], "e3026853fa2cab13b1e303cdd0a59798898ebe23")
        self.assertEqual(len(SNAP.catalog["verified_crosswalks"]), 272)
        src = json.loads((ROOT / "data" / "sources.json").read_text(encoding="utf-8"))
        # The same hash the live audit's own snapshot_manifest.json records.
        self.assertEqual(src["sources"]["catalog-2026-11-18"]["sha256"],
                         "73409dd7f79e5a8cd757fe57c3b9f251f69ee2605a942148747fd20352f999d1")

    def test_live_queries_copied(self):
        qdir = ROOT / "data" / "live" / SNAP.live_id / "queries"
        self.assertTrue((qdir / "candidate_geoconnex_sockg_state_FIPS_left.rq").is_file())
        self.assertGreater(len(list(qdir.glob("*.rq"))), 100)


class StateFips(unittest.TestCase):
    def test_pairs_and_findings(self):
        got = {p: SNAP.expected_connection_map(*p, "state_FIPS")["finding"]
               for p in SNAP.scheme_pairs("state_FIPS")}
        self.assertEqual(got, {
            ("geoconnex", "sockg"): "uncataloged_route",
            ("geoconnex", "spatialkg"): "cataloged",
            ("geoconnex", "spoke-okn"): "uncataloged_route",
            ("sockg", "spatialkg"): "uncataloged_route",
            ("sockg", "spoke-okn"): "cataloged",
            ("spatialkg", "spoke-okn"): "cataloged",
            ("spatialkg", "sudokn"): "catalog_only",
        })

    def test_catalog_state_entries(self):
        ids = sorted(e["id"] for e in SNAP.catalog["verified_crosswalks"] if e["shared_key"] == "state_FIPS")
        self.assertEqual(ids, ["K4-state-fips", "K5-state-fips", "L3-state-fips-geoconnex-spatialkg",
                               "SU1-state-sudokn-spatialkg"])

    def test_pair_is_order_independent(self):
        self.assertEqual(SNAP.expected_connection_map("geoconnex", "sockg", "state_FIPS"),
                         SNAP.expected_connection_map("sockg", "geoconnex", "state_FIPS"))

    def test_geoconnex_sockg_block(self):
        b = SNAP.expected_connection_map("geoconnex", "sockg", "state_FIPS")
        self.assertEqual(b["catalog"]["entries"], [])
        self.assertEqual(b["catalog"]["tool_status"], "known_non_join")
        self.assertEqual(b["catalog"]["refusal_basis"], "single_graph_inherited")
        self.assertEqual(b["computed"]["shared_keys"], 18)
        self.assertEqual(b["november"]["raw_exact_keys"], 0)
        self.assertEqual(b["november"]["canonical_direct_keys"], 18)
        self.assertEqual(b["live_witness"]["result"], "found+found")

    def test_ruralkg_has_no_state_evidence(self):
        self.assertNotIn("ruralkg", SNAP.scheme_graphs("state_FIPS"))
        b = SNAP.expected_connection_map("geoconnex", "ruralkg", "state_FIPS")
        self.assertEqual(b["finding"], "no_evidence")
        self.assertIsNone(b["november"])
        self.assertNotIn("live_witness", b)

    def test_puerto_rico_and_territories(self):
        k = {g: set(v) for g, v in SNAP.keys("state_FIPS").items()}
        self.assertEqual(k["spoke-okn"] - k["spatialkg"], {"72"})
        self.assertEqual(k["geoconnex"] - k["spatialkg"], {"60", "66", "69", "72", "78"})
        self.assertEqual(len(k["spatialkg"]), 51)
        self.assertLessEqual(k["sockg"], k["spatialkg"])

    def test_unknown_scheme_is_empty(self):
        self.assertEqual(SNAP.scheme_pairs("no_such_scheme"), [])


class Cli(unittest.TestCase):
    def run_cli(self, *args) -> str:
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(cm.main(list(args)), 0)
        return buf.getvalue()

    def test_yaml_output_round_trips(self):
        out = self.run_cli("pair", "geoconnex", "sockg", "--scheme", "state_FIPS", "--yaml")
        parsed = yaml.safe_load(out)["connection_map"]
        self.assertEqual(parsed, [SNAP.expected_connection_map("geoconnex", "sockg", "state_FIPS")])

    def test_yaml_round_trips_for_every_state_pair(self):
        for a, b in SNAP.scheme_pairs("state_FIPS") + [("geoconnex", "ruralkg")]:
            out = self.run_cli("pair", a, b, "--scheme", "state_FIPS", "--yaml")
            self.assertEqual(yaml.safe_load(out)["connection_map"][0],
                             SNAP.expected_connection_map(a, b, "state_FIPS"), (a, b))

    def test_scheme_table(self):
        out = self.run_cli("scheme", "state_FIPS")
        self.assertIn("geoconnex x sockg", out)
        self.assertIn("uncataloged_route", out)

    def test_schemes_and_graphs(self):
        self.assertIn("state_FIPS", self.run_cli("schemes"))
        self.assertIn("spoke-okn", self.run_cli("graphs"))

    def test_unknown_graph_is_refused(self):
        with self.assertRaises(SystemExit):
            with redirect_stdout(io.StringIO()):
                cm.main(["pair", "geoconnex", "notagraph", "--scheme", "state_FIPS"])

    def test_export_catalog_query(self):
        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stdout(io.StringIO()):
                cm.main(["export-catalog-query", "L3-state-fips-geoconnex-spatialkg", "--out", tmp])
            q = (Path(tmp) / "catalog_L3-state-fips-geoconnex-spatialkg.rq").read_text(encoding="utf-8")
            self.assertIn("COUNT(DISTINCT ?fips)", q)
            self.assertIn("verified_count: 51", q)


if __name__ == "__main__":
    unittest.main()
