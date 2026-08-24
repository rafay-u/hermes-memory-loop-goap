#!/usr/bin/env python3
"""
Qdrant Payload Schema Validation

Validates memory records against the expected schema before upsert.
Used by Hermes loop and orchestration gate.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


class MemoryStatus(str, Enum):
    HYPOTHESIS = "hypothesis"
    OBSERVED = "observed"
    CONFIRMED = "confirmed"
    SUPERSEDED = "superseded"
    FAILED = "failed"


class MemorySource(str, Enum):
    SELF_DIAGNOSED = "self-diagnosed"
    AGENT_SUGGESTED = "agent-suggested"
    HUMAN_CONFIRMED = "human-confirmed"
    GOAP_RESEARCH = "goap-research"
    MANUAL = "manual"


# Required fields in payload
REQUIRED_FIELDS = [
    "problem",
    "solution", 
    "status",
    "evidence",
    "scope",
    "created_at",
    "last_verified_at",
    "source",
]

# Optional fields
OPTIONAL_FIELDS = ["supersedes"]


@dataclass
class ValidationResult:
    valid: bool
    errors: List[str]
    warnings: List[str]


def validate_payload(payload: Dict[str, Any]) -> ValidationResult:
    """Validate a memory payload against the schema"""
    errors = []
    warnings = []
    
    # Check required fields
    for field in REQUIRED_FIELDS:
        if field not in payload:
            errors.append(f"Missing required field: {field}")
        elif payload[field] is None:
            errors.append(f"Field '{field}' is null")
    
    # Validate status enum
    if "status" in payload:
        if payload["status"] not in [s.value for s in MemoryStatus]:
            errors.append(f"Invalid status: {payload['status']}. Must be one of {[s.value for s in MemoryStatus]}")
    
    # Validate source enum
    if "source" in payload:
        if payload["source"] not in [s.value for s in MemorySource]:
            errors.append(f"Invalid source: {payload['source']}. Must be one of {[s.value for s in MemorySource]}")
    
    # Validate scope is dict
    if "scope" in payload and not isinstance(payload["scope"], dict):
        errors.append("Field 'scope' must be a dict")
    
    # Validate dates are ISO format
    for date_field in ["created_at", "last_verified_at"]:
        if date_field in payload:
            try:
                datetime.fromisoformat(payload[date_field].replace('Z', '+00:00'))
            except Exception:
                warnings.append(f"Field '{date_field}' may not be valid ISO format: {payload[date_field]}")
    
    # Validate supersedes is string or null
    if "supersedes" in payload and payload["supersedes"] is not None:
        if not isinstance(payload["supersedes"], str):
            errors.append("Field 'supersedes' must be string or null")
    
    # Warn if problem/solution are very short
    if "problem" in payload and len(payload["problem"]) < 10:
        warnings.append("Problem text is very short (<10 chars)")
    if "solution" in payload and len(payload["solution"]) < 10:
        warnings.append("Solution text is very short (<10 chars)")
    
    # Warn if evidence is empty
    if "evidence" in payload and not payload["evidence"]:
        warnings.append("Evidence is empty")
    
    return ValidationResult(
        valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
    )


def build_payload(
    problem: str,
    solution: str,
    status: MemoryStatus,
    evidence: str,
    scope: Dict[str, Any],
    created_at: str,
    last_verified_at: str,
    source: MemorySource,
    supersedes: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a valid payload dict"""
    return {
        "problem": problem,
        "solution": solution,
        "status": status.value,
        "evidence": evidence,
        "scope": scope,
        "created_at": created_at,
        "last_verified_at": last_verified_at,
        "source": source.value,
        "supersedes": supersedes,
    }


# Example valid payloads for reference
EXAMPLE_CONFIRMED = build_payload(
    problem="Qdrant connection timeout on Windows",
    solution="Set QDRANT_URL=http://127.0.0.1:6333 and ensure docker container 'qdrant' is running with restart=unless-stopped",
    status=MemoryStatus.CONFIRMED,
    evidence="Tested: docker start qdrant; curl http://127.0.0.1:6333/healthz returns ok",
    scope={"tool_version": {"docker": "24.0.0", "qdrant": "1.19.0"}, "os": "Windows 11", "notes": "Local dev environment"},
    created_at="2026-08-20T10:00:00",
    last_verified_at="2026-08-24T10:00:00",
    source=MemorySource.HUMAN_CONFIRMED,
)

EXAMPLE_HYPOTHESIS = build_payload(
    problem="OmniRoute model routing fails for coding tasks",
    solution="Set provider=omniroute with model=auto/coding:free in Hermes config",
    status=MemoryStatus.HYPOTHESIS,
    evidence="Documentation suggests this config; not yet tested",
    scope={"tool_version": {"hermes": "latest"}, "notes": "From config docs"},
    created_at="2026-08-24T10:00:00",
    last_verified_at="2026-08-24T10:00:00",
    source=MemorySource.AGENT_SUGGESTED,
)

EXAMPLE_GOAP_RESEARCH = build_payload(
    problem="Claude Code authentication fails in tmux session",
    solution="Use 'claude auth login --console' for API key auth, then run in print mode (-p) to avoid tmux dialog issues",
    status=MemoryStatus.HYPOTHESIS,
    evidence="GOAP research: found in Claude Code docs and tested print mode works without tmux",
    scope={"tool_version": {"claude-code": "2.1.239"}, "os": "Windows 11", "verification": "documentation_only"},
    created_at="2026-08-24T15:00:00",
    last_verified_at="2026-08-24T15:00:00",
    source=MemorySource.GOAP_RESEARCH,
)


if __name__ == "__main__":
    # Test validation
    for name, payload in [("confirmed", EXAMPLE_CONFIRMED), ("hypothesis", EXAMPLE_HYPOTHESIS), ("goap", EXAMPLE_GOAP_RESEARCH)]:
        result = validate_payload(payload)
        print(f"\n{name}: valid={result.valid}")
        for e in result.errors:
            print(f"  ERROR: {e}")
        for w in result.warnings:
            print(f"  WARN:  {w}")
    
    # Test invalid
    bad = {"problem": "x", "solution": "y", "status": "invalid", "source": "self-diagnosed"}
    result = validate_payload(bad)
    print(f"\nbad: valid={result.valid}")
    for e in result.errors:
        print(f"  ERROR: {e}")