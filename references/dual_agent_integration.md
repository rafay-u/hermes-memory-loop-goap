# Integration with Dual-Agent Workspace

This document shows how to integrate the Hermes Memory Loop + GOAP system with the existing dual-agent workspace at `/c/Users/notta/dual-agent-workspace/`.

## Architecture Overview

```
dual-agent-workspace/
├── orchestrator.py          # Task division between Hermes + Claude Code
├── task_queue/
│   ├── pending/             # Tasks waiting for assignment
│   ├── hermes/              # Tasks assigned to Hermes subagents
│   ├── claude-code/         # Tasks assigned to Claude Code CLI
│   └── completed/           # Finished tasks
├── shared/
│   ├── context/             # Shared context files
│   ├── artifacts/           # Code, docs, outputs
│   └── state/               # Progress tracking
├── qdrant_task_manager.py   # Stores tasks in Qdrant via brain-memory MCP
└── memory_loop_integration/ # NEW: This skill's integration
    ├── hermes_loop.py       # Core Hermes memory loop
    ├── goap_research.py     # GOAP research subagent
    ├── orchestration.py     # Gate + SOT enforcement
    └── qdrant_schema.py     # Schema validation
```

## How It Works Together

### 1. Task Creation Flow

```python
# Hermes creates a main task, divides it
from qdrant_task_manager import QdrantTaskManager, AgentType

manager = QdrantTaskManager()
main_task = "Fix Qdrant connection issues on Windows"

sub_tasks = [
    {"title": "Diagnose root cause", "agent": "hermes", "description": "Research Qdrant Windows connection issues", "depends_on": []},
    {"title": "Implement fix", "agent": "claude-code", "description": "Apply docker restart policy, verify health checks", "depends_on": [0]},
    {"title": "Test and verify", "agent": "hermes", "description": "Run memory loop verification, update Qdrant records", "depends_on": [1]},
]

tasks = manager.divide_main_task(main_task, sub_tasks)
# Each task stored in Qdrant with metadata: agent_type, status, task_id
```

### 2. Hermes Subagent Uses Memory Loop

```python
# When Hermes picks up a task, it runs the memory loop
from hermes_memory_loop_goap.scripts.hermes_loop import HermesMemoryLoop, EnvFacts
from hermes_memory_loop_goap.scripts.goap_research_subagent import GOAPResearchSubagent, create_gap_fill_task
from hermes_memory_loop_goap.scripts.orchestration import OrchestrationGate

loop = HermesMemoryLoop()
goap = GOAPResearchSubagent(loop)
gate = OrchestrationGate(loop, goap)

# On task "Diagnose root cause"
env = EnvFacts(tool_versions={"docker": "24.0.0"}, os="Windows 11")
problem = "Qdrant connection refused after Windows reboot"

candidates = loop.retrieve_and_rank(problem, env)
if candidates and candidates[0].score > 0.65:
    # Apply known fix
    loop.apply_and_verify(candidates[0], env, actual_result="...", worked=True)
else:
    # Dispatch GOAP research in parallel
    task = create_gap_fill_task(problem, env)
    candidate = goap.dispatch(task)
    # Continue handling user request while GOAP runs
    
    # Later: gate the result
    decision = gate.verify(candidate, problem)
    if decision == GateDecision.PROMOTE:
        gate.promote(candidate, decision, "human_verified")
```

### 3. Claude Code Subagent Implements Fix

```bash
# Claude Code picks up task from Qdrant
# Uses brain-memory MCP to find its assigned tasks:
# search_conversations(query="claude-code task pending")

# Implements the fix (e.g., updates docker-compose.yml)
# Stores result back to Qdrant:
# store_memory(text="Task completed: Added restart=unless-stopped to qdrant container", 
#              metadata={"agent_type": "claude-code", "status": "completed", "task_id": "..."})
```

### 4. Verification Loop

```python
# Hermes verifies the fix using memory loop
result = loop.apply_and_verify(
    candidate, env,
    actual_result="docker start qdrant; curl http://127.0.0.1:6333/healthz -> ok",
    worked=True,
    changes_made=False
)
# Updates memory: status=confirmed, last_verified_at=now
```

### 5. Scheduled Sweeps

```python
# Weekly cron job runs sweep
gate.run_sweep(env, max_age_days=30, limit=10)
# Finds aging confirmed memories, dispatches GOAP to re-verify
# Results go through same gate before promotion
```

## Shared Context Files

The dual-agent workspace uses `shared/context/` for passing information:

- `shared/context/current_problem.md` - Problem statement
- `shared/context/env_facts.json` - Current environment
- `shared/context/memory_candidates.json` - Retrieved memories
- `shared/context/goap_results.json` - GOAP research output
- `shared/context/gate_decisions.json` - Gate outcomes

## Qdrant Collections Used

| Collection | Purpose |
|------------|---------|
| `hermes_memory` | Main memory store (SOT) - confirmed, observed, hypothesis |
| `hermes_conversations` | Problem→solution pairs from sessions |
| `goap_staging` | Staging queue (file-based, not Qdrant) |

## Quick Start

```bash
# 1. Start infrastructure
docker start qdrant
ollama serve &

# 2. Verify health
curl -sf http://127.0.0.1:6333/healthz
ollama list | grep nomic-embed-text

# 3. Run demo
cd /c/Users/notta/AppData/Local/hermes/profiles/rafay/skills/autonomous-ai-agents/hermes-memory-loop-goap/scripts
/c/Users/notta/AppData/Local/hermes/hermes-agent/venv/Scripts/python.exe demo.py

# 4. Use in dual-agent workspace
cd /c/Users/notta/dual-agent-workspace
# Create tasks with qdrant_task_manager.py
# Hermes and Claude Code pick up and execute
```