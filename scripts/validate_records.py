"""Validate every record in records/ against the missing-links shape.

This checks the shape described in schema/missing_link.yaml, and
then checks each record against the pinned evidence in data/:

- every graph named is a graph the federation evidence knows;
- every namespace is to_be_confirmed, none, or appears in the
  pinned evidence for that graph (or in evidence/<record id>/);
- an example_id starts with its graph's namespace;
- every query path the record cites exists in the repository;
- the connection_map block says exactly what data/ says about the
  pair, so what the crosswalks say can never be misquoted.

It does not need LinkML installed, and it makes no network calls.

Usage:
    python3 scripts/validate_records.py [--records records] [--data data]

Exit code 0 means every record is valid. Exit code 1 lists the
problems, one line per problem, with the file and the field.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    print("PyYAML is required: pip install pyyaml", file=sys.stderr)
    sys.exit(2)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import connection_map as cm  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
PROBLEM_TYPES = {"different_namespaces", "missing_join", "wrong_join", "failed_match", "other"}
STATUSES = {"open", "under_review", "accepted", "rejected"}
REQUIRED_TOP = ["id", "title", "problem_type", "identifier_type", "graphs",
                "proposed_standard_namespace", "evidence", "connection_map", "status"]
PATH_SUFFIXES = (".rq", ".sparql", ".csv", ".json", ".jsonl", ".txt", ".tsv")
CM_FREE_KEYS = {"note"}


def _strip_free(block):
    if isinstance(block, dict):
        return {k: _strip_free(v) for k, v in block.items() if k not in CM_FREE_KEYS}
    if isinstance(block, list):
        return [_strip_free(v) for v in block]
    return block


def _diff(got, want, where="connection_map") -> list[str]:
    if isinstance(want, dict) and isinstance(got, dict):
        out = []
        for k in sorted(set(want) | set(got)):
            if k not in got:
                out.append(f"{where}.{k} is missing (expected {want[k]!r})")
            elif k not in want:
                out.append(f"{where}.{k} is not in the pinned evidence (remove it, or put it in note)")
            else:
                out.extend(_diff(got[k], want[k], f"{where}.{k}"))
        return out
    if isinstance(want, list) and isinstance(got, list) and len(want) == len(got):
        out = []
        for i, (g, w) in enumerate(zip(got, want)):
            out.extend(_diff(g, w, f"{where}[{i}]"))
        return out
    return [] if got == want else [f"{where} is {got!r}, the pinned evidence says {want!r}"]


def _namespace_supported(ns: str, graph: str, snap: cm.Snapshot, record_dir: Path) -> bool:
    texts = snap.namespace_texts(graph)
    if record_dir.is_dir():
        texts += [p.read_text(encoding="utf-8", errors="replace")
                  for p in record_dir.rglob("*") if p.is_file()]
    return any(ns in t for t in texts)


def check_connection_map(path: Path, data: dict, snap: cm.Snapshot) -> list[str]:
    errors: list[str] = []
    names = [str(g.get("graph")) for g in data["graphs"] if isinstance(g, dict)]
    blocks = data["connection_map"]
    hint = "run: python3 scripts/connection_map.py pair {a} {b} --scheme {s} --yaml"
    if not isinstance(blocks, list) or not blocks:
        return [f"{path}: connection_map must be a non-empty list of blocks (one per scheme)"]
    for i, blk in enumerate(blocks):
        if not isinstance(blk, dict):
            errors.append(f"{path}: connection_map[{i}] must be a mapping")
            continue
        pair = blk.get("graphs")
        if pair is None and len(names) == 2:
            pair = names
        scheme = blk.get("scheme")
        if not scheme:
            errors.append(f"{path}: connection_map[{i}] needs scheme")
            continue
        if not (isinstance(pair, list) and len(pair) == 2):
            errors.append(f"{path}: connection_map[{i}] needs graphs: [a, b] when the record "
                          "names more than two graphs")
            continue
        if any(g not in names for g in pair):
            errors.append(f"{path}: connection_map[{i}].graphs names a graph the record does not list")
            continue
        want = snap.expected_connection_map(pair[0], pair[1], scheme)
        got = _strip_free({k: v for k, v in blk.items() if k != "graphs"})
        diffs = _diff(got, want)
        if diffs:
            errors.extend(f"{path}: {d}" for d in diffs)
            errors.append(f"{path}:   to regenerate, " + hint.format(a=pair[0], b=pair[1], s=scheme))
    return errors


def check_record(path: Path, snap: cm.Snapshot | None = None, root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:  # yaml.YAMLError and read errors
        return [f"{path}: cannot parse YAML: {exc}"]
    if not isinstance(data, dict):
        return [f"{path}: record must be a mapping, not {type(data).__name__}"]
    for field in REQUIRED_TOP:
        if field not in data or data[field] in (None, ""):
            errors.append(f"{path}: missing required field '{field}'")
    if errors:
        return errors
    if not isinstance(data["connection_map"], list):
        errors.append(f"{path}: connection_map must be a list of blocks, one per scheme "
                      "(start it with '- scheme: ...')")

    if not isinstance(data["id"], str) or not ID_RE.match(data["id"]):
        errors.append(f"{path}: id must be lower-case letters, numbers and hyphens")
    elif data["id"] != path.stem:
        errors.append(f"{path}: id '{data['id']}' does not match file name '{path.stem}'")
    if data["problem_type"] not in PROBLEM_TYPES:
        errors.append(f"{path}: problem_type must be one of {sorted(PROBLEM_TYPES)}")
    if data["status"] not in STATUSES:
        errors.append(f"{path}: status must be one of {sorted(STATUSES)}")
    if data["status"] in ("accepted", "rejected") and not data.get("reviewer"):
        errors.append(f"{path}: a record that is {data['status']} must name its reviewer")
    if "created" in data:
        c = data["created"]
        if not isinstance(c, dt.date):
            try:
                dt.date.fromisoformat(str(c))
            except ValueError:
                errors.append(f"{path}: created must be a date, YYYY-MM-DD")

    record_dir = root / "evidence" / str(data["id"])
    graphs = data["graphs"]
    if not isinstance(graphs, list) or len(graphs) < 2:
        errors.append(f"{path}: graphs must be a list of at least 2 graphs")
        return errors
    names = []
    for i, g in enumerate(graphs):
        if not isinstance(g, dict):
            errors.append(f"{path}: graphs[{i}] must be a mapping")
            continue
        if not g.get("graph"):
            errors.append(f"{path}: graphs[{i}] is missing 'graph'")
            continue
        name = str(g["graph"])
        names.append(name)
        ns = g.get("namespace")
        if not ns:
            errors.append(f"{path}: graphs[{i}] is missing 'namespace'")
            continue
        if snap is None:
            continue
        if name not in snap.graph_names():
            errors.append(f"{path}: graphs[{i}].graph '{name}' is not a graph in the pinned "
                          "evidence (run: python3 scripts/connection_map.py graphs)")
            continue
        if ns not in cm.SPECIAL_NAMESPACES and not _namespace_supported(str(ns), name, snap, record_dir):
            errors.append(f"{path}: graphs[{i}].namespace '{ns}' for {name} is not found in the "
                          f"pinned evidence or in evidence/{data['id']}/; mark it to_be_confirmed "
                          "or add the query result that shows it")
        ex = g.get("example_id")
        if (ex and ex != "to_be_confirmed" and ns not in cm.SPECIAL_NAMESPACES
                and not str(ex).startswith(str(ns))):
            errors.append(f"{path}: graphs[{i}].example_id does not start with its namespace")
    if len(names) != len(set(names)):
        errors.append(f"{path}: graphs must not repeat a graph name")

    evidence = data["evidence"]
    if not isinstance(evidence, dict):
        errors.append(f"{path}: evidence must be a mapping")
    else:
        if not evidence.get("summary"):
            errors.append(f"{path}: evidence.summary must not be empty")
        for q in evidence.get("queries") or []:
            q = str(q)
            if q.lower().endswith(PATH_SUFFIXES) and not (root / q).is_file():
                errors.append(f"{path}: evidence.queries cites '{q}', which is not a file in "
                              "this repository (copy it under evidence/ or data/)")

    for i, fm in enumerate(data.get("failed_matches") or []):
        if not isinstance(fm, dict):
            errors.append(f"{path}: failed_matches[{i}] must be a mapping")
            continue
        for field in ("graphs", "attempted_identifier", "reason"):
            if not fm.get(field):
                errors.append(f"{path}: failed_matches[{i}] is missing '{field}'")

    if snap is not None and not errors:
        errors.extend(check_connection_map(path, data, snap))
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate missing-links records.")
    parser.add_argument("--records", default="records", help="records directory")
    parser.add_argument("--data", default="data", help="pinned evidence directory")
    args = parser.parse_args(argv)
    records_dir = ROOT / args.records
    files = sorted(set(records_dir.rglob("*.yaml")) | set(records_dir.rglob("*.yml")))
    if not files:
        print(f"No records found under {records_dir}")
        return 1
    snap = cm.load(ROOT / args.data)
    all_errors: list[str] = []
    seen: dict[str, Path] = {}
    for path in files:
        all_errors.extend(check_record(path, snap))
        rid = path.stem
        if rid in seen:
            all_errors.append(f"{path}: id '{rid}' is also used by {seen[rid]}")
        seen[rid] = path
    if all_errors:
        print(f"{len(all_errors)} problem(s) in {len(files)} record(s):")
        for error in all_errors:
            print(f"  - {error.replace(str(ROOT) + '/', '').replace(str(ROOT) + chr(92), '')}")
        return 1
    print(f"OK: {len(files)} record(s) valid against {snap.catalog_id}, {snap.map_id}, "
          f"{snap.ablation_id}, {snap.live_id}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
