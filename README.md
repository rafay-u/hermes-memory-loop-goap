# Hermes Memory Loop + GOAP Research Subagent

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" />
  <img src="https://img.shields.io/badge/License-MIT-green?style=for-the-badge" />
  <img src="https://img.shields.io/badge/Qdrant-Vector_DB-00D9FF?style=for-the-badge&logo=qdrant&logoColor=white" />
  <img src="https://img.shields.io/badge/Ollama-Local_LLM-000?style=for-the-badge&logo=ollama&logoColor=white" />
  <img src="https://img.shields.io/badge/Hermes_Agent-Framework-000?style=for-the-badge&logoColor=white" />
</p>

A **persistent memory system for AI agents** with a strict **retrieve → validate → apply → write-back** loop, parallel **GOAP research subagent** for gap discovery, and an **orchestration gate** that prevents research agents from corrupting production knowledge.

> **Built by [Rafay](https://github.com/YOUR_USERNAME)** — Automation Consultant | n8n + AI Workflows | Islamabad, Pakistan

---

## 🎯 The Problem

| Issue | Consequence |
|-------|-------------|
| Agents forget between sessions | Re-solve same problems repeatedly |
| Retrieved fixes applied blindly | Scope mismatches, stale configs |
| Research agents write to prod memory | Hallucinations become "truth" |
| No freshness tracking | 6-month-old fixes used blindly |
| No audit trail | Can't debug why a fix was applied |

---

## 🏗 Architecture: Three Layers

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ LAYER 1: CORE HERMES LOOP (scripts/hermes_loop.py)                          │
│  8 Steps: UNDERSTAND → RETRIEVE → RANK → SCOPE CHECK → STATE →             │
│           APPLY/INVESTIGATE → WRITE BACK → REOPEN ON CONTRADICTION         │
│                                                                             │
│  • Semantic retrieval from Qdrant via brain-memory MCP                     │
│  • Score = similarity × status_weight × freshness_decay                    │
│  • Scope check: tool versions, OS, configs before apply                    │
│  • Mandatory write-back on EVERY attempt                                   │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼ (score < 0.65)
┌─────────────────────────────────────────────────────────────────────────────┐
│ LAYER 2: GOAP RESEARCH SUBAGENT (scripts/goap_research_subagent.py)        │
│  Parallel, non-blocking research:                                          │
│  RESEARCH (Qdrant + web) → SYNTHESIZE → TEST (isolated) → STAGE           │
│                                                                             │
│  • Provenance mandatory for every source                                   │
│  • Output: hypothesis candidates → staging queue                           │
│  • 🚫 NEVER writes confirmed — only stages                                 │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ LAYER 3: ORCHESTRATION GATE (scripts/orchestration.py)                     │
│  Single Source of Truth enforcement:                                       │
│  GOAP → Staging Queue → Gate (verify live) → Promote                       │
│                                                                             │
│  • Only Hermes write-back OR Human approval → status=confirmed             │
│  • Serialized writes (_write_lock)                                         │
│  • Scheduled sweeps: weekly re-check of aging confirmed memories           │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 🚀 Quick Start

### Prerequisites
```bash
# Qdrant (vector database)
docker run -d --name qdrant --restart unless-stopped \
  -p 6333:6333 -v qdrant_storage:/qdrant/storage qdrant/qdrant:v1.19.0

# Ollama (embeddings)
ollama pull nomic-embed-text && ollama serve &

# Verify
curl -sf http://127.0.0.1:6333/healthz && echo "Qdrant ✓"
ollama list | grep nomic-embed-text && echo "Ollama ✓"
```

### Install in Hermes Agent
```bash
# Clone & copy to Hermes skills directory
git clone https://github.com/YOUR_USERNAME/hermes-memory-loop-goap.git
cp -r hermes-memory-loop-goap ~/.hermes/profiles/<your-profile>/skills/autonomous-ai-agents/

# Restart Hermes → skill loads automatically
```

### Run Demo
```bash
cd hermes-memory-loop-goap/scripts
python demo.py
```

---

## 💻 Usage

### Basic Memory Loop
```python
from hermes_loop import HermesMemoryLoop, EnvFacts, MemoryStatus, MemorySource

loop = HermesMemoryLoop(qdrant_url="http://127.0.0.1:6333")

env = EnvFacts(
    tool_versions={"docker": "24.0.0", "qdrant": "1.19.0"},
    os="Windows 11",
    configs={"qdrant_url": "http://127.0.0.1:6333"}
)

problem = "Qdrant connection refused on Windows after reboot"
candidates = loop.retrieve_and_rank(problem, env, top_k=5)

if candidates and candidates[0].score > 0.65:
    # High confidence - apply with verification
    result = loop.apply_and_verify(
        candidates[0], env,
        actual_result="docker start qdrant && curl http://127.0.0.1:6333/healthz ok",
        worked=True
    )
else:
    # Low confidence - dispatch GOAP research
    from goap_research_subagent import GOAPResearchSubagent, create_gap_fill_task
    from orchestration import OrchestrationGate, GateDecision
    
    goap = GOAPResearchSubagent(loop)
    gate = OrchestrationGate(loop, goap)
    
    task = create_gap_fill_task(problem, env)
    candidate = goap.dispatch(task)  # Non-blocking
    
    # Later: gate verification
    decision = gate.verify(candidate, problem)
    if decision == GateDecision.PROMOTE:
        gate.promote(candidate, decision, "Human verified")
```

### Write Confirmed Memory
```python
record = loop.write_hypothesis(
    problem="Qdrant connection refused after reboot",
    solution="docker run -d --name qdrant --restart unless-stopped -p 6333:6333 qdrant/qdrant:v1.19.0",
    evidence="Verified: docker start qdrant && curl -sf http://127.0.0.1:6333/healthz ok",
    scope={"tool_version": {"docker": "24.0.0"}, "os": "Windows 11"},
    source=MemorySource.HUMAN_CONFIRMED,
)
```

---

## 📋 Memory Schema (Qdrant Payload)

```json
{
  "problem": "string",
  "solution": "string",
  "status": "hypothesis|observed|confirmed|superseded|failed",
  "evidence": "what was actually observed",
  "scope": {
    "tool_version": {"tool": "version"},
    "configs": {"key": "value"},
    "os": "Windows 11",
    "notes": "context"
  },
  "created_at": "ISO8601",
  "last_verified_at": "ISO8601",
  "source": "self-diagnosed|agent-suggested|human-confirmed|goap-research|manual",
  "supersedes": "memory_id_or_null"
}
```

---

## 🤝 Dual-Agent Workspace Integration

Works with `/dual-agent-workspace` for **Hermes + Claude Code** collaboration:

| Agent | Role |
|-------|------|
| **Hermes** | Research, planning, memory loop, GOAP dispatch, verification |
| **Claude Code** | Implementation, refactoring, testing |

Tasks stored in Qdrant with metadata: `agent_type`, `status`, `task_id`, `dependencies`.

See [`references/dual_agent_integration.md`](references/dual_agent_integration.md) for full guide.

---

## 🛡 Key Design Principles

| Principle | Enforcement |
|-----------|-------------|
| **Memory ≠ Truth** | Every retrieved fix is a *candidate* |
| **Provenance Required** | GOAP tracks source URL, title, excerpt |
| **Freshness Decay** | 30-day half-life reduces stale confidence |
| **Scope Awareness** | Versions, OS, configs checked before apply |
| **Audit Trail** | Every attempt writes back with new timestamp |
| **No Permanent Labels** | Contradiction → immediate downgrade to hypothesis |
| **Research Isolation** | GOAP stages only; never touches confirmed |
| **Human-in-the-Loop** | Gate holds medium-confidence for approval |
| **Serialized Writes** | `_write_lock` prevents race conditions |
| **Scheduled Sweeps** | Weekly re-verification of aging memories |

---

## 📁 Project Structure

```
hermes-memory-loop-goap/
├── scripts/
│   ├── hermes_loop.py              # Core 8-step loop (363 lines)
│   ├── goap_research_subagent.py   # GOAP research agent (322 lines)
│   ├── orchestration.py            # Gate + SOT (171 lines)
│   ├── qdrant_schema.py            # Payload validation (184 lines)
│   └── demo.py                     # End-to-end demo
├── templates/
│   ├── system_prompt.txt           # Hermes system prompt
│   └── goap_subagent_prompt.txt    # GOAP behavior prompt
├── references/
│   └── dual_agent_integration.md   # Hermes + Claude Code guide
├── requirements.txt
├── setup.py
├── INSTALL.md                      # Hermes installation guide
├── CONTRIBUTING.md
└── LICENSE (MIT)
```

---

## 📦 Requirements

```txt
qdrant-client>=1.19.0
ollama>=0.3.0
mcp>=1.0.0
```

```bash
pip install -r requirements.txt
```

---

## 📚 Documentation

| File | Purpose |
|------|---------|
| [`INSTALL.md`](INSTALL.md) | Full Hermes Agent installation guide |
| [`templates/system_prompt.txt`](templates/system_prompt.txt) | Paste as Hermes system prompt |
| [`templates/goap_subagent_prompt.txt`](templates/goap_subagent_prompt.txt) | GOAP subagent behavior |
| [`references/dual_agent_integration.md`](references/dual_agent_integration.md) | Hermes + Claude Code workflow |

---

## 👨‍💻 Author

**Rafay** — Automation Consultant | AI Engineer  
📍 Islamabad, Pakistan | 🌐 [LinkedIn](https://linkedin.com/in/rafay-automation) | 📧 nottafybutreal@gmail.com

### My Work
- **n8n + AI Workflows** — Invoice extraction, WhatsApp bots, YouTube pipelines, lead gen
- **RAG Systems** — Qdrant, Supabase, hybrid search, re-ranking
- **Agent Architecture** — Hermes Agent, MCP, context engineering, memory loops
- **Voice AI** — Vapi, ElevenLabs, Twilio call automation

---

## 📄 License

MIT License — see [`LICENSE`](LICENSE) for details.

---

## ⭐ Star This Repo

If this helps you build smarter agents, please ⭐ the repository!

<p align="center">
  <a href="https://github.com/YOUR_USERNAME/hermes-memory-loop-goap/stargazers">
    <img src="https://img.shields.io/github/stars/YOUR_USERNAME/hermes-memory-loop-goap?style=social" />
  </a>
</p>