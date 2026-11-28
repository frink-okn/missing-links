"""Build the views in docs/ from the records in records/.

Reads every record and the pinned evidence in data/, then writes
static pages:

- docs/index.html — every record, with its finding and status.
- docs/matrix.html — a cross-graph matrix: one row and one column
  per graph. Each cell links to the records for that pair.
- docs/records/<id>.html — one page per record: the graphs and
  what each uses, the proposed standard, the evidence (with the
  cited queries shown inline), and what the crosswalk catalog and
  the computed connection map say about the pair.

Usage:
    python3 scripts/build_views.py [--records records] [--data data] [--out docs]
                                   [--repo-url URL]

No network calls. Python standard library plus PyYAML.
"""

from __future__ import annotations

import argparse
import html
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
REPO_URL = "https://github.com/frink-okn/missing-links"
STATUS_LABEL = {"open": "open", "under_review": "under review", "accepted": "accepted", "rejected": "rejected"}
FINDING_LABEL = {
    "cataloged": "in catalog",
    "uncataloged_route": "missing from catalog",
    "catalog_only": "catalog only",
    "no_evidence": "no evidence",
}
INLINE_SUFFIXES = (".rq", ".sparql", ".csv", ".txt")
MAX_INLINE = 20_000

CSS = """
body { font-family: system-ui, sans-serif; max-width: 1000px; margin: 2rem auto; padding: 0 1rem; line-height: 1.5; color: #1f2328; }
table { border-collapse: collapse; width: 100%; margin: 0.5rem 0 1rem; }
th, td { border: 1px solid #ccc; padding: 0.4rem 0.6rem; text-align: left; vertical-align: top; }
th { background: #f2f2f2; }
code { background: #f2f2f2; padding: 0.1rem 0.3rem; word-break: break-all; }
pre { background: #f6f8fa; padding: 0.6rem; overflow-x: auto; font-size: 0.85rem; }
a { color: #0b5cad; }
td.cell a { display: block; }
td.cell code { word-break: normal; overflow-wrap: normal; }
.badge { display: inline-block; padding: 0 0.4rem; border-radius: 0.6rem; font-size: 0.8rem; border: 1px solid #999; white-space: nowrap; }
.f-uncataloged_route { background: #fff1d6; border-color: #b7791f; }
.f-cataloged { background: #e3f4e6; border-color: #2f7d3b; }
.f-catalog_only { background: #e8eefb; border-color: #3a5ea8; }
.f-no_evidence { background: #f0f0f0; border-color: #777; }
.muted { color: #57606a; }
dl { display: grid; grid-template-columns: max-content 1fr; gap: 0.2rem 1rem; }
dt { font-weight: 600; }
"""


def esc(x) -> str:
    return html.escape("" if x is None else str(x))


def load_records(records_dir: Path) -> list[dict]:
    files = sorted(set(records_dir.rglob("*.yaml")) | set(records_dir.rglob("*.yml")))
    records = []
    for path in files:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data["_file"] = path.relative_to(records_dir.parent).as_posix()
            records.append(data)
    return sorted(records, key=lambda r: str(r.get("id", "")))


def page(title: str, body: str, base: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} — missing-links</title>
<style>{CSS}</style>
</head>
<body>
<h1>missing-links</h1>
<p><a href="{base}index.html">Records</a> · <a href="{base}matrix.html">Cross-graph matrix</a></p>
<h2>{esc(title)}</h2>
{body}
</body>
</html>
"""


def blocks_of(r: dict) -> list[dict]:
    b = r.get("connection_map")
    return [x for x in b or [] if isinstance(x, dict)] if isinstance(b, list) else []


def finding_badges(r: dict) -> str:
    out = []
    for b in blocks_of(r):
        f = str(b.get("finding", ""))
        out.append(f'<span class="badge f-{esc(f)}" title="{esc(cm.FINDINGS.get(f, ""))}">'
                   f'{esc(FINDING_LABEL.get(f, f))}</span>')
    return " ".join(out)


def record_href(r: dict, base: str = "") -> str:
    return f"{base}records/{esc(r.get('id'))}.html"


def status(r: dict) -> str:
    s = str(r.get("status", ""))
    return STATUS_LABEL.get(s, s)


def build_index(records: list[dict]) -> str:
    rows = []
    for r in records:
        graphs = ", ".join(str(g.get("graph", "")) for g in r.get("graphs") or [])
        rows.append(
            f'<tr><td><a href="{record_href(r)}"><code>{esc(r.get("id"))}</code></a></td>'
            f"<td>{esc(r.get('title'))}</td><td>{esc(r.get('identifier_type'))}</td>"
            f"<td>{esc(graphs)}</td><td>{finding_badges(r)}</td>"
            f"<td>{esc(r.get('proposed_standard_namespace'))}</td><td>{esc(status(r))}</td></tr>")
    legend = "".join(f'<li><span class="badge f-{k}">{esc(v)}</span> {esc(cm.FINDINGS[k])}</li>'
                     for k, v in FINDING_LABEL.items())
    body = (
        f"<p>{len(records)} record(s). A record is a draft until a reviewer accepts it. "
        "Status shows where each one stands. Select an id to see the full record.</p>"
        "<table><tr><th>Id</th><th>Title</th><th>Identifier</th><th>Graphs</th>"
        "<th>Finding</th><th>Proposed standard</th><th>Status</th></tr>" + "".join(rows) + "</table>"
        f"<p>Findings, from the pinned connection-map evidence:</p><ul>{legend}</ul>")
    return page("Records", body)


def build_matrix(records: list[dict]) -> str:
    graphs = sorted({str(g.get("graph", "")) for r in records for g in (r.get("graphs") or [])})
    by_pair: dict[tuple[str, str], list[dict]] = {}
    for r in records:
        names = sorted(str(g.get("graph", "")) for g in (r.get("graphs") or []))
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                by_pair.setdefault((a, b), []).append(r)
    header = "<tr><th></th>" + "".join(f"<th>{esc(g)}</th>" for g in graphs) + "</tr>"
    rows = []
    for a in graphs:
        cells = [f"<th>{esc(a)}</th>"]
        for b in graphs:
            if a == b:
                cells.append("<td>—</td>")
                continue
            pair_records = by_pair.get(tuple(sorted((a, b))), [])
            if not pair_records:
                cells.append("<td></td>")
                continue
            links = "".join(
                f'<a href="{record_href(r)}" title="{esc(r.get("title"))}"><code>{esc(r.get("id"))}</code></a>'
                f"{finding_badges(r)} <span class=\"muted\">({esc(status(r))})</span>"
                for r in pair_records)
            cells.append(f'<td class="cell">{links}</td>')
        rows.append("<tr>" + "".join(cells) + "</tr>")
    body = (
        "<p>One cell per pair of graphs. A cell links to the records for that pair, with "
        "their finding and status. An empty cell means no record exists for that pair yet.</p>"
        "<table>" + header + "".join(rows) + "</table>")
    return page("Cross-graph matrix", body)


def file_block(rel: str, root: Path, repo_url: str) -> str:
    p = root / rel
    link = f'<a href="{esc(repo_url)}/blob/main/{esc(rel)}"><code>{esc(rel)}</code></a>'
    if not p.is_file() or not rel.lower().endswith(INLINE_SUFFIXES):
        return f"<li>{esc(rel) if not p.is_file() else link}</li>"
    text = p.read_text(encoding="utf-8", errors="replace")
    if len(text) > MAX_INLINE:
        text = text[:MAX_INLINE] + "\n… (truncated)"
    extra = ""
    csv = p.with_suffix(".csv")
    if p.suffix == ".rq" and csv.is_file():
        extra = f"<p class=\"muted\">Saved result:</p><pre>{esc(csv.read_text(encoding='utf-8')[:MAX_INLINE])}</pre>"
    return f"<li>{link}<details><summary>show</summary><pre>{esc(text)}</pre>{extra}</details></li>"


def connection_map_section(r: dict, snap: cm.Snapshot | None) -> str:
    names = [str(g.get("graph")) for g in r.get("graphs") or []]
    parts = []
    for b in blocks_of(r):
        pair = b.get("graphs") or names[:2]
        f = str(b.get("finding", ""))
        cat = b.get("catalog") or {}
        comp = b.get("computed") or {}
        nov = b.get("november")
        live = b.get("live_witness")
        rows = [
            ("Pair", " × ".join(esc(x) for x in pair)),
            ("Scheme", f"<code>{esc(b.get('scheme'))}</code>"),
            ("Finding", f'<span class="badge f-{esc(f)}">{esc(FINDING_LABEL.get(f, f))}</span> '
                        f"{esc(cm.FINDINGS.get(f, ''))}"),
        ]
        entries = cat.get("entries") or []
        if entries:
            items = []
            for e in entries:
                full = None
                if snap is not None:
                    full = next((x for x in snap.catalog["verified_crosswalks"] if x["id"] == e.get("id")), None)
                detail = ""
                if full:
                    detail = (f"<br><span class=\"muted\">key namespace:</span> {esc(full.get('key_namespace'))}"
                              f"<br><span class=\"muted\">normalisation:</span> {esc(full.get('iri_normalization'))}")
                items.append(f"<li><code>{esc(e.get('id'))}</code>: verified count {esc(e.get('verified_count'))}"
                             f", skeleton query verified: {'yes' if e.get('skeleton_verified') else 'no'}{detail}</li>")
            rows.append(("Catalog entries for this scheme", "<ul>" + "".join(items) + "</ul>"))
        else:
            rows.append(("Catalog entries for this scheme", "<strong>none</strong>"))
        others = cat.get("other_entries_for_pair") or []
        rows.append(("Catalog entries on other schemes",
                     ", ".join(f"<code>{esc(x)}</code>" for x in others) or "none"))
        if cat.get("tool_status"):
            basis = f" ({esc(cat['refusal_basis'])})" if cat.get("refusal_basis") else ""
            rows.append(("Catalog join tool", f"{esc(cat['tool_status'])}{basis}"))
        rows.append(("Catalog snapshot", f"<code>{esc(cat.get('snapshot'))}</code>"))
        rows.append(("Computed map, shared keys",
                     f"{esc(comp.get('shared_keys') if comp.get('shared_keys') is not None else 'none')} "
                     f"<span class=\"muted\">({esc(comp.get('snapshot'))})</span>"))
        rows.append(("November re-extraction",
                     (f"raw exact {esc(nov.get('raw_exact_keys'))}, canonical {esc(nov.get('canonical_direct_keys'))} "
                      f"<span class=\"muted\">({esc(nov.get('snapshot'))})</span>") if nov else "no row for this pair"))
        if live:
            rows.append(("Live witness", f"{esc(live.get('sample_key'))}: {esc(live.get('result'))} "
                                         f"<span class=\"muted\">({esc(live.get('snapshot'))})</span>"))
        if b.get("note"):
            rows.append(("Note", esc(b.get("note"))))
        parts.append("<table>" + "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in rows) + "</table>")
    return "".join(parts)


def build_record(r: dict, snap: cm.Snapshot | None, root: Path, repo_url: str) -> str:
    rid = str(r.get("id"))
    meta = [
        ("Id", f"<code>{esc(rid)}</code>"),
        ("Status", esc(status(r))),
        ("Problem type", esc(r.get("problem_type"))),
        ("Identifier", esc(r.get("identifier_type"))),
        ("Proposed standard", f"<code>{esc(r.get('proposed_standard_namespace'))}</code>"),
        ("Created", esc(r.get("created"))),
    ]
    if r.get("reviewer"):
        meta.append(("Reviewer", esc(r.get("reviewer"))))
    meta.append(("Record file", f'<a href="{esc(repo_url)}/blob/main/{esc(r.get("_file"))}"><code>{esc(r.get("_file"))}</code></a>'))
    dl = "<dl>" + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in meta) + "</dl>"

    grows = []
    for g in r.get("graphs") or []:
        rel = snap.release(str(g.get("graph"))) if snap else {}
        release = esc(rel.get("kgf_version") or "")
        grows.append(f"<tr><td>{esc(g.get('graph'))}</td><td><code>{esc(g.get('namespace'))}</code></td>"
                     f"<td><code>{esc(g.get('example_id'))}</code></td><td>{esc(g.get('representation'))}</td>"
                     f"<td>{release}</td></tr>")
    graphs = ("<table><tr><th>Graph</th><th>Namespace</th><th>Example</th><th>Representation</th>"
              "<th>KGF release</th></tr>" + "".join(grows) + "</table>")

    ev = r.get("evidence") or {}
    queries = "".join(file_block(str(q), root, repo_url) for q in ev.get("queries") or [])
    counts = "".join(f"<li>{esc(c)}</li>" for c in ev.get("counts") or [])
    evidence = (f"<p>{esc(ev.get('summary'))}</p>"
                + (f"<h4>Queries</h4><ul>{queries}</ul>" if queries else "")
                + (f"<h4>Counts</h4><ul>{counts}</ul>" if counts else "")
                + (f"<p class=\"muted\">Source: {esc(ev.get('source'))}</p>" if ev.get("source") else ""))

    fms = r.get("failed_matches") or []
    failed = ("<ul>" + "".join(
        f"<li>{esc(', '.join(map(str, fm.get('graphs') or [])))}: {esc(fm.get('attempted_identifier'))} "
        f"— {esc(fm.get('reason'))}</li>" for fm in fms) + "</ul>") if fms else "<p>None recorded.</p>"

    body = (f"<p><strong>{esc(r.get('title'))}</strong></p>{dl}"
            f"<h3>Graphs and what each uses</h3>{graphs}"
            f"<h3>What the crosswalks and the connection map say</h3>{connection_map_section(r, snap)}"
            f"<h3>Evidence</h3>{evidence}"
            f"<h3>Failed matches</h3>{failed}"
            + (f"<h3>Notes</h3><p>{esc(r.get('notes'))}</p>" if r.get("notes") else ""))
    return page(rid, body, base="../")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build missing-links views.")
    parser.add_argument("--records", default="records")
    parser.add_argument("--data", default="data")
    parser.add_argument("--out", default="docs")
    parser.add_argument("--repo-url", default=REPO_URL)
    args = parser.parse_args(argv)
    records = load_records(ROOT / args.records)
    data_dir = ROOT / args.data
    snap = cm.load(data_dir) if (data_dir / "sources.json").is_file() else None
    out = Path(args.out)
    out = out if out.is_absolute() else ROOT / out
    rec_dir = out / "records"
    rec_dir.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(build_index(records), encoding="utf-8", newline="\n")
    (out / "matrix.html").write_text(build_matrix(records), encoding="utf-8", newline="\n")
    wanted = set()
    for r in records:
        name = f"{r.get('id')}.html"
        wanted.add(name)
        (rec_dir / name).write_text(build_record(r, snap, ROOT, args.repo_url), encoding="utf-8", newline="\n")
    for stale in rec_dir.glob("*.html"):
        if stale.name not in wanted:
            try:
                stale.unlink()
            except OSError as exc:
                print(f"warning: could not remove stale page {stale}: {exc}", file=sys.stderr)
    shown = out.relative_to(ROOT) if out.is_relative_to(ROOT) else out
    print(f"Wrote {len(records)} record(s) to {shown}/index.html, {shown}/matrix.html "
          f"and {len(records)} page(s) in {shown}/records/.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
