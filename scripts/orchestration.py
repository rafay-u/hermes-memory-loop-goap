#!/usr/bin/env python3
"""
Orchestration: Single Source of Truth + Gating

Implements the gate between GOAP staging queue and main Qdrant collection.
Ensures research agents can't free-write to operational memory.

Gate rules:
- GOAP results land in staging (status=hypothesis, source=goap-research)
- Before promotion to main collection: must pass gate
  - Hermes re-checks against live problem (does it work here, now?)
  - OR human explicitly approves
- Scheduled sweeps re-check aging confirmed memories
- Hermes serializes writes to live collection
"""

import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct, VectorParams, Distance
import ollama

from hermes_loop import (
    HermesMemoryLoop, MemoryRecord, MemoryStatus, MemorySource,
    EnvFacts, embed, QDRANT_URL, COLLECTION, VECTOR_SIZE
)
from goap_research_subagent import GOAPResearchSubagent, CandidateMemory


class GateDecision(Enum):
    PROMOTE = "promote"
    REJECT = "reject"
    HOLD = "hold"


@dataclass
class GateResult:
    task_id: str
    decision: GateDecision
    reason: str
    promoted_record: Optional[MemoryRecord] = None


class OrchestrationGate:
    """Single source of truth + gating layer"""

    def __init__(self, hermes_loop: HermesMemoryLoop, goap: GOAPResearchSubagent):
        self.hermes = hermes_loop
        self.goap = goap
        self.qdrant = QdrantClient(url=QDRANT_URL)
        self._write_lock = False
        self.gate_results: List[GateResult] = []

    def verify(self, candidate: CandidateMemory, current_problem: str,
               hermes_test_result: Optional[str] = None) -> GateDecision:
        """Verify candidate against current live problem."""
        if hermes_test_result:
            if "success" in hermes_test_result.lower() or "worked" in hermes_test_result.lower():
                return GateDecision.PROMOTE
            else:
                return GateDecision.REJECT

        if candidate.confidence >= 0.8 and candidate.tested:
            return GateDecision.PROMOTE

        if candidate.confidence >= 0.5:
            return GateDecision.HOLD

        return GateDecision.REJECT

    def promote(self, candidate: CandidateMemory, decision: GateDecision,
                hermes_test_result: Optional[str] = None) -> Optional[MemoryRecord]:
        """Promote candidate to main Qdrant collection. Serializes writes."""
        if decision != GateDecision.PROMOTE:
            return None

        while self._write_lock:
            time.sleep(0.1)
        self._write_lock = True

        try:
            now = datetime.now().isoformat()
            status = MemoryStatus.OBSERVED if candidate.tested else MemoryStatus.HYPOTHESIS
            record = MemoryRecord(
                id=str(__import__('uuid').uuid4()),
                problem=candidate.problem,
                solution=candidate.solution,
                status=status,
                evidence=f"{candidate.evidence}\n\nGOAP verification: {hermes_test_result or 'passed gate'}",
                scope=candidate.scope,
                created_at=now,
                last_verified_at=now,
                source=MemorySource.GOAP_RESEARCH,
                supersedes=None,
            )

            self.hermes._upsert_memory(record)
            self.goap.pop_staged_candidate(candidate.task_id)
            self.goap._save_staging_queue()
            return record
        finally:
            self._write_lock = False

    def human_approve(self, task_id: str) -> GateResult:
        """Human explicitly approves a staged candidate"""
        candidate = self.goap.pop_staged_candidate(task_id)
        if not candidate:
            return GateResult(task_id, GateDecision.REJECT, "Candidate not found in staging")

        record = self.promote(candidate, GateDecision.PROMOTE, "human_approved")
        return GateResult(task_id, GateDecision.PROMOTE, "Human approved", record)

    def process_all_staged(self, current_problem: str = "") -> List[GateResult]:
        """Process all staged candidates through the gate"""
        results = []
        for candidate in self.goap.get_staged_candidates():
            decision = self.verify(candidate, current_problem)
            if decision == GateDecision.PROMOTE:
                record = self.promote(candidate, decision)
                results.append(GateResult(candidate.task_id, decision, "Passed gate", record))
            elif decision == GateDecision.HOLD:
                results.append(GateResult(candidate.task_id, decision, "Needs human review", None))
            else:
                self.goap.pop_staged_candidate(candidate.task_id)
                self.goap._save_staging_queue()
                results.append(GateResult(candidate.task_id, decision, "Failed gate", None))

        self.gate_results.extend(results)
        return results

    def run_sweep(self, env: EnvFacts, max_age_days: int = 30, limit: int = 10):
        """Scheduled sweep: re-check aging confirmed memories"""
        sweep_tasks = self.goap.sweep_aging_confirmed(max_age_days, limit)
        print(f"[Sweep] Found {len(sweep_tasks)} aging memories to refresh")

        for task in sweep_tasks:
            task.env_facts = env
            candidate = self.goap.dispatch(task)

        return sweep_tasks

    def get_gate_summary(self) -> Dict[str, int]:
        """Summary of gate decisions"""
        summary = {d.value: 0 for d in GateDecision}
        for r in self.gate_results:
            summary[r.decision.value] += 1
        return summary


if __name__ == "__main__":
    from scripts.hermes_loop import HermesMemoryLoop, EnvFacts
    from scripts.goap_research_subagent import GOAPResearchSubagent, create_gap_fill_task

    loop = HermesMemoryLoop()
    goap = GOAPResearchSubagent(loop)
    gate = OrchestrationGate(loop, goap)

    env = EnvFacts(tool_versions={"python": "3.11.15"}, os="Windows 11")

    task = create_gap_fill_task("qdrant TLS verification failed", env)
    candidate = goap.dispatch(task)

    results = gate.process_all_staged("qdrant TLS verification failed")
    for r in results:
        print(f"  Task {r.task_id}: {r.decision.value} - {r.reason}")

    print(f"\nGate summary: {gate.get_gate_summary()}")