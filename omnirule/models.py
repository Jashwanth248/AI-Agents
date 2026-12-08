"""Small shared models passed from one specialist agent to the next."""
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Finding:
    code: str
    message: str
    agent: str
    field: str = ""
    action: str = "REJECT"  # REJECT or REVIEW

    def as_dict(self) -> dict[str, str]:
        return vars(self).copy()


@dataclass
class Record:
    row: int
    data: dict[str, Any]
    findings: list[Finding] = field(default_factory=list)
    match_type: str = "NOT_CHECKED"
    status: str = "PENDING"

    def result(self) -> dict[str, Any]:
        # The ACK contains identifiers and findings, not the full customer record.
        return {
            "row": self.row,
            "record_id": str(self.data.get("customer_id", "")),
            "match_type": self.match_type,
            "status": self.status,
            "findings": [x.as_dict() for x in self.findings],
        }
