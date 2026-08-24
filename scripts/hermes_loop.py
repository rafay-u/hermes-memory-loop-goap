#!/usr/bin/env python3
"""
Core Hermes Memory Loop Implementation (Steps 1-8)

Implements the retrieve→validate→apply→write-back loop with:
- Semantic retrieval from Qdrant via brain-memory MCP
- Scope checking against current environment
- Confidence scoring with status_weight * freshness_decay
- Mandatory write-back with status transitions
- Contradiction detection and reopening
"""

import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct, VectorParams, Distance
import ollama


class MemoryStatus(Enum):
    HYPOTHESIS = "hypothesis"
    OBSERVED = "observed"
    CONFIRMED = "confirmed"
    SUPERSEDED = "superseded"
    FAILED = "failed"


class MemorySource(Enum):
    SELF_DIAGNOSED = "self-diagnosed"
    AGENT_SUGGESTED = "agent-suggested"
    HUMAN_CONFIRMED = "human-confirmed"
    GOAP_RESEARCH = "goap-research"
    MANUAL = "manual"


# Qdrant config
QDRANT_URL = "http://127.0.0.1:6333"
EMBED_MODEL = "nomic-embed-text"
COLLECTION = "hermes_memory"
CONVERSATION_COLLECTION = "hermes_conversations"
VECTOR_SIZE = 768

# Status weights for ranking
STATUS_WEIGHT = {
    MemoryStatus.CONFIRMED: 1.0,
    MemoryStatus.OBSERVED: 0.7,
    MemoryStatus.HYPOTHESIS: 0.4,
    MemoryStatus.SUPERSEDED: 0.0,
    MemoryStatus.FAILED: 0.0,
}

# Confidence threshold to apply a candidate
MIN_CONFIDENCE_THRESHOLD = 0.65

# Freshness decay: half-life in days
FRESHNESS_HALF_LIFE_DAYS = 30


@dataclass
class MemoryRecord:
    """Represents a memory entry in Qdrant"""
    id: str
    problem: str
    solution: str
    status: MemoryStatus
    evidence: str
    scope: dict[str, Any]
    created_at: str
    last_verified_at: str
    source: MemorySource
    supersedes: str | None = None
    score: float = 0.0  # Computed at retrieval time


@dataclass
class EnvFacts:
    """Current environment facts for scope checking"""
    tool_versions: dict[str, str] = field(default_factory=dict)
    os: str = ""
    configs: dict[str, str] = field(default_factory=dict)
    notes: str = ""


def embed(text: str) -> list[float]:
    """Generate embedding via Ollama"""
    return ollama.embeddings(model=EMBED_MODEL, prompt=text)["embedding"]


def freshness_decay(last_verified_at: str) -> float:
    """Compute freshness decay factor (0-1) based on age"""
    try:
        verified = datetime.fromisoformat(last_verified_at.replace('Z', '+00:00'))
        age_days = (datetime.now(timezone.utc) - verified.replace(tzinfo=timezone.utc)).days
        # Exponential decay with half-life
        return 0.5 ** (age_days / FRESHNESS_HALF_LIFE_DAYS)
    except ValueError:
        return 0.5  # Default moderate decay if parsing fails


def scope_match(candidate_scope: dict[str, Any], env: EnvFacts) -> tuple[bool, list[str]]:
    """
    Check if candidate's scope matches current environment.
    Returns (matches, list_of_mismatches)
    """
    mismatches = []
    
    # Check tool versions
    for tool, version in candidate_scope.get("tool_version", {}).items():
        if tool in env.tool_versions:
            if env.tool_versions[tool] != version:
                mismatches.append(f"tool_version.{tool}: candidate={version}, env={env.tool_versions[tool]}")
    
    # Check configs
    for key, value in candidate_scope.get("configs", {}).items():
        if key in env.configs:
            if env.configs[key] != value:
                mismatches.append(f"config.{key}: candidate={value}, env={env.configs[key]}")
    
    # Check OS
    if candidate_scope.get("os") and candidate_scope["os"] != env.os:
        mismatches.append(f"os: candidate={candidate_scope['os']}, env={env.os}")
    
    return len(mismatches) == 0, mismatches


class HermesMemoryLoop:
    """Core Hermes memory loop implementation"""
    
    def __init__(self, qdrant_url: str = QDRANT_URL):
        self.qdrant = QdrantClient(url=qdrant_url)
        self._ensure_collections()
    
    def _ensure_collections(self):
        """Ensure collections exist with correct config"""
        for col in (COLLECTION, CONVERSATION_COLLECTION):
            if not self.qdrant.collection_exists(col):
                self.qdrant.create_collection(
                    collection_name=col,
                    vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
                )
    
    def retrieve_and_rank(self, problem: str, env: EnvFacts, top_k: int = 10) -> list[MemoryRecord]:
        """Step 2-3: Retrieve and rank candidates by score"""
        vec = embed(problem)
        hits = self.qdrant.query_points(COLLECTION, query=vec, limit=top_k).points
        
        candidates = []
        for hit in hits:
            payload = hit.payload
            try:
                status = MemoryStatus(payload.get("status", "hypothesis"))
                source = MemorySource(payload.get("source", "self-diagnosed"))
                
                # Skip failed/superseded
                if status in (MemoryStatus.FAILED, MemoryStatus.SUPERSEDED):
                    continue
                
                record = MemoryRecord(
                    id=str(hit.id),
                    problem=payload.get("problem", ""),
                    solution=payload.get("solution", ""),
                    status=status,
                    evidence=payload.get("evidence", ""),
                    scope=payload.get("scope", {}),
                    created_at=payload.get("created_at", ""),
                    last_verified_at=payload.get("last_verified_at", ""),
                    source=source,
                    supersedes=payload.get("supersedes"),
                )
                
                # Step 3: Rank
                similarity = float(hit.score)
                status_w = STATUS_WEIGHT.get(status, 0.4)
                freshness = freshness_decay(record.last_verified_at)
                record.score = similarity * status_w * freshness
                
                candidates.append(record)
            except (ValueError, KeyError) as e:
                print(f"Error parsing memory {hit.id}: {e}")
                continue
        
        # Sort by score descending
        candidates.sort(key=lambda r: r.score, reverse=True)
        return candidates
    
    def scope_check(self, candidate: MemoryRecord, env: EnvFacts) -> tuple[bool, list[str]]:
        """Step 4: Scope check against current environment"""
        return scope_match(candidate.scope, env)
    
    def state_candidate(self, candidate: MemoryRecord, env: EnvFacts, mismatches: list[str]) -> str:
        """Step 5: State the candidate out loud"""
        scope_str = json.dumps(candidate.scope, indent=2) if candidate.scope else "{}"
        msg = (
            f"Retrieved memory [{candidate.id[:8]}]: "
            f"status={candidate.status.value}, "
            f"verified_at={candidate.last_verified_at}, "
            f"scope={scope_str}. "
        )
        if mismatches:
            msg += f"SCOPE MISMATCHES: {mismatches}. "
        msg += "Applying as a candidate — will verify against current environment before treating as final."
        return msg
    
    def apply_and_verify(self, candidate: MemoryRecord, env: EnvFacts, 
                         actual_result: str, worked: bool, 
                         changes_made: bool = False) -> MemoryRecord:
        """
        Step 6-7: Apply candidate and write back result.
        Returns the updated/new memory record.
        """
        now = datetime.now(timezone.utc).isoformat()
        
        if worked:
            if changes_made:
                # Fix worked with changes → observed, update scope
                new_status = MemoryStatus.OBSERVED
                new_scope = candidate.scope.copy()
                new_scope.update({
                    "tool_version": env.tool_versions,
                    "configs": env.configs,
                    "os": env.os,
                    "notes": f"Verified under: {env.notes}"
                })
                new_record = MemoryRecord(
                    id=str(uuid.uuid4()),
                    problem=candidate.problem,
                    solution=candidate.solution,
                    status=new_status,
                    evidence=f"Verified: {actual_result}",
                    scope=new_scope,
                    created_at=candidate.created_at,
                    last_verified_at=now,
                    source=MemorySource.SELF_DIAGNOSED,
                    supersedes=candidate.id,
                )
            else:
                # Fix worked as-is → confirmed, bump verified_at
                new_status = MemoryStatus.CONFIRMED
                new_record = MemoryRecord(
                    id=candidate.id,  # Same ID, update in place
                    problem=candidate.problem,
                    solution=candidate.solution,
                    status=new_status,
                    evidence=f"Verified: {actual_result}",
                    scope=candidate.scope,
                    created_at=candidate.created_at,
                    last_verified_at=now,
                    source=candidate.source,
                    supersedes=candidate.supersedes,
                )
        else:
            # Fix failed → failed, write new hypothesis if different fix found
            new_record = MemoryRecord(
                id=str(uuid.uuid4()),
                problem=candidate.problem,
                solution=candidate.solution,
                status=MemoryStatus.FAILED,
                evidence=f"Failed: {actual_result}",
                scope=candidate.scope,
                created_at=candidate.created_at,
                last_verified_at=now,
                source=MemorySource.SELF_DIAGNOSED,
                supersedes=None,
            )
        
        self._upsert_memory(new_record)
        return new_record
    
    def write_hypothesis(self, problem: str, solution: str, evidence: str, 
                         scope: dict[str, Any], source: MemorySource = MemorySource.SELF_DIAGNOSED,
                         supersedes: str | None = None) -> MemoryRecord:
        """Write a new hypothesis memory (Step 7 for failed fix with new hypothesis)"""
        now = datetime.now(timezone.utc).isoformat()
        record = MemoryRecord(
            id=str(uuid.uuid4()),
            problem=problem,
            solution=solution,
            status=MemoryStatus.HYPOTHESIS,
            evidence=evidence,
            scope=scope,
            created_at=now,
            last_verified_at=now,
            source=source,
            supersedes=supersedes,
        )
        self._upsert_memory(record)
        return record
    
    def reopen_on_contradiction(self, memory_id: str, reason: str) -> MemoryRecord | None:
        """Step 8: Downgrade confirmed memory to hypothesis on contradiction"""
        # Fetch existing
        points = self.qdrant.retrieve(COLLECTION, ids=[memory_id])
        if not points:
            return None
        
        payload = points[0].payload
        if payload.get("status") != MemoryStatus.CONFIRMED.value:
            return None  # Only reopen confirmed memories
        
        # Create new hypothesis record superseding the old
        now = datetime.now(timezone.utc).isoformat()
        new_record = MemoryRecord(
            id=str(uuid.uuid4()),
            problem=payload.get("problem", ""),
            solution=payload.get("solution", ""),
            status=MemoryStatus.HYPOTHESIS,
            evidence=f"Reopened due to contradiction: {reason}. Previous evidence: {payload.get('evidence', '')}",
            scope=payload.get("scope", {}),
            created_at=payload.get("created_at", now),
            last_verified_at=now,
            source=MemorySource.SELF_DIAGNOSED,
            supersedes=memory_id,
        )
        
        # Update old record to superseded
        self.qdrant.set_payload(
            COLLECTION,
            payload={"status": MemoryStatus.SUPERSEDED.value, "supersedes": new_record.id},
            points=[memory_id],
        )
        
        self._upsert_memory(new_record)
        return new_record
    
    def _upsert_memory(self, record: MemoryRecord):
        """Upsert a memory record to Qdrant"""
        vec = embed(f"{record.problem}\n{record.solution}")
        payload = {
            "problem": record.problem,
            "solution": record.solution,
            "status": record.status.value,
            "evidence": record.evidence,
            "scope": record.scope,
            "created_at": record.created_at,
            "last_verified_at": record.last_verified_at,
            "source": record.source.value,
            "supersedes": record.supersedes,
        }
        self.qdrant.upsert(
            COLLECTION,
            points=[PointStruct(id=record.id, vector=vec, payload=payload)],
        )


if __name__ == "__main__":
    # Quick test
    loop = HermesMemoryLoop()
    env = EnvFacts(
        tool_versions={"python": "3.11.15", "claude-code": "2.1.239"},
        os="Windows 11",
        configs={"qdrant_url": "http://127.0.0.1:6333"},
        notes="Test environment"
    )
    
    # Search for something
    results = loop.retrieve_and_rank("qdrant connection failed", env, top_k=5)
    for r in results:
        print(f"  [{r.id[:8]}] score={r.score:.3f} status={r.status.value} problem={r.problem[:60]}")
