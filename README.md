# Hermes Memory Loop + GOAP Research Subagent

A persistent memory system for AI agents with a strict **retrieve → validate → apply → write-back** loop, parallel **GOAP research subagent** for gap discovery, and an **orchestration gate** that prevents research agents from corrupting production knowledge.

## 🎯 What This Solves

| Problem | Solution |
|---------|----------|
| Agents forget everything between sessions | Persistent Qdrant memory with semantic retrieval |
| Retrieved fixes applied blindly | 8-step validation loop with scope checking |
| Research agents corrupt production memory | Staging queue + gate → only verified fixes promoted |
| Stale knowledge used indefinitely | Freshness decay (30-day half-life) + scheduled sweeps |
| No audit trail of what worked/failed | Mandatory write-back on every attempt |

## 🏗 Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         THREE-LAYER SYSTEM                                   │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  LAYER 1: CORE HERMES LOOP (scripts/hermes_loop.py)                         │
│  8 Steps: UNDERSTAND → RETRIEVE → RANK → SCOPE CHECK → STATE → APPLY →      │
│           WRITE BACK → REOPEN ON CONTRADICTION                              │
│                                                                              │
│  LAYER 2: GOAP RESEARCH SUBAGENT (scripts/goap_research_subagent.py)        │
│  Parallel research: RESEARCH → SYNTHESIZE → TEST → STAGE                    │
│  Output: hypothesis candidates → staging queue (NEVER confirmed)            │
│                                                                              │
│  LAYER 3: ORCHESTRATION GATE (scripts/orchestration.py)                     │
│  Single Source of Truth: GOAP → Staging → Gate (verify) → Promote           │
│  Only Hermes write-back or Human approval → status=confirmed                │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

## 🚀 Quick Start

### Prerequisites

```bash
# 1. Start Qdrant (vector database)
docker run -d --name qdrant -p 6333:6333 -v qdrant_storage:/qdrant/storage qdrant/qdrant:v1.19.0

# 2. Start Ollama (embeddings)
ollama pull nomic-embed-text
ollama serve &

# 3. Verify health
curl -sf http://127.0.0.1:6333/healthz && echo "Qdrant OK"
ollama list | grep nomic-embed-text && echo "Ollama OK"
```

### Install in Hermes Agent

**Option A: As a Hermes Skill (Recommended)**

```bash
# Copy skill to your Hermes profiles directory
cp -r hermes-memory-loop-goap ~/.hermes/profiles/<your-profile>/skills/autonomous-ai-agents/

# Or use hermes CLI (if skill hub is configured)
hermes skills install hermes-memory-loop-goap
```

**Option B: Direct Python Import**

```python
import sys
sys.path.append("/path/to/hermes-memory-loop-goap/scripts")

from hermes_loop import HermesMemoryLoop, EnvFacts, MemoryStatus, MemorySource
from goap_research_subagent import GOAPResearchSubagent, create_gap_fill_task
from orchestration import OrchestrationGate, GateDecision
```

### Run the Demo

```bash
cd scripts
python demo.py
```

Expected output:
```
======================================================================
HERMES MEMORY LOOP + GOAP RESEARCH SUBAGENT + ORCHESTRATION GATE
======================================================================

[1] Initializing components...
[2] Setting up environment facts...
[3] Problem: Qdrant connection refused on Windows after reboot
[4] Hermes: Retrieve and rank candidates...
    Found 5 candidates:
      [e4b69676] score=0.889 status=confirmed - Qdrant connection refused...
[5] Top candidate clears threshold (0.89 >= 0.65)
    Retrieved memory [e4b69676]: status=confirmed...
[6] Applying candidate...
    Updated memory: status=confirmed, verified_at=2026-08-24T18:54:22
...
```

## 📦 Project Structure

```
hermes-memory-loop-goap/
├── scripts/
│   ├── hermes_loop.py              # Core 8-step memory loop
│   ├── goap_research_subagent.py   # Parallel GOAP research agent
│   ├── orchestration.py            # Gate + Single Source of Truth
│   ├── qdrant_schema.py            # Payload validation
│   └── demo.py                     # End-to-end demonstration
├── templates/
│   ├── system_prompt.txt           # Hermes system prompt (Steps 1-8)
│   └── goap_subagent_prompt.txt    # GOAP subagent prompt
├── references/
│   └── dual_agent_integration.md   # Hermes + Claude Code workspace
├── requirements.txt                # Python dependencies
├── setup.py                        # Package installation
└── README.md                       # This file
```

## 🔧 Usage Examples

### Basic Memory Loop

```python
from hermes_loop import HermesMemoryLoop, EnvFacts, MemoryStatus, MemorySource

# Initialize
loop = HermesMemoryLoop(qdrant_url="http://127.0.0.1:6333")

# Define current environment
env = EnvFacts(
    tool_versions={"docker": "24.0.0", "qdrant": "1.19.0"},
    os="Windows 11",
    configs={"qdrant_url": "http://127.0.0.1:6333"}
)

# Problem to solve
problem = "Qdrant connection refused on Windows after reboot"

# Retrieve and rank candidates
candidates = loop.retrieve_and_rank(problem, env, top_k=5)

# Check if any candidate clears confidence threshold (0.65)
if candidates and candidates[0].score > 0.65:
    top = candidates[0]
    
    # Step 5: State candidate out loud (mandatory)
    print(loop.state_candidate(top, env, []))
    
    # Step 6-7: Apply and verify
    result = loop.apply_and_verify(
        candidate=top,
        env=env,
        actual_result="docker start qdrant && curl http://127.0.0.1:6333/healthz -> ok",
        worked=True,
        changes_made=False
    )
    print(f"Memory updated: {result.status.value}")
else:
    print("No confident match - dispatch GOAP research")
```

### GOAP Research Subagent

```python
from goap_research_subagent import GOAPResearchSubagent, create_gap_fill_task
from orchestration import OrchestrationGate, GateDecision

# Initialize with Hermes loop
goap = GOAPResearchSubagent(loop)
gate = OrchestrationGate(loop, goap)

# Dispatch research for a gap (no confident memory match)
task = create_gap_fill_task("OmniRoute model routing fails on Windows", env)
candidate = goap.dispatch(task)

print(f"GOAP found candidate: confidence={candidate.confidence:.2f}")

# Gate verification
decision = gate.verify(candidate, problem)
if decision == GateDecision.PROMOTE:
    gate.promote(candidate, decision, "Human verified fix works")
elif decision == GateDecision.HOLD:
    # Await human approval
    gate.human_approve(candidate.task_id)
```

### Write a New Memory (Manual)

```python
# Write a confirmed fix directly
record = loop.write_hypothesis(
    problem="Qdrant connection refused after reboot",
    solution="docker run -d --name qdrant --restart unless-stopped -p 6333:6333 qdrant/qdrant:v1.19.0",
    evidence="Verified: docker start qdrant && curl -sf http://127.0.0.1:6333/healthz ok",
    scope={"tool_version": {"docker": "24.0.0"}, "os": "Windows 11"},
    source=MemorySource.HUMAN_CONFIRMED,
)
```

## 🧠 Memory Payload Schema

Every memory in Qdrant follows this schema:

```json
{
  "problem": "string",
  "solution": "string",
  "status": "hypothesis|observed|confirmed|superseded|failed",
  "evidence": "string (what was actually observed)",
  "scope": {
    "tool_version": {"tool": "version"},
    "configs": {"key": "value"},
    "os": "Windows 11",
    "notes": "additional context"
  },
  "created_at": "ISO8601",
  "last_verified_at": "ISO8601",
  "source": "self-diagnosed|agent-suggested|human-confirmed|goap-research|manual",
  "supersedes": "memory_id_or_null"
}
```

**Collections:**
- `hermes_memory` — Main store (SOT)
- `hermes_conversations` — Problem→solution pairs from sessions
- `goap_staging.json` — File-based staging queue for GOAP candidates

## 🔄 Integration with Dual-Agent Workspace

Works with `/dual-agent-workspace` for Hermes + Claude Code collaboration:

```python
# Hermes handles: research, planning, specs, docs, architecture
# Claude Code handles: implementation, refactoring, testing

# Tasks stored in Qdrant with metadata:
{
  "agent_type": "hermes|claude-code",
  "status": "pending|assigned|in_progress|completed|failed",
  "task_id": "uuid",
  "dependencies": ["task_id_1", "task_id_2"]
}
```

See `references/dual_agent_integration.md` for full integration guide.

## 🛡 Key Design Principles

| Principle | Enforcement |
|-----------|-------------|
| **Memory ≠ Truth** | Every retrieved fix is a *candidate* |
| **Provenance Required** | GOAP tracks source URL, title, excerpt |
| **Freshness Decay** | 30-day half-life reduces stale memory confidence |
| **Scope Awareness** | Tool versions, OS, configs checked before apply |
| **Audit Trail** | Every attempt writes back with new `last_verified_at` |
| **No Permanent Labels** | Contradiction → immediate downgrade to hypothesis |
| **Research Isolation** | GOAP stages only; never touches confirmed |
| **Human-in-the-Loop** | Gate holds medium-confidence for approval |
| **Serialized Writes** | `_write_lock` prevents race conditions |
| **Scheduled Sweeps** | Weekly re-verification of aging memories |

## 📋 Requirements

```txt
qdrant-client>=1.19.0
ollama>=0.3.0
mcp>=1.0.0
```

Install:
```bash
pip install -r requirements.txt
```

## 🧪 Testing

```bash
# Run demo (requires Qdrant + Ollama running)
python scripts/demo.py

# Validate schema
python -c "from qdrant_schema import validate_payload; print(validate_payload({...}))"
```

## 📚 Documentation

- [System Prompt Template](templates/system_prompt.txt) — Paste as Hermes system prompt
- [GOAP Subagent Prompt](templates/goap_subagent_prompt.txt) — GOAP behavior definition
- [Dual-Agent Integration](references/dual_agent_integration.md) — Hermes + Claude Code workflow

## 🤝 Contributing

1. Fork the repository
2. Create feature branch: `git checkout -b feature/amazing-feature`
3. Commit changes: `git commit -m 'Add amazing feature'`
4. Push to branch: `git push origin feature/amazing-feature`
5. Open a Pull Request

## 📄 License

MIT License - see [LICENSE](LICENSE) for details.

## 🙏 Acknowledgments

- [Hermes Agent](https://hermes-agent.nousresearch.com) — The agent framework
- [Qdrant](https://qdrant.tech) — Vector database
- [Ollama](https://ollama.com) — Local embeddings
- [Nous Research](https://nousresearch.com) — Hermes development

---

**Built for persistent, self-correcting AI agents that learn over time.**