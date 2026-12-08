"""One small agent per responsibility. Agent results are passed in a fixed order.

These are tool-based agents, not autonomous LLMs. Critical decisions are deterministic.
"""
import csv
import hashlib
import io
import json
import re
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

from .models import Finding, Record


class FileAgent:
    name = "FileAgent"

    def inspect(self, path: Path, rules: dict) -> tuple[bytes, list[Finding]]:
        errors = []
        if path.is_symlink() or not path.is_file():
            return b"", [Finding("FILE_UNSAFE", "Only regular files are allowed", self.name)]
        if not re.fullmatch(rules["filename_pattern"], path.name):
            errors.append(Finding("FILE_NAME", "Filename does not follow the required pattern", self.name))
        if path.suffix.lower() not in {".csv", ".json", ".xml"}:
            errors.append(Finding("FILE_TYPE", "Only CSV, JSON and XML transactions are supported", self.name))
        max_bytes = min(int(rules.get("max_file_bytes", 2_000_000)), 5_000_000)
        if path.stat().st_size > max_bytes:
            errors.append(Finding("FILE_SIZE", f"File is over the {max_bytes} byte limit", self.name))
            return b"", errors
        return path.read_bytes(), errors


class ExtractionAgent:
    name = "ExtractionAgent"

    def extract(self, path: Path, raw: bytes) -> tuple[list[Record], list[Finding], list[str]]:
        try:
            decoded = raw.decode("utf-8-sig")
            if path.suffix.lower() == ".csv":
                reader = csv.DictReader(io.StringIO(decoded))
                headers = list(reader.fieldnames or [])
                if not headers or len(set(headers)) != len(headers):
                    raise ValueError("CSV has no header or has repeated column names")
                data = [dict(row) for row in reader]
            elif path.suffix.lower() == ".json":
                obj = json.loads(decoded)
                data = obj.get("records") if isinstance(obj, dict) else obj
                if not isinstance(data, list):
                    raise ValueError("JSON must be a list or contain a 'records' list")
                headers = sorted({str(k) for row in data if isinstance(row, dict) for k in row})
            elif path.suffix.lower() == ".xml":
                if "<!DOCTYPE" in decoded.upper() or "<!ENTITY" in decoded.upper():
                    raise ValueError("DTD and XML entities are not allowed")
                root = ET.fromstring(decoded)
                if root.tag != "records":
                    raise ValueError("XML root element must be <records>")
                data = [{child.tag: (child.text or "") for child in row} for row in root.findall("record")]
                headers = sorted({k for row in data for k in row})
            else:
                raise ValueError("Unsupported input format")
            if not data:
                raise ValueError("File has no records")
            if len(data) > 10_000:
                raise ValueError("Maximum 10,000 records per file")
            if any(not isinstance(r, dict) for r in data):
                raise ValueError("Every record must be an object")
            return [Record(row=i + 1, data=r) for i, r in enumerate(data)], [], headers
        except (UnicodeDecodeError, csv.Error, json.JSONDecodeError, ET.ParseError, ValueError) as exc:
            return [], [Finding("EXTRACT_ERROR", str(exc), self.name)], []


class StructureAgent:
    name = "StructureAgent"

    def inspect(self, headers: list[str], rules: dict) -> list[Finding]:
        required = [k for k, v in rules["fields"].items() if v.get("required")]
        missing = [key for key in required if key not in headers]
        return [Finding("STRUCTURE_MISSING", f"Required column is missing: {key}", self.name, key) for key in missing]


class FieldAgent:
    name = "FieldAgent"

    def check(self, rec: Record, rules: dict) -> None:
        for field, options in rules["fields"].items():
            value = rec.data.get(field, "")
            if value is None:
                value = ""
            value = str(value).strip()
            rec.data[field] = value
            if not value:
                if options.get("required"):
                    rec.findings.append(Finding("FIELD_REQUIRED", f"{field} is required", self.name, field))
                continue
            try:
                kind = options["type"]
                if kind == "int":
                    if not re.fullmatch(r"-?\d+", value):
                        raise ValueError()
                    int(value)
                elif kind == "date":
                    date.fromisoformat(value)
                elif kind == "email":
                    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
                        raise ValueError()
            except ValueError:
                rec.findings.append(Finding("FIELD_FORMAT", f"Invalid {options['type']} value for {field}", self.name, field))


class LogicalAgent:
    name = "LogicalAgent"

    def check(self, rec: Record, rules: dict) -> None:
        for rule in rules.get("conditions", []):
            if rule["op"] != "date_gte":
                continue
            first = rec.data.get(rule["field"], "")
            second = rec.data.get(rule["other_field"], "")
            if not first or not second:
                continue
            try:
                if date.fromisoformat(first) < date.fromisoformat(second):
                    rec.findings.append(Finding(rule["code"], rule["message"], self.name, rule["field"]))
            except ValueError:
                pass  # The FieldAgent has already reported an invalid date.


class BusinessRuleAgent:
    name = "BusinessRuleAgent"

    def check(self, rec: Record, rules: dict) -> None:
        for rule in rules.get("conditions", []):
            value = rec.data.get(rule["field"], "")
            if not value or rule["op"] == "date_gte":
                continue
            valid = True
            if rule["op"] == "int_gte":
                try:
                    valid = int(value) >= int(rule["value"])
                except ValueError:
                    continue
            elif rule["op"] == "one_of":
                valid = value in rule["values"]
            if not valid:
                rec.findings.append(Finding(rule["code"], rule["message"], self.name, rule["field"]))


class MatchingAgent:
    name = "MatchingAgent"

    def check(self, rec: Record, rules: dict, existing: dict | None) -> None:
        if rec.findings:
            return
        if existing is None:
            rec.match_type = "NEW"
        elif existing == rec.data:
            rec.match_type = "DUPLICATE"
            rec.findings.append(Finding("MATCH_DUPLICATE", "Record has already been submitted", self.name))
        elif existing.get("name") != rec.data.get("name"):
            rec.match_type = "CONFLICT"
            rec.findings.append(Finding("MATCH_CONFLICT", "Existing ID has a different name; review required", self.name, "name", "REVIEW"))
        else:
            rec.match_type = "UPDATE"


class DecisionAgent:
    name = "DecisionAgent"

    def decide(self, rec: Record) -> None:
        if any(f.action == "REJECT" for f in rec.findings):
            rec.status = "REJECTED"
        elif rec.findings:
            rec.status = "REVIEW"
        else:
            rec.status = "ACCEPTED"
