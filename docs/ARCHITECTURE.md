# How the agents work (technical notes)

This project borrows the *idea* of a staged file-validation and acknowledgment workflow. It does **not** contain any real WCIS code, data, state rules, or schemas.

```text
inbox file (CSV / JSON / XML)
        |
     FileAgent ---------------> file-level error ACK
        |
   ExtractionAgent -----------> extraction error ACK
        |
   StructureAgent ------------> missing-columns ACK
        |
  for each record:
        |
     FieldAgent
        v
     LogicalAgent
        v
     BusinessRuleAgent
        v
     MatchingAgent <---------> local SQLite reference records
        v
     DecisionAgent
        v
  accepted records -----------> local SQLite updates
        |
      AckAgent ---------------> JSON, XML and TXT feedback
```

The `Orchestrator` chooses the sequence. Agents are small Python classes with one job each. The system passes a shared `Record` object between agents, including findings and a decision. A rejected record never changes the database; a conflict is marked for review and never changes it either. Each processed file's SHA-256 hash and ACK are saved in SQLite to make reprocessing safe.

**This first version does not use an LLM for validation.** A model would be unreliable as the final authority on dates or required fields. The optional local Ollama model is used only for explaining evidence from knowledge files.

## Rules

Look in `rules/customer_rules.json`. It defines the valid filename, required fields, data formats, date comparison, minimum age and accepted status values. The business rules use allowlisted operators (`int_gte`, `date_gte`, `one_of`). No Python code from a JSON rules file is executed.

To adapt this project to another business, start by changing the fields, file naming pattern and conditions. The current matching demo uses `customer_id` and a name comparison; production matching would need a configurable, approved identity policy.

## Data boundaries

- The demo runs on a local computer using SQLite and Python standard library.
- The input folder is not a web server. `watch` polls it for finished files.
- ACK files contain record identifiers and error messages, not entire input records.
- Knowledge file text is saved in local `data/knowledge.jsonl`; consider it sensitive.
- Local Ollama integration sends retrieved text to `127.0.0.1:11434` only. Verify the selected local model's runtime/network settings.
- Web ingestion is limited to public HTTPS pages and is opt-in. The URL check is *not* a complete defense against DNS rebinding; **do not enable it on a sensitive network without additional proxy/network controls**.
- Optional OCR extracts text from images, not image semantics. Optional video extraction transcribes speech, not every visual frame.

## Gaps before enterprise use

This is an educational proof of concept, not certified enterprise software. Missing pieces include XSD validation, schemas per client, organization identity and roles, queueing and distributed locking, larger-scale file parsing, complete SSRF containment, multi-tenancy, policy approvals, comprehensive audit logging, encryption/key management, automated transaction recovery, business-specific ACK formats, security assessment, and production-grade agent permissions.

For production, put the workflow behind an approved queue and isolated workers; make storage operations atomic and use organization-managed authentication, model serving and monitoring. Test each agent against the legacy rules and known expected ACKs before making any live decisions.
