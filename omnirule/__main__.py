"""Simple command line entry point. Run `python -m omnirule --help`."""
import argparse
from pathlib import Path
import shutil
import time

from .knowledge import add_source, answer, extract_local, extract_public_url, retrieve, summarize
from .rules import load_rules
from .store import connect, seed_records
from .workflow import Orchestrator

ROOT = Path(__file__).resolve().parent.parent


def process_file(path: str | Path, rules: str | Path, db: str | Path, out: str | Path, seed: str | None = None):
    config = load_rules(rules)
    if seed:
        with connect(db) as connection:
            seed_records(connection, seed, config["primary_key"])
    ack, files, reused = Orchestrator(config, db, out).process(path)
    print("Already processed (re-exported original ACK)." if reused else "Finished processing.")
    print(f"File status: {ack['file_status']} | Total: {ack['total']} | Accepted: {ack['accepted']} | Rejected: {ack['rejected']} | Review: {ack['review']}")
    for f in files:
        print("Created:", f)
    return ack


def watch_folder(args):
    inbox = Path(args.inbox)
    inbox.mkdir(parents=True, exist_ok=True)
    finished, quarantine = Path(args.archive), Path(args.quarantine)
    finished.mkdir(parents=True, exist_ok=True)
    quarantine.mkdir(parents=True, exist_ok=True)
    print(f"Watching {inbox} (Ctrl+C to stop). Upload fully, then rename into this folder.")
    while True:
        for path in sorted(inbox.iterdir()):
            if path.is_symlink() or not path.is_file() or path.suffix.lower() not in {".csv", ".json", ".xml"}:
                continue
            try:
                ack = process_file(path, args.rules, args.db, args.out)
                target_folder = finished if ack["file_status"] == "PROCESSED" else quarantine
                destination = target_folder / path.name
                if destination.exists():
                    destination = target_folder / f"{path.stem}_{int(time.time_ns())}{path.suffix}"
                shutil.move(str(path), str(destination))
            except Exception as exc:
                print(f"Could not process {path.name}: {exc}. File was left in inbox.")
        if args.once:
            break
        time.sleep(max(1, args.interval))


def main():
    parser = argparse.ArgumentParser(description="OmniRule AI: a private file processing and knowledge demo")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo", help="Run the ready-made validation example")
    p = sub.add_parser("process", help="Check a CSV/JSON/XML file and produce ACK reports")
    p.add_argument("file")
    p.add_argument("--rules", default=str(ROOT / "rules/customer_rules.json"))
    p.add_argument("--db", default="data/records.db")
    p.add_argument("--out", default="output")
    p.add_argument("--seed", help="Optional starting records CSV")
    w = sub.add_parser("watch", help="Monitor incoming files and move them after processing")
    w.add_argument("--inbox", default="inbox")
    w.add_argument("--archive", default="archive")
    w.add_argument("--quarantine", default="quarantine")
    w.add_argument("--rules", default=str(ROOT / "rules/customer_rules.json"))
    w.add_argument("--db", default="data/records.db")
    w.add_argument("--out", default="output")
    w.add_argument("--interval", type=int, default=3)
    w.add_argument("--once", action="store_true", help="Check inbox one time, then stop")
    ingest = sub.add_parser("ingest", help="Store searchable text from a file or approved public webpage")
    ingest.add_argument("source")
    ingest.add_argument("--knowledge", default="data/knowledge.jsonl")
    ingest.add_argument("--url", action="store_true", help="Source is an external public HTTPS URL")
    ingest.add_argument("--video-model-path", help="Path to an already downloaded local Whisper model")
    ask = sub.add_parser("ask", help="Find relevant local passages; optionally answer with local Ollama")
    ask.add_argument("question")
    ask.add_argument("--knowledge", default="data/knowledge.jsonl")
    ask.add_argument("--ollama-model", help="An already installed model in your local Ollama")
    sm = sub.add_parser("summarize", help="Make a simple extractive summary of a local file")
    sm.add_argument("source")
    sm.add_argument("--video-model-path")
    args = parser.parse_args()
    if args.command == "demo":
        root = Path.cwd()
        db = root / "data/demo.db"
        if db.exists():
            db.unlink()  # Only reset the dedicated demo database, never records.db
        process_file(ROOT / "examples/inbound/CUSTOMERS_20261207_001.csv",
                     ROOT / "rules/customer_rules.json", db, root / "output",
                     seed=str(ROOT / "examples/reference_customers.csv"))
    elif args.command == "process":
        process_file(args.file, args.rules, args.db, args.out, args.seed)
    elif args.command == "watch":
        watch_folder(args)
    elif args.command == "ingest":
        content = extract_public_url(args.source) if args.url else extract_local(args.source, args.video_model_path)
        chunks = add_source(args.knowledge, args.source, content)
        print(f"Saved {chunks} searchable sections in {args.knowledge}")
    elif args.command == "ask":
        print(answer(args.question, retrieve(args.knowledge, args.question), args.ollama_model))
    elif args.command == "summarize":
        print(summarize(extract_local(args.source, args.video_model_path)))


if __name__ == "__main__":
    main()
