# AI-Agents — OmniRule AI (Student Project)

Hi! I built this project to understand how different AI agents can work together to check files and give useful feedback. The idea came from systems where people send files, the system checks them one step at a time, compares the information with what is already stored, and sends an acknowledgment (ACK) saying what was accepted or rejected.

**This is a working beginner-friendly prototype, not a bank or government production system.** Everything in the sample files is made up. No real customer information is included.

## What does this project do?

Imagine a company receives a spreadsheet with customer records. Checking everything by hand takes time. In my project, each small agent has its own job:

1. **File Agent:** Is the filename correct? Is the type supported?
2. **Extraction Agent:** Can we read the rows inside the file?
3. **Structure Agent:** Are the expected columns there?
4. **Field Agent:** Are the required values present and in the right format?
5. **Logical Agent:** Do the dates make sense?
6. **Business Rule Agent:** Does the record follow company rules, like minimum age?
7. **Matching Agent:** Is this customer new, already present, changed, or conflicting?
8. **Decision Agent:** Should the record be accepted, rejected, or sent for review?
9. **ACK Agent:** Write the results into JSON, XML, and a simple text report.

One main **Orchestrator** calls these agents in order. The rules decide the result, not a language model guessing whether the data is right.

There is also a small **Knowledge Assistant**. You can give it a text file, search for answers, and summarize it. For more natural answers, you can optionally connect a **local Ollama AI model**. It does not require OpenAI or any paid API key.

## How the workflow looks

```text
Customer file arrives in a folder
            |
       File checks
            |
       Read records
            |
       Check columns
            |
       Check fields
            |
       Check dates
            |
     Check business rules
            |
   Compare with local database
            |
   Accept / Reject / Review
            |
       Create ACK files
```

## What do I need?

- A laptop with **Python 3.10 or newer**.
- Terminal on Mac/Linux or PowerShell on Windows.
- No paid account, API key, external database, or frontend is needed for the main demo.

## Step 1: Download and open the project

In a terminal, type:

```bash
git clone https://github.com/Jashwanth248/AI-Agents.git
cd AI-Agents
```

Or use GitHub's green **Code → Download ZIP** button, unzip it, and open a terminal inside that folder.

## Step 2: Run the main example

On Mac/Linux:

```bash
python3 -m omnirule demo
```

On Windows:

```powershell
py -m omnirule demo
```

That is all you need for the main demo! Python creates a small local SQLite database, loads two fictional customers, checks a seven-row CSV file, and writes ACK reports.

**Expected result:**

```text
Finished processing.
File status: PROCESSED | Total: 7 | Accepted: 3 | Rejected: 4 | Review: 0
```

The accepted rows are two new customers and one update. The rejected rows are one duplicate, one underage record, one invalid date, and one missing name.

## Step 3: See the results

Open the `output/` folder after the demo. You will find three files:

| File | Meaning |
| --- | --- |
| `*.ack.json` | Full structured results for a program |
| `*.ack.xml` | An acknowledgment in XML format |
| `*.summary.txt` | Easy-to-read reasons for each decision |

In the summary file you will see which row passed or failed, which rule failed, and the error code. For example, **034** means the end date was earlier than the start date.

## Step 4: Test your own data

You can copy the example CSV file, change some values, and give it a **new valid filename** such as `CUSTOMERS_20261207_002.csv`.

Then run:

```bash
python3 -m omnirule process examples/inbound/CUSTOMERS_20261207_002.csv --db data/demo.db --out output
```

Change the path to the actual location of your copied file. Valid names follow `CUSTOMERS_YYYYMMDD_001.csv` (or `.json` / `.xml`). Use a new file name and different contents for a new test.

**Things worth testing:** Make the age 17, leave a required field blank, change the end date to before the start date, submit a duplicate ID, or give the file a wrong name. The agents should produce readable errors.

The first time you process a file with a *new* database, you can add starting records using:

```bash
python3 -m omnirule process examples/inbound/CUSTOMERS_20261207_001.csv --db data/custom.db --out output --seed examples/reference_customers.csv
```

The system remembers accepted records in the local database. If you run the **same exact file twice**, it reuses the previous ACK instead of inserting the data again.

## Step 5: Try folder monitoring (no frontend)

Place a complete CSV, JSON, or XML file into an `inbox` folder, then run:

```bash
python3 -m omnirule watch --once
```

It checks the inbox one time, puts valid processed files in `archive/`, bad files in `quarantine/`, and puts reports in `output/`. If you want it to keep checking the folder:

```bash
python3 -m omnirule watch
```

Use **Ctrl+C** to stop. In a real upload system, files should be copied under a temporary name and renamed only after the transfer is complete. The watcher is a local demo and is not a production file-transfer service.

## Step 6: Try the knowledge assistant

I added a fictional employee policy so it is easy to test without private information.

**Add the document:**

```bash
python3 -m omnirule ingest examples/knowledge/sample_policy.txt
```

**Ask something about it:**

```bash
python3 -m omnirule ask "How many vacation leave days do employees get?"
```

Without a language model, this shows matching passages and their source. It does not pretend to understand things that it cannot find.

**Get a basic summary:**

```bash
python3 -m omnirule summarize examples/knowledge/sample_policy.txt
```

This basic summary selects the first few sentences. It is not AI-generated in the no-model version.

### Optional: Get AI-written answers privately

If you already have Ollama installed and a model downloaded, start Ollama locally and run:

```bash
python3 -m omnirule ask "How much vacation leave is provided?" --ollama-model YOUR_INSTALLED_MODEL
```

Replace `YOUR_INSTALLED_MODEL` with the actual model on your machine. The app calls only your local Ollama server at `127.0.0.1:11434`. Check the model's licensing and network settings for your organization. AI-generated answers may still be wrong; the app also shows source passages.

### Other document types

The basic knowledge feature accepts text, Markdown, HTML, CSV, JSON and XML immediately. For the formats below, install extra Python packages:

```bash
python3 -m pip install -r requirements-optional.txt
```

- **PDF:** Extracts text using `pypdf` (scanned PDFs may need OCR).
- **Word:** Reads paragraphs from `.docx` files.
- **Excel:** Reads cells from `.xlsx` files.
- **Images:** OCR from PNG/JPG using `pytesseract`; Tesseract OCR must also be installed on your computer. This reads text in pictures, not the whole scene.
- **Video/audio:** Optional transcription. Install `faster-whisper` and FFmpeg, then pass `--video-model-path` pointing to a **pre-downloaded local model folder**. It transcribes audio; it does not inspect each frame.
- **Website link:** An opt-in public HTTPS text/HTML page can be ingested using `python3 -m omnirule ingest "https://example.com" --url`. This makes an external network request and should not be used inside a sensitive organization without extra network controls.

For example, after installing PDF support:

```bash
python3 -m omnirule ingest my_notes.pdf
python3 -m omnirule ask "What is mentioned about testing?"
```

## Step 7: Run the automated tests

No test packages are required. In the project folder:

```bash
python3 -m unittest discover -s tests -v
```

The tests check date errors, missing fields, new and existing customers, conflicts, duplicate files, XML/JSON input, blocked XML entities, and knowledge search.

## Where are the files?

```text
AI-Agents/
├── omnirule/               Main Python code and small agents
│   ├── agents.py           File, structure, field, date and business agents
│   ├── workflow.py         Orchestrator and ACK generator
│   ├── store.py            Local SQLite database
│   ├── rules.py            Rule configuration checks
│   ├── knowledge.py        Document extraction and local Q&A
│   └── __main__.py         Commands you run in the terminal
├── rules/                  Company rules in JSON
├── examples/               Completely fictional test files
├── tests/                  Automated tests
├── docs/ARCHITECTURE.md    More technical explanation
└── README.md               This guide
```

Folders like `data/`, `output/` and `inbox/` are created when needed and are ignored by Git so personal data is not committed by accident.

## What is done, and what still needs work?

**Working now:** Multiple small processing agents, filename and field checks, date and business rules, new/update/duplicate/conflict detection, a local SQLite database, folder scanning, JSON/XML/text acknowledgments, document text extraction, local search, basic summaries and an optional local Ollama question-answering step.

**Not built yet:** A full autonomous LLM-based agent planner, complex document understanding, video frame reasoning, XSD validation, bank-grade security, production deployment, advanced business rule administration, or true organization-specific integrations. This version is a learning project and a strong starting point, not a ready-to-deploy enterprise platform.

## Why this project matters to me

I wanted to show how a large job can be divided into smaller parts instead of writing one long script. Every agent has one clear responsibility, so it is easier to find an error, test a rule, and make changes later. The main lesson for me was that AI is useful for explaining information, but important validation decisions should still be checked by code that follows clear rules.

**Privacy reminder:** Never add real customer records, passwords, internal company files, or organization documents to a public GitHub repository. Sample customer data in this project is fictional.
