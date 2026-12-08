"""Run with: python -m unittest discover -s tests -v"""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from omnirule.knowledge import add_source, answer, retrieve, summarize
from omnirule.rules import load_rules
from omnirule.store import connect, find_record, seed_records
from omnirule.workflow import Orchestrator

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "rules/customer_rules.json"
FIELDS = ["customer_id", "name", "email", "age", "start_date", "end_date", "status"]


class AgentWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.db = self.base / "test.db"
        self.out = self.base / "acks"
        self.rules = load_rules(RULES)

    def write_csv(self, name, records, fields=FIELDS):
        path = self.base / name
        with path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=fields)
            writer.writeheader()
            writer.writerows(records)
        return path

    def record(self, **kwargs):
        row = dict(customer_id="C999", name="Test Customer", email="test@example.test", age="23",
                   start_date="2026-01-01", end_date="2026-12-31", status="ACTIVE")
        row.update(kwargs)
        return row

    def process(self, path):
        return Orchestrator(self.rules, self.db, self.out).process(path)

    def test_demo_matches_expected_counts_and_never_changes_rejected_data(self):
        with connect(self.db) as db:
            seed_records(db, ROOT / "examples/reference_customers.csv")
        ack, files, reused = self.process(ROOT / "examples/inbound/CUSTOMERS_20261207_001.csv")
        self.assertEqual((ack["total"], ack["accepted"], ack["rejected"], ack["review"]), (7, 3, 4, 0))
        self.assertEqual(len(files), 3)
        self.assertFalse(reused)
        statuses = {r["record_id"]: (r["status"], r["match_type"]) for r in ack["records"]}
        self.assertEqual(statuses["C100"], ("REJECTED", "DUPLICATE"))
        self.assertEqual(statuses["C200"], ("ACCEPTED", "UPDATE"))
        self.assertEqual(statuses["C300"], ("ACCEPTED", "NEW"))
        with connect(self.db) as db:
            self.assertIsNone(find_record(db, "C301"))
            self.assertEqual(find_record(db, "C200")["end_date"], "2026-12-31")

    def test_process_same_file_twice_is_idempotent(self):
        source = self.write_csv("CUSTOMERS_20261207_002.csv", [self.record()])
        first, _, was_cached = self.process(source)
        second, _, now_cached = self.process(source)
        self.assertFalse(was_cached)
        self.assertTrue(now_cached)
        self.assertEqual(first, second)
        with connect(self.db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM records").fetchone()[0], 1)

    def test_wrong_filename_produces_file_level_ack(self):
        source = self.write_csv("wrong_name.csv", [self.record()])
        ack, _, _ = self.process(source)
        self.assertEqual(ack["file_status"], "REJECTED")
        self.assertEqual(ack["file_findings"][0]["code"], "FILE_NAME")
        with connect(self.db) as db:
            self.assertIsNone(find_record(db, "C999"))

    def test_invalid_date_and_missing_required_value(self):
        source = self.write_csv("CUSTOMERS_20261207_003.csv", [self.record(name="", end_date="2025-01-01")])
        ack, _, _ = self.process(source)
        codes = [f["code"] for f in ack["records"][0]["findings"]]
        self.assertIn("FIELD_REQUIRED", codes)
        self.assertIn("034", codes)
        self.assertEqual(ack["rejected"], 1)

    def test_missing_column_is_file_error(self):
        columns = [c for c in FIELDS if c != "email"]
        source = self.write_csv("CUSTOMERS_20261207_004.csv", [{k: v for k, v in self.record().items() if k != "email"}], columns)
        ack, _, _ = self.process(source)
        self.assertEqual(ack["file_status"], "REJECTED")
        self.assertEqual(ack["file_findings"][0]["code"], "STRUCTURE_MISSING")

    def test_existing_id_with_different_name_requires_review(self):
        with connect(self.db) as db:
            seed_records(db, ROOT / "examples/reference_customers.csv")
        source = self.write_csv("CUSTOMERS_20261207_005.csv", [self.record(customer_id="C100", name="Someone Else")])
        ack, _, _ = self.process(source)
        self.assertEqual((ack["review"], ack["accepted"]), (1, 0))
        self.assertEqual(ack["records"][0]["match_type"], "CONFLICT")
        with connect(self.db) as db:
            self.assertEqual(find_record(db, "C100")["name"], "Alice Johnson")

    def test_xml_and_json_are_processed(self):
        data = self.record(customer_id="C900")
        path = self.base / "CUSTOMERS_20261207_006.xml"
        path.write_text("<records><record>" + "".join(f"<{k}>{v}</{k}>" for k, v in data.items()) + "</record></records>")
        ack, _, _ = self.process(path)
        self.assertEqual(ack["accepted"], 1)
        json_path = self.base / "CUSTOMERS_20261207_007.json"
        json_path.write_text(json.dumps({"records": [self.record(customer_id="C901")]}))
        ack, _, _ = self.process(json_path)
        self.assertEqual(ack["accepted"], 1)

    def test_xml_doctype_is_rejected(self):
        path = self.base / "CUSTOMERS_20261207_008.xml"
        path.write_text('<!DOCTYPE foo [<!ENTITY x "hello">]><records><record /></records>')
        ack, _, _ = self.process(path)
        self.assertEqual(ack["file_status"], "REJECTED")
        self.assertEqual(ack["file_findings"][0]["code"], "EXTRACT_ERROR")

    def test_knowledge_search_and_summary(self):
        store = self.base / "knowledge.jsonl"
        content = "Employees receive 15 days of annual vacation leave. Security training is required yearly."
        add_source(store, "sample_policy.txt", content)
        matches = retrieve(store, "vacation leave")
        self.assertTrue(matches)
        self.assertIn("sample_policy.txt", answer("vacation leave", matches))
        self.assertIn("15 days", summarize(content))


if __name__ == "__main__":
    unittest.main()
