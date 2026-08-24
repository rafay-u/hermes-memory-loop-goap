#!/usr/bin/env python3
"""
Demo: Full Hermes Memory Loop + GOAP Research Subagent + Orchestration Gate

This demonstrates the complete system working together.
Run this to see the end-to-end flow.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hermes_loop import HermesMemoryLoop, EnvFacts, MemoryStatus, MemorySource
from goap_research_subagent import GOAPResearchSubagent, create_gap_fill_task, ResearchScope
from orchestration import OrchestrationGate, GateDecision
from qdrant_schema import validate_payload, build_payload, MemoryStatus as SchemaStatus, MemorySource as SchemaSource


def main():
    print("=" * 70)
    print("HERMES MEMORY LOOP + GOAP RESEARCH SUBAGENT + ORCHESTRATION GATE")
    print("=" * 70)
    
    # 1. Initialize components
    print("\n[1] Initializing components...")
    loop = HermesMemoryLoop()
    goap = GOAPResearchSubagent(loop)
    gate = OrchestrationGate(loop, goap)
    
    # 2. Set up environment facts
    print("\n[2] Setting up environment facts...")
    env = EnvFacts(
        tool_versions={
            "python": "3.11.15",
            "claude-code": "2.1.239",
            "docker": "24.0.0",
            "qdrant": "1.19.0",
        },
        os="Windows 11",
        configs={
            "qdrant_url": "http://127.0.0.1:6333",
            "ollama_url": "http://127.0.0.1:11434",
        },
        notes="Local dev environment with Qdrant + Ollama"
    )
    print(f"    Environment: {env.os}, Python {env.tool_versions['python']}")
    
    # 3. Simulate a problem - no confident memory exists
    problem = "Qdrant connection refused on Windows after reboot"
    print(f"\n[3] Problem: {problem}")
    
    # 4. Hermes retrieves and ranks
    print("\n[4] Hermes: Retrieve and rank candidates...")
    candidates = loop.retrieve_and_rank(problem, env, top_k=5)
    print(f"    Found {len(candidates)} candidates:")
    for c in candidates:
        print(f"      [{c.id[:8]}] score={c.score:.3f} status={c.status.value} - {c.problem[:60]}")
    
    # 5. Check if any candidate clears threshold
    threshold = 0.65
    top_candidate = candidates[0] if candidates else None
    
    if top_candidate and top_candidate.score >= threshold:
        print(f"\n[5] Top candidate clears threshold ({top_candidate.score:.2f} >= {threshold})")
        print(f"    {loop.state_candidate(top_candidate, env, [])}")
        
        # Simulate applying and verifying
        print("\n[6] Applying candidate...")
        result = loop.apply_and_verify(
            top_candidate, env, 
            actual_result="Connection successful after docker start qdrant",
            worked=True,
            changes_made=False
        )
        print(f"    Updated memory: status={result.status.value}, verified_at={result.last_verified_at}")
    else:
        print(f"\n[5] No candidate clears threshold ({top_candidate.score if top_candidate else 0:.2f} < {threshold})")
        print("    Dispatching GOAP research subagent in parallel...")
        
        # 6. Dispatch GOAP subagent
        task = create_gap_fill_task(problem, env)
        candidate = goap.dispatch(task)
        
        print(f"\n[6] GOAP Research Subagent completed task {task.task_id}")
        print(f"    Problem: {candidate.problem}")
        print(f"    Solution: {candidate.solution[:100]}...")
        print(f"    Evidence: {candidate.evidence[:150]}...")
        print(f"    Sources: {len(candidate.sources)}")
        print(f"    Tested: {candidate.tested}")
        print(f"    Confidence: {candidate.confidence:.2f}")
        
        # 7. Process through orchestration gate
        print("\n[7] Orchestration Gate: Verifying candidate...")
        decision = gate.verify(candidate, problem)
        print(f"    Gate decision: {decision.value}")
        
        if decision == GateDecision.PROMOTE:
            record = gate.promote(candidate, decision, "Hermes verified fix works in current environment")
            print(f"    Promoted to main collection: {record.id[:8]} (status={record.status.value})")
        elif decision == GateDecision.HOLD:
            print(f"    Held for human review (confidence={candidate.confidence:.2f})")
        else:
            print(f"    Rejected (confidence={candidate.confidence:.2f})")
    
    # 8. Demonstrate scheduled sweep
    print("\n[8] Scheduled Sweep: Checking aging confirmed memories...")
    sweep_tasks = gate.run_sweep(env, max_age_days=30, limit=5)
    print(f"    Created {len(sweep_tasks)} sweep tasks for GOAP")
    
    # 9. Show gate summary
    print("\n[9] Gate Summary:")
    summary = gate.get_gate_summary()
    for decision, count in summary.items():
        print(f"    {decision}: {count}")
    
    print("\n" + "=" * 70)
    print("DEMO COMPLETE")
    print("=" * 70)


if __name__ == "__main__":
    main()