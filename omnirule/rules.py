"""Validate a small, safe JSON rules format; never execute user-supplied code."""
import json
import re
from pathlib import Path


def load_rules(path: str | Path) -> dict:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("version") is None:
        raise ValueError("Rules must be a JSON object containing a version")
    fields = raw.get("fields")
    if not isinstance(fields, dict) or not fields:
        raise ValueError("Rules must define at least one field")
    if raw.get("primary_key") not in fields:
        raise ValueError("primary_key must be in fields")
    pattern = raw.get("filename_pattern")
    if not isinstance(pattern, str) or len(pattern) > 200:
        raise ValueError("filename_pattern must be a short regular expression")
    re.compile(pattern)
    valid_types = {"str", "int", "date", "email"}
    for name, config in fields.items():
        if not isinstance(config, dict) or config.get("type") not in valid_types:
            raise ValueError(f"Unsupported field type for {name}")
        if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", name):
            raise ValueError(f"Unsupported field name: {name}")
    for condition in raw.get("conditions", []):
        if condition.get("op") not in {"date_gte", "int_gte", "one_of"}:
            raise ValueError(f"Unsupported rule operator: {condition.get('op')}")
        if condition.get("field") not in fields:
            raise ValueError("A rule references an unknown field")
        if condition["op"] == "date_gte" and condition.get("other_field") not in fields:
            raise ValueError("Date comparison references an unknown field")
    return raw
