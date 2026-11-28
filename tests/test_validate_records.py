"""The record validator: the real records pass, and each kind of mistake fails."""
from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from _util import RECORDS, ROOT, SNAP, load_record, write_record

import validate_records as vr


class RealRecords(unittest.TestCase):
    def test_every_record_is_valid(self):
        self.assertGreaterEqual(len(RECORDS), 9)
        for path in RECORDS:
            self.assertEqual(vr.check_record(path, SNAP), [], path.name)

    def test_main_passes(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(vr.main([]), 0)
        self.assertIn("OK: ", buf.getvalue())

    def test_every_state_pair_has_a_record(self):
        covered = set()
        for path in RECORDS:
            import yaml
            d = yaml.safe_load(path.read_text(encoding="utf-8"))
            for b in d["connection_map"]:
                if b["scheme"] == "state_FIPS":
                    covered.add(tuple(sorted(g["graph"] for g in d["graphs"])))
        self.assertLessEqual(set(SNAP.scheme_pairs("state_FIPS")), covered)


class BrokenRecords(unittest.TestCase):
    """Each test breaks one thing in a valid record and expects one kind of error."""

    base = "states-geoconnex-sockg"

    def errors_for(self, mutate) -> list[str]:
        data = copy.deepcopy(load_record(self.base))
        mutate(data)
        with tempfile.TemporaryDirectory() as tmp:
            return vr.check_record(write_record(Path(tmp), data, self.base), SNAP, ROOT)

    def assertFails(self, mutate, needle: str):
        errs = self.errors_for(mutate)
        self.assertTrue(any(needle in e for e in errs), f"expected '{needle}' in {errs}")

    def test_unchanged_copy_passes(self):
        self.assertEqual(self.errors_for(lambda d: None), [])

    def test_missing_connection_map(self):
        self.assertFails(lambda d: d.pop("connection_map"), "missing required field 'connection_map'")

    def test_connection_map_not_a_list(self):
        self.assertFails(lambda d: d.update(connection_map=d["connection_map"][0]), "must be a list")

    def test_tampered_count(self):
        def m(d): d["connection_map"][0]["computed"]["shared_keys"] = 19
        self.assertFails(m, "connection_map.computed.shared_keys is 19, the pinned evidence says 18")

    def test_wrong_finding(self):
        def m(d): d["connection_map"][0]["finding"] = "cataloged"
        self.assertFails(m, "connection_map.finding")

    def test_invented_catalog_entry(self):
        def m(d): d["connection_map"][0]["catalog"]["entries"] = [
            {"id": "L3-state-fips-geoconnex-spatialkg", "verified_count": 51, "skeleton_verified": True}]
        self.assertFails(m, "connection_map.catalog.entries")

    def test_dropped_tool_status(self):
        def m(d): d["connection_map"][0]["catalog"].pop("tool_status")
        self.assertFails(m, "connection_map.catalog.tool_status is missing")

    def test_extra_key_is_refused_but_note_is_free(self):
        def extra(d): d["connection_map"][0]["opinion"] = "probably fine"
        self.assertFails(extra, "not in the pinned evidence")
        def note(d): d["connection_map"][0]["note"] = "anything a reviewer needs"
        self.assertEqual(self.errors_for(note), [])

    def test_wrong_scheme(self):
        def m(d): d["connection_map"][0]["scheme"] = "county_FIPS"
        self.assertFails(m, "connection_map.")

    def test_regeneration_hint(self):
        def m(d): d["connection_map"][0]["computed"]["shared_keys"] = 1
        self.assertFails(m, "python3 scripts/connection_map.py pair geoconnex sockg --scheme state_FIPS --yaml")

    def test_invented_namespace(self):
        def m(d):
            d["graphs"][1]["namespace"] = "https://example.org/sockg/state/"
            d["graphs"][1]["example_id"] = "https://example.org/sockg/state/01"
        self.assertFails(m, "is not found in the pinned evidence")

    def test_special_namespaces_allowed(self):
        def m(d):
            d["graphs"][1]["namespace"] = "to_be_confirmed"
            d["graphs"][0]["namespace"] = "none"
        self.assertEqual(self.errors_for(m), [])

    def test_example_id_outside_namespace(self):
        def m(d): d["graphs"][0]["example_id"] = "https://geoconnex.us/ref/counties/01001"
        self.assertFails(m, "example_id does not start with its namespace")

    def test_unknown_graph(self):
        def m(d): d["graphs"][1]["graph"] = "notagraph"
        self.assertFails(m, "is not a graph in the pinned evidence")

    def test_missing_query_file(self):
        def m(d): d["evidence"]["queries"].append("evidence/nowhere/missing.rq")
        self.assertFails(m, "which is not a file in this repository")

    def test_bad_status(self):
        self.assertFails(lambda d: d.update(status="finished"), "status must be one of")

    def test_accepted_needs_reviewer(self):
        self.assertFails(lambda d: d.update(status="accepted"), "must name its reviewer")
        self.assertEqual(self.errors_for(lambda d: d.update(status="accepted", reviewer="J. Reviewer")), [])

    def test_bad_problem_type(self):
        self.assertFails(lambda d: d.update(problem_type="broken"), "problem_type must be one of")

    def test_empty_evidence_summary(self):
        def m(d): d["evidence"]["summary"] = ""
        self.assertFails(m, "evidence.summary must not be empty")

    def test_one_graph(self):
        self.assertFails(lambda d: d.update(graphs=d["graphs"][:1]), "at least 2 graphs")

    def test_repeated_graph(self):
        self.assertFails(lambda d: d.update(graphs=[d["graphs"][0], d["graphs"][0]]), "must not repeat")

    def test_bad_date(self):
        self.assertFails(lambda d: d.update(created="27/11/2026"), "created must be a date")

    def test_id_must_match_file(self):
        self.assertFails(lambda d: d.update(id="states-other"), "does not match file name")

    def test_failed_match_needs_reason(self):
        def m(d): d["failed_matches"] = [{"graphs": ["geoconnex", "sockg"], "attempted_identifier": "x"}]
        self.assertFails(m, "failed_matches[0] is missing 'reason'")

    def test_unparseable_yaml(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.yaml"
            p.write_text("id: [unclosed\n", encoding="utf-8")
            self.assertTrue(any("cannot parse YAML" in e for e in vr.check_record(p, SNAP)))


class ThreeGraphRecord(unittest.TestCase):
    def test_blocks_need_graphs_when_more_than_two(self):
        d = copy.deepcopy(load_record("states-geoconnex-sockg"))
        d["graphs"].append({"graph": "spatialkg", "namespace": "to_be_confirmed"})
        with tempfile.TemporaryDirectory() as tmp:
            errs = vr.check_record(write_record(Path(tmp), d), SNAP, ROOT)
            self.assertTrue(any("needs graphs: [a, b]" in e for e in errs), errs)
            d["connection_map"][0]["graphs"] = ["geoconnex", "sockg"]
            self.assertEqual(vr.check_record(write_record(Path(tmp), d), SNAP, ROOT), [])


if __name__ == "__main__":
    unittest.main()
