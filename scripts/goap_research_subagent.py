#!/usr/bin/env python3
"""
GOAP Research Subagent

Runs in parallel with Hermes main loop to investigate gaps:
- Problems with no confident memory match
- Scheduled sweeps to refresh aging "confirmed" memories

Produces candidate memories with status=hypothesis, source=goap-research.
NEVER writes directly to confirmed memory — results go to staging queue.
"""

import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any

import requests
from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct, VectorParams, Distance
import ollama

# Import from hermes_loop
from hermes_loop import (
    MemoryRecord, MemoryStatus, MemorySource, EnvFacts,
    embed, QDRANT_URL, COLLECTION, VECTOR_SIZE, EMBED_MODEL
)


class ResearchScope(Enum):
    GAP_FILL = "gap_fill"           # No confident match for a problem
    SWEEP_REFRESH = "sweep_refresh" # Re-check aging confirmed memory


@dataclass
class ResearchTask:
    """Task dispatched to GOAP subagent"""
    task_id: str
    scope: ResearchScope
    problem: str                    # Problem statement or memory_id for sweep
    env_facts: EnvFacts
    constraints: dict[str, Any] = field(default_factory=dict)  # e.g., max_sources, timeout
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class CandidateMemory:
    """Candidate produced by GOAP research (staged, not yet promoted)"""
    task_id: str
    problem: str
    solution: str
    evidence: str
    sources: list[dict[str, str]]  # [{"url": "...", "title": "...", "excerpt": "..."}]
    tested: bool = False
    test_result: str | None = None
    scope: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.0
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class GOAPResearchSubagent:
    """GOAP Research Subagent - finds and pressure-tests candidate knowledge"""
    
    def __init__(self, hermes_loop, staging_queue_path: str = "goap_staging.json"):
        self.hermes = hermes_loop
        self.staging_queue_path = staging_queue_path
        self.qdrant = QdrantClient(url=QDRANT_URL)
        self._load_staging_queue()
    
    def _load_staging_queue(self):
        """Load staging queue from disk"""
        try:
            with open(self.staging_queue_path, 'r') as f:
                self.staging_queue: list[CandidateMemory] = [
                    CandidateMemory(**item) for item in json.load(f)
                ]
        except FileNotFoundError:
            self.staging_queue = []
    
    def _save_staging_queue(self):
        """Save staging queue to disk"""
        with open(self.staging_queue_path, 'w') as f:
            json.dump([
                {
                    "task_id": c.task_id,
                    "problem": c.problem,
                    "solution": c.solution,
                    "evidence": c.evidence,
                    "sources": c.sources,
                    "tested": c.tested,
                    "test_result": c.test_result,
                    "scope": c.scope,
                    "confidence": c.confidence,
                    "created_at": c.created_at,
                }
                for c in self.staging_queue
            ], f, indent=2)
    
    def dispatch(self, task: ResearchTask) -> CandidateMemory:
        """
        Main entry: dispatch a research task.
        Runs the research loop and returns a candidate memory (staged).
        """
        print(f"[GOAP] Dispatching task {task.task_id}: {task.scope.value} - {task.problem[:80]}")
        
        # Step 1: Research the problem
        sources = self._research_problem(task.problem, task.constraints)
        
        # Step 2: Synthesize solution from sources
        solution, evidence = self._synthesize_solution(task.problem, sources)
        
        # Step 3: If possible, test in isolated context
        tested, test_result = self._test_solution(task.problem, solution, task.env_facts)
        
        # Step 4: Build candidate memory
        candidate = CandidateMemory(
            task_id=task.task_id,
            problem=task.problem,
            solution=solution,
            evidence=evidence,
            sources=sources,
            tested=tested,
            test_result=test_result,
            scope=self._build_scope(task.env_facts, tested),
            confidence=self._compute_confidence(sources, tested, test_result),
        )
        
        # Stage it (never write to main collection directly)
        self.staging_queue.append(candidate)
        self._save_staging_queue()
        
        print(f"[GOAP] Staged candidate for task {task.task_id} (confidence={candidate.confidence:.2f})")
        return candidate
    
    def _research_problem(self, problem: str, constraints: dict) -> list[dict[str, str]]:
        """
        Research the problem using available tools.
        Returns list of sources with provenance.
        """
        sources = []
        max_sources = constraints.get("max_sources", 5)
        
        # 1. Search existing memory (brain-memory MCP)
        try:
            hits = self.qdrant.query_points(
                COLLECTION, query=embed(problem), limit=5
            ).points
            for hit in hits:
                payload = hit.payload
                sources.append({
                    "type": "memory",
                    "title": payload.get("problem", "")[:80],
                    "url": f"qdrant://{COLLECTION}/{hit.id}",
                    "excerpt": payload.get("solution", "")[:200],
                    "score": float(hit.score),
                })
        except (ConnectionError, TimeoutError, ValueError) as e:
            print(f"[GOAP] Memory search error: {e}")
        
        # 2. Web search (if available)
        # Note: In real implementation, would use web_search tool
        # For now, simulate with placeholder
        # sources.extend(self._web_search(problem, max_sources - len(sources)))
        
        # 3. Documentation lookup (could be extended)
        # sources.extend(self._check_docs(problem))
        
        return sources[:max_sources]
    
    def _synthesize_solution(self, problem: str, sources: list[dict]) -> tuple[str, str]:
        """
        Synthesize a solution from gathered sources.
        Returns (solution_text, evidence_text).
        """
        if not sources:
            return (
                "No solution found in available sources.",
                "Research returned zero sources."
            )
        
        # Build evidence from sources
        evidence_parts = ["Sources consulted:"]
        for i, src in enumerate(sources):
            evidence_parts.append(f"  [{i+1}] {src['title']} ({src['type']}) - {src.get('excerpt', '')[:150]}")
        
        evidence = "\n".join(evidence_parts)
        
        # Synthesize solution (in real impl, would use LLM)
        solution = f"Based on {len(sources)} sources: " + " | ".join([
            src.get("excerpt", "")[:100] for src in sources[:3]
        ])
        
        return solution, evidence
    
    def _test_solution(self, problem: str, solution: str, env: EnvFacts) -> tuple[bool, str | None]:
        """
        Test the proposed fix in isolated/sandboxed context.
        Returns (tested: bool, test_result: str or None).
        
        This is where actual verification would happen:
        - Spin up test container
        - Apply fix
        - Run verification
        - Return result
        
        For now, returns (False, None) - no automated testing.
        """
        # Placeholder: real implementation would:
        # 1. Parse solution for actionable steps
        # 2. Run in isolated environment (Docker, VM, temp dir)
        # 3. Capture output
        # 4. Return success/failure
        
        return False, None
    
    def _build_scope(self, env: EnvFacts, tested: bool) -> dict[str, Any]:
        """Build scope dict for the candidate"""
        scope = {
            "tool_version": env.tool_versions,
            "configs": env.configs,
            "os": env.os,
            "notes": f"Researched under: {env.notes}",
            "tested": tested,
        }
        if tested:
            scope["verification"] = "automated_test_passed"
        else:
            scope["verification"] = "documentation_only"
        return scope
    
    def _compute_confidence(self, sources: list[dict], tested: bool, test_result: str | None) -> float:
        """Compute confidence score for candidate"""
        base = min(len(sources) * 0.15, 0.6)  # Up to 0.6 from sources
        if tested:
            base += 0.3  # Boost for actual testing
            if test_result and "error" not in test_result.lower():
                base += 0.1
        return min(base, 0.95)  # Cap at 0.95 (never "confirmed" without human/Hermes gate)
    
    def get_staged_candidates(self) -> list[CandidateMemory]:
        """Get all staged candidates awaiting gate"""
        return self.staging_queue
    
    def pop_staged_candidate(self, task_id: str) -> CandidateMemory | None:
        """Remove and return a staged candidate by task_id"""
        for i, c in enumerate(self.staging_queue):
            if c.task_id == task_id:
                return self.staging_queue.pop(i)
        return None
    
    def sweep_aging_confirmed(self, max_age_days: int = 30, limit: int = 10) -> list[ResearchTask]:
        """
        Find aging confirmed memories and create sweep tasks.
        Called periodically (e.g., weekly cron).
        """
        cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
        cutoff_str = cutoff.isoformat()
        
        # Query for confirmed memories older than cutoff
        # Note: Qdrant doesn't support date filtering directly on payload,
        # so we fetch and filter (or use a scroll with filter)
        points = self.qdrant.scroll(
            COLLECTION,
            limit=limit * 3,  # Fetch extra to filter
            with_payload=True,
            with_vectors=False,
        )[0]
        
        tasks = []
        for point in points:
            payload = point.payload
            if payload.get("status") != MemoryStatus.CONFIRMED.value:
                continue
            
            last_verified = payload.get("last_verified_at", "")
            if last_verified and last_verified < cutoff_str:
                task = ResearchTask(
                    task_id=str(uuid.uuid4())[:8],
                    scope=ResearchScope.SWEEP_REFRESH,
                    problem=str(point.id),  # Memory ID to refresh
                    env_facts=EnvFacts(),   # Will be filled by caller
                )
                tasks.append(task)
        
        return tasks[:limit]


def create_gap_fill_task(problem: str, env_facts: EnvFacts, task_id: str | None = None) -> ResearchTask:
    """Helper to create a gap-fill research task"""
    return ResearchTask(
        task_id=task_id or str(uuid.uuid4())[:8],
        scope=ResearchScope.GAP_FILL,
        problem=problem,
        env_facts=env_facts,
    )


if __name__ == "__main__":
    # Quick test
    from scripts.hermes_loop import HermesMemoryLoop, EnvFacts
    
    loop = HermesMemoryLoop()
    goap = GOAPResearchSubagent(loop)
    
    env = EnvFacts(
        tool_versions={"python": "3.11.15"},
        os="Windows 11",
    )
    
    task = create_gap_fill_task("qdrant connection timeout on Windows", env)
    candidate = goap.dispatch(task)
    
    print(f"\nStaged candidate:")
    print(f"  Problem: {candidate.problem}")
    print(f"  Solution: {candidate.solution[:100]}...")
    print(f"  Confidence: {candidate.confidence:.2f}")
    print(f"  Tested: {candidate.tested}")
    print(f"  Sources: {len(candidate.sources)}")
