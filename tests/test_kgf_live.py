"""The live client, against a local stand-in for KGF and the federation endpoint.

No test here reaches the real network.
"""
from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import unittest
import urllib.parse
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import _util  # noqa: F401  (puts scripts/ on the path)
import kgf_live


class Stub(BaseHTTPRequestHandler):
    calls: list = []
    fail_next_with_429 = 0

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype):
        b = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        Stub.calls.append(("GET", self.path))
        if self.path == "/kgf":
            self.send(200, json.dumps({"datasets": [{"id": "sockg", "current": "v0.0.10", "triples": 27142983,
                                                      "links": {"summary": "/kgf/sockg/summary"}}]}),
                      "application/json")
        elif self.path.startswith("/kgf/sockg/summary"):
            self.send(200, json.dumps({"namespaces": {"namespaces": [
                {"prefix": "kwg", "namespace": "http://stko-kwg.geog.ucsb.edu/lod/resource/",
                 "distinct_iris": 1120, "subject": 1120, "object": 1120},
                {"prefix": "x", "namespace": "https://example.org/", "distinct_iris": 1, "subject": 1, "object": 0}]}}),
                "application/json")
        else:
            self.send(404, "not found", "text/plain")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        q = urllib.parse.parse_qs(self.rfile.read(n).decode())["query"][0]
        Stub.calls.append(("POST", q))
        if Stub.fail_next_with_429:
            Stub.fail_next_with_429 -= 1
            self.send(429, "slow down", "text/plain")
            return
        self.send(200, "n\n18\n", "text/csv")


class LiveClient(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.env = mock.patch.dict(os.environ, {"OKN_KGF_ROOT": base + "/kgf",
                                               "OKN_SPARQL_ENDPOINT": base + "/sparql",
                                               "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"})
        cls.env.start()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.server.shutdown()

    def setUp(self):
        Stub.calls.clear()
        Stub.fail_next_with_429 = 0

    def test_release(self):
        r = kgf_live.release("sockg")
        self.assertEqual(r["kgf_version"], "v0.0.10")

    def test_summary(self):
        s = kgf_live.summary("sockg")
        self.assertEqual(s["namespaces"][0]["namespace"], "http://stko-kwg.geog.ucsb.edu/lod/resource/")

    def test_summary_grep_cli(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(kgf_live.main(["summary", "sockg", "--grep", "stko-kwg"]), 0)
        out = json.loads(buf.getvalue())
        self.assertEqual([n["prefix"] for n in out["namespaces"]], ["kwg"])

    def test_unknown_dataset(self):
        with self.assertRaises(SystemExit):
            kgf_live.release("notagraph")

    def test_sparql_saves_result_and_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            q = Path(tmp) / "count.rq"
            q.write_text("# a comment\nSELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o } LIMIT 1\n", encoding="utf-8")
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(kgf_live.main(["sparql", str(q)]), 0)
            self.assertEqual(q.with_suffix(".csv").read_text(encoding="utf-8"), "n\n18\n")
            log = [json.loads(l) for l in (Path(tmp) / "live_log.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(log), 1)
            self.assertTrue(log[0]["ok"])
            self.assertEqual(log[0]["status"], 200)
            self.assertIn("checked_at", log[0])

    def test_log_uses_repo_path_and_lf(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(kgf_live, "ROOT", Path(tmp).resolve()):
            d = Path(tmp).resolve() / "evidence" / "rec"
            d.mkdir(parents=True)
            q = d / "q.rq"
            q.write_text("SELECT * WHERE { ?s ?p ?o } LIMIT 1", encoding="utf-8")
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(kgf_live.main(["sparql", str(q)]), 0)
            rec = json.loads((d / "live_log.jsonl").read_text(encoding="utf-8"))
            self.assertEqual(rec["query_file"], "evidence/rec/q.rq")
            self.assertNotIn(b"\r\n", (d / "q.csv").read_bytes())
            self.assertNotIn(b"\r\n", (d / "live_log.jsonl").read_bytes())

    def test_outside_repo_logs_only_the_file_name(self):
        self.assertEqual(kgf_live.repo_path(Path("/somewhere/else/x.rq")), "x.rq")

    def test_sparql_retries_429(self):
        Stub.fail_next_with_429 = 1
        with tempfile.TemporaryDirectory() as tmp:
            q = Path(tmp) / "q.rq"
            q.write_text("SELECT * WHERE { ?s ?p ?o } LIMIT 1", encoding="utf-8")
            with mock.patch.object(kgf_live.time, "sleep"):
                rec = kgf_live.run_sparql(q)
            self.assertTrue(rec["ok"])
            self.assertEqual(rec["retry"], 1)
            self.assertEqual(sum(1 for c in Stub.calls if c[0] == "POST"), 2)

    def test_refuses_updates(self):
        with tempfile.TemporaryDirectory() as tmp:
            q = Path(tmp) / "bad.rq"
            q.write_text("DELETE WHERE { ?s ?p ?o }", encoding="utf-8")
            with self.assertRaises(SystemExit):
                kgf_live.run_sparql(q)
            self.assertEqual(Stub.calls, [])

    def test_keyword_in_comment_is_fine(self):
        with tempfile.TemporaryDirectory() as tmp:
            q = Path(tmp) / "ok.rq"
            q.write_text("# do not DELETE anything\nSELECT * WHERE { ?s ?p ?o } LIMIT 1", encoding="utf-8")
            self.assertTrue(kgf_live.run_sparql(q)["ok"])


class Unreachable(unittest.TestCase):
    def test_unreachable_exits_3(self):
        env = {"OKN_KGF_ROOT": "http://127.0.0.1:9/kgf", "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}
        with mock.patch.dict(os.environ, env), redirect_stderr(io.StringIO()) as err:
            self.assertEqual(kgf_live.main(["release", "sockg"]), 3)
        self.assertIn("to_be_confirmed", err.getvalue())


if __name__ == "__main__":
    unittest.main()
