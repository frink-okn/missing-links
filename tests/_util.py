"""Shared helpers for the missing-links tests. Standard library plus PyYAML."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import yaml  # noqa: E402

import connection_map as cm  # noqa: E402

SNAP = cm.load(ROOT / "data")
RECORDS = sorted((ROOT / "records").rglob("*.yaml"))


def load_record(name: str) -> dict:
    path = next(p for p in RECORDS if p.stem == name)
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def write_record(tmp: Path, data: dict, name: str | None = None) -> Path:
    data = copy.deepcopy(data)
    path = tmp / f"{name or data['id']}.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path
