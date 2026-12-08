"""Orchestrator that hands each record to narrow, testable agents."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET

from .agents import (FileAgent, ExtractionAgent, StructureAgent, FieldAgent,
                     LogicalAgent, BusinessRuleAgent, MatchingAgent, DecisionAgent)
from .models import Finding
from .store import cached_ack, connect, find_record, save_ack, upsert


class AckAgent:
    name = "AckAgent"

    @staticmethod
    def build(filename: str, rules: dict, records: list, file_errors: list[Finding], trace: list[str], sha: str) -> dict:
        counts = Counter(record.status for record in records)
        return {
            "format": "OmniRule-ACK-v1",
            "file": filename,
            "sha256": sha,
            "processed_at_utc": datetime.now(timezone.utc).isoformat(),
            "rules_version": str(rules["version"]),
            "file_status": "REJECTED" if file_errors else "PROCESSED",
            "total": len(records),
            "accepted": counts["ACCEPTED"],
            "rejected": counts["REJECTED"],
            "review": counts["REVIEW"],
            "file_findings": [error.as_dict() for error in file_errors],
            "records": [record.result() for record in records],
            "agents_executed": trace + ["AckAgent"],
        }

    @staticmethod
    def export(ack: dict, output: Path) -> list[Path]:
        output.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9_-]", "_", Path(ack["file"]).stem)[:80] or "file"
        prefix = f"{safe}_{ack['sha256'][:10]}"
        json_path = output / f"{prefix}.ack.json"
        xml_path = output / f"{prefix}.ack.xml"
        txt_path = output / f"{prefix}.summary.txt"
        json_path.write_text(json.dumps(ack, indent=2) + "\n", encoding="utf-8")
        root = ET.Element("Acknowledgement", version="1")
        for key in ("file", "processed_at_utc", "rules_version", "file_status", "total", "accepted", "rejected", "review"):
            ET.SubElement(root, key).text = str(ack[key])
        file_errors = ET.SubElement(root, "FileFindings")
        for finding in ack["file_findings"]:
            fnode = ET.SubElement(file_errors, "Finding")
            for key, value in finding.items():
                ET.SubElement(fnode, key).text = str(value)
        transactions = ET.SubElement(root, "Transactions")
        for item in ack["records"]:
            node = ET.SubElement(transactions, "Transaction")
            for key in ("row", "record_id", "match_type", "status"):
                ET.SubElement(node, key).text = str(item[key])
            for finding in item["findings"]:
                fnode = ET.SubElement(node, "Finding")
                for key, value in finding.items():
                    ET.SubElement(fnode, key).text = str(value)
        ET.indent(root)
        ET.ElementTree(root).write(xml_path, encoding="unicode", xml_declaration=True)
        notes = [f"File: {ack['file']}", f"Rules: {ack['rules_version']}",
                 f"Total: {ack['total']} | Accepted: {ack['accepted']} | Rejected: {ack['rejected']} | Review: {ack['review']}"]
        for finding in ack["file_findings"]:
            notes.append(f"FILE ERROR [{finding['code']}]: {finding['message']}")
        for item in ack["records"]:
            notes.append(f"Row {item['row']}, ID {item['record_id'] or '(missing)'}: {item['status']} ({item['match_type']})")
            for f in item["findings"]:
                notes.append(f"  - {f['code']}: {f['message']}")
        txt_path.write_text("\n".join(notes) + "\n", encoding="utf-8")
        return [json_path, xml_path, txt_path]


class Orchestrator:
    def __init__(self, rules: dict, db_path: Path | str, output: Path | str):
        self.rules = rules
        self.db_path = db_path
        self.output = Path(output)

    def process(self, path: Path | str) -> tuple[dict, list[Path], bool]:
        path = Path(path)
        trace = []
        raw, problems = FileAgent().inspect(path, self.rules)
        trace.append("FileAgent")
        sha = hashlib.sha256(raw).hexdigest() if not problems or raw else hashlib.sha256(path.name.encode()).hexdigest()
        with connect(self.db_path) as db:
            old = cached_ack(db, sha)
            if old:
                return old, AckAgent.export(old, self.output), True
            records = []
            if not problems:
                records, extraction_problems, headers = ExtractionAgent().extract(path, raw)
                trace.append("ExtractionAgent")
                problems.extend(extraction_problems)
                if not problems:
                    problems.extend(StructureAgent().inspect(headers, self.rules))
                    trace.append("StructureAgent")
                if not problems:
                    field, logical, business = FieldAgent(), LogicalAgent(), BusinessRuleAgent()
                    matching, decision = MatchingAgent(), DecisionAgent()
                    trace += ["FieldAgent", "LogicalAgent", "BusinessRuleAgent", "MatchingAgent", "DecisionAgent"]
                    for rec in records:
                        field.check(rec, self.rules)
                        logical.check(rec, self.rules)
                        business.check(rec, self.rules)
                        pk = rec.data.get(self.rules["primary_key"], "")
                        matching.check(rec, self.rules, find_record(db, pk) if pk and not rec.findings else None)
                        decision.decide(rec)
                        if rec.status == "ACCEPTED":
                            upsert(db, pk, rec.data)
                else:
                    records = []  # The file cannot be safely evaluated record by record.
            ack = AckAgent.build(path.name, self.rules, records, problems, trace, sha)
            save_ack(db, sha, path.name, ack)  # same transaction as accepted record updates
        return ack, AckAgent.export(ack, self.output), False
