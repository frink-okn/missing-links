"""Live, read-only checks against the federation, for the /research skill.

Uses the KGF API directly (kgfq is not required) and the federation
SPARQL endpoint, the same two services the connection map used:

- KGF:        https://apps.okn.us/kgf  (dataset list, releases, and each
              dataset's /summary namespace inventory)
- Federation: https://apps.okn.us/federation/sparql  (SELECT/ASK only)

Every SPARQL run saves the query, the CSV response and one JSON log
line beside it, so a reviewer can repeat it. This script is for local
sessions only. GitHub Actions never runs it against the network.

Usage:
    python3 scripts/kgf_live.py release GRAPH
    python3 scripts/kgf_live.py summary GRAPH [--grep TEXT] [--save evidence/RECORD/kgf_summary_GRAPH.json]
    python3 scripts/kgf_live.py sparql evidence/RECORD/query.rq [--timeout 120]

The endpoints can be overridden with OKN_KGF_ROOT and OKN_SPARQL_ENDPOINT
(used by the tests, which run against a local stand-in server).
Python standard library only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
USER_AGENT = "missing-links-research/0.1 (+https://github.com/frink-okn/missing-links)"
WRITE_RE = re.compile(r"\b(INSERT|DELETE|LOAD|CLEAR|DROP|CREATE|ADD|MOVE|COPY)\b", re.I)


def kgf_root() -> str:
    return os.environ.get("OKN_KGF_ROOT", "https://apps.okn.us/kgf").rstrip("/")


def sparql_endpoint() -> str:
    return os.environ.get("OKN_SPARQL_ENDPOINT", "https://apps.okn.us/federation/sparql")


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def get_json(url: str, timeout: float = 60.0):
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def datasets() -> dict:
    index = get_json(kgf_root())
    return {d["id"]: d for d in index.get("datasets", [])}


def release(graph: str) -> dict:
    d = datasets().get(graph)
    if d is None:
        raise SystemExit(f"KGF has no dataset '{graph}'.")
    return {"graph": graph, "kgf_version": d.get("current"), "triples": d.get("triples"),
            "checked_at": now(), "kgf_root": kgf_root()}


def summary(graph: str) -> dict:
    d = datasets().get(graph)
    if d is None:
        raise SystemExit(f"KGF has no dataset '{graph}'.")
    link = (d.get("links") or {}).get("summary")
    if not link:
        raise SystemExit(f"KGF lists no summary for '{graph}'.")
    url = urllib.parse.urljoin(kgf_root() + "/", link.lstrip("/").removeprefix("kgf/"))
    s = get_json(url + "?format=json")
    ns = (s.get("namespaces") or {}).get("namespaces", [])
    return {"graph": graph, "kgf_version": d.get("current"), "checked_at": now(), "url": url,
            "namespaces": [{k: n.get(k) for k in ("prefix", "namespace", "distinct_iris", "subject", "object")}
                           for n in ns]}


def repo_path(path: Path) -> str:
    """The path as the repository sees it (never a user's local path)."""
    path = Path(path).resolve()
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.name


def run_sparql(query_file: Path, timeout: float = 120.0, retries: int = 3) -> dict:
    q = query_file.read_text(encoding="utf-8")
    body_q = "\n".join(line for line in q.splitlines() if not line.lstrip().startswith("#"))
    if WRITE_RE.search(body_q):
        raise SystemExit("Refusing to run: the query contains an update keyword. Only SELECT/ASK are allowed.")
    data = urllib.parse.urlencode({"query": q}).encode()
    rec = {"name": query_file.stem, "query_file": repo_path(query_file), "endpoint": sparql_endpoint()}
    for attempt in range(retries + 1):
        rec["checked_at"] = now()
        t0 = time.monotonic()
        req = urllib.request.Request(sparql_endpoint(), data=data, method="POST", headers={
            "Accept": "text/csv", "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                rec.update(ok=True, status=r.status, body=r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            rec.update(ok=False, status=e.code, error=e.read().decode("utf-8", "replace")[:500])
            if e.code == 429 and attempt < retries:
                time.sleep(5 * (attempt + 1))
                rec["retry"] = attempt + 1
                continue
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            rec.update(ok=False, status=None, error=str(getattr(e, "reason", e)))
        rec["elapsed_s"] = round(time.monotonic() - t0, 3)
        return rec
    return rec


def save_run(query_file: Path, rec: dict) -> Path:
    log = query_file.parent / "live_log.jsonl"
    with log.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    if rec.get("ok"):
        body = rec["body"].replace("\r\n", "\n")
        query_file.with_suffix(".csv").write_text(body, encoding="utf-8", newline="\n")
    return log


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Live, read-only federation checks.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("release"); p.add_argument("graph"); p.add_argument("--save", type=Path)
    p = sub.add_parser("summary"); p.add_argument("graph"); p.add_argument("--grep")
    p.add_argument("--save", type=Path, help="also write the JSON to this file (under evidence/)")
    p = sub.add_parser("sparql"); p.add_argument("query_file", type=Path)
    p.add_argument("--timeout", type=float, default=120.0)
    p.add_argument("--no-save", action="store_true")
    args = ap.parse_args(argv)
    try:
        if args.cmd in ("release", "summary"):
            out = release(args.graph) if args.cmd == "release" else summary(args.graph)
            if args.cmd == "summary" and args.grep:
                out["grep"] = args.grep
                out["namespaces"] = [n for n in out["namespaces"] if args.grep in (n["namespace"] or "")]
            text = json.dumps(out, indent=1)
            print(text)
            if args.save:
                args.save.parent.mkdir(parents=True, exist_ok=True)
                args.save.write_text(text + "\n", encoding="utf-8", newline="\n")
                print(f"Saved to {repo_path(args.save)}", file=sys.stderr)
        else:
            qf = args.query_file if args.query_file.is_absolute() else Path.cwd() / args.query_file
            rec = run_sparql(qf, args.timeout)
            if not args.no_save:
                log = save_run(qf, rec)
                print(f"Logged to {log}", file=sys.stderr)
            print(rec.get("body") if rec.get("ok") else f"FAILED ({rec.get('status')}): {rec.get('error')}")
            return 0 if rec.get("ok") else 1
    except (urllib.error.URLError, OSError) as e:
        print(f"Cannot reach the federation ({getattr(e, 'reason', e)}). Leave the value "
              "to_be_confirmed and say which command still needs running.", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
