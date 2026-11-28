"""Validate the agent skills under .claude/skills/.

For every skill folder this checks:

- it has a SKILL.md with YAML front matter;
- name is lower-case letters, numbers and hyphens (at most 64), and
  equals the folder name; description is present and at most 1,024
  characters; argument-hint, if present, is a string;
- the skill points the agent to AGENTS.md, whose rules it must follow;
- every repository path it names in backticks exists (paths with a
  <placeholder> are skipped);
- every `python3 scripts/X.py SUBCOMMAND` it tells the agent to run
  names a script that exists and a subcommand that script accepts;
- every offline command in a ```bash block that has no placeholder
  actually runs and exits 0 (commands that need the network, grep,
  and the record/test commands CI already runs are not executed);
- it contains nothing that looks like a secret.

No network calls. Python standard library plus PyYAML.

Usage:
    python3 scripts/validate_skills.py [--skills .claude/skills] [--no-run]
"""

from __future__ import annotations

import argparse
import re
import shlex
import subprocess
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    print("PyYAML is required: pip install pyyaml", file=sys.stderr)
    sys.exit(2)

ROOT = Path(__file__).resolve().parent.parent
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
PATH_RE = re.compile(r"`((?:scripts|data|records|schema|evidence|docs|tests|\.claude|\.github)/[^`\s]*"
                     r"|[A-Z][A-Z_]*\.md)`")
CMD_RE = re.compile(r"python3\s+(scripts/[\w.-]+\.py)(?:\s+([a-z][\w-]*))?")
FENCE_RE = re.compile(r"```bash\n(.*?)```", re.S)
SECRET_RE = re.compile(r"(sk-ant-[A-Za-z0-9_-]{8,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
                       r"|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----)")
NETWORK_SCRIPTS = {"scripts/kgf_live.py"}
NOT_RUN_SCRIPTS = {"scripts/validate_records.py", "scripts/build_views.py",
                   "scripts/validate_skills.py", "scripts/snapshot_connection_map.py"}


def front_matter(text: str) -> tuple[dict | None, str, str | None]:
    if not text.startswith("---\n"):
        return None, text, "SKILL.md must start with YAML front matter between '---' lines"
    end = text.find("\n---", 4)
    if end < 0:
        return None, text, "front matter is not closed with '---'"
    try:
        meta = yaml.safe_load(text[4:end])
    except yaml.YAMLError as exc:
        return None, text, f"front matter is not valid YAML: {exc}"
    if not isinstance(meta, dict):
        return None, text, "front matter must be a mapping"
    return meta, text[end + 4:], None


def subcommands(script: Path) -> set[str] | None:
    """Subcommands an argparse script accepts, read from its --help."""
    r = subprocess.run([sys.executable, str(script), "--help"], capture_output=True, text=True,
                       cwd=ROOT, timeout=60)
    if r.returncode != 0:
        return None
    m = re.search(r"\{([a-z0-9,_-]+)\}", r.stdout)
    return set(m.group(1).split(",")) if m else set()


def check_skill(folder: Path, run: bool = True, root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    rel = folder.relative_to(root) if folder.is_relative_to(root) else folder
    skill = folder / "SKILL.md"
    if not skill.is_file():
        return [f"{rel}: missing SKILL.md"]
    text = skill.read_text(encoding="utf-8")
    meta, body, err = front_matter(text)
    if err:
        return [f"{rel}/SKILL.md: {err}"]
    name = meta.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name) or len(name) > 64:
        errors.append(f"{rel}/SKILL.md: name must be lower-case letters, numbers and hyphens, at most 64")
    elif name != folder.name:
        errors.append(f"{rel}/SKILL.md: name '{name}' must equal the folder name '{folder.name}'")
    desc = meta.get("description")
    if not isinstance(desc, str) or not desc.strip():
        errors.append(f"{rel}/SKILL.md: description is required")
    elif len(desc) > 1024:
        errors.append(f"{rel}/SKILL.md: description is {len(desc)} characters; the limit is 1,024")
    if "argument-hint" in meta and not isinstance(meta["argument-hint"], str):
        errors.append(f"{rel}/SKILL.md: argument-hint must be a string")
    if not body.strip():
        errors.append(f"{rel}/SKILL.md: the body is empty")
    if "AGENTS.md" not in body:
        errors.append(f"{rel}/SKILL.md: must tell the agent to follow AGENTS.md")
    if SECRET_RE.search(text):
        errors.append(f"{rel}/SKILL.md: contains something that looks like a secret")

    for p in sorted(set(PATH_RE.findall(body))):
        if "<" in p or "*" in p or "..." in p:
            continue
        if not (root / p.rstrip("/")).exists():
            errors.append(f"{rel}/SKILL.md: names `{p}`, which does not exist in the repository")

    cache: dict[str, set[str] | None] = {}
    for script, sub in sorted(set(CMD_RE.findall(body))):
        sp = root / script
        if not sp.is_file():
            errors.append(f"{rel}/SKILL.md: runs {script}, which does not exist")
            continue
        if script not in cache:
            cache[script] = subcommands(sp)
        subs = cache[script]
        if subs is None:
            errors.append(f"{rel}/SKILL.md: {script} --help fails")
        elif sub and subs and sub not in subs:
            errors.append(f"{rel}/SKILL.md: {script} has no subcommand '{sub}' "
                          f"(it has: {', '.join(sorted(subs))})")

    if run:
        for block in FENCE_RE.findall(body):
            for line in block.splitlines():
                line = line.strip()
                m = CMD_RE.match(line)
                if not m or "<" in line or m.group(1) in NETWORK_SCRIPTS | NOT_RUN_SCRIPTS:
                    continue
                if "export-catalog-query" in line:
                    continue  # writes files; covered by the unit tests
                r = subprocess.run([sys.executable, *shlex.split(line)[1:]], capture_output=True,
                                   text=True, cwd=root, timeout=120)
                if r.returncode != 0:
                    errors.append(f"{rel}/SKILL.md: example command failed ({r.returncode}): {line}\n"
                                  f"      {(r.stderr or r.stdout).strip().splitlines()[-1:] }")
    return errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Validate agent skills.")
    ap.add_argument("--skills", default=".claude/skills")
    ap.add_argument("--no-run", action="store_true", help="do not execute example commands")
    args = ap.parse_args(argv)
    sdir = ROOT / args.skills
    folders = sorted(p for p in sdir.iterdir() if p.is_dir()) if sdir.is_dir() else []
    if not folders:
        print(f"No skills found under {sdir}")
        return 1
    errors: list[str] = []
    for f in folders:
        errors.extend(check_skill(f, run=not args.no_run))
    if errors:
        print(f"{len(errors)} problem(s) in {len(folders)} skill(s):")
        for e in errors:
            print(f"  - {e}")
        return 1
    print(f"OK: {len(folders)} skill(s) valid: {', '.join(f.name for f in folders)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
