# Hermes Agent Installation Guide

This guide shows how to install and use the `hermes-memory-loop-goap` skill in your Hermes Agent.

## 📋 Prerequisites

Before installing the skill, ensure you have:

1. **Hermes Agent** installed and configured
2. **Qdrant** running (vector database)
3. **Ollama** running with `nomic-embed-text` model
4. **brain-memory MCP** server registered

---

## 🐳 Infrastructure Setup

### Qdrant (Vector Database)

```bash
# One-time setup
docker run -d \
  --name qdrant \
  --restart unless-stopped \
  -p 6333:6333 \
  -p 6334:6334 \
  -v qdrant_storage:/qdrant/storage \
  qdrant/qdrant:v1.19.0

# Verify
curl -sf http://127.0.0.1:6333/healthz && echo "Qdrant healthy"
```

### Ollama (Embeddings)

```bash
# Install Ollama: https://ollama.com/download
# Pull embedding model
ollama pull nomic-embed-text

# Start server (keep running)
ollama serve &

# Verify
ollama list | grep nomic-embed-text
```

---

## 🔌 Brain-Memory MCP Registration

Register the MCP server in your Hermes config:

### Option A: Via Hermes CLI

```bash
# Add the MCP server (requires brain_mcp_server.py in place)
hermes mcp add brain-memory \
  --command "C:/Users/notta/AppData/Local/hermes/hermes-agent/venv/Scripts/python.exe" \
  --args "C:/Users/notta/brain_mcp_server.py"
```

### Option B: Manual Config Edit

Edit `~/.hermes/profiles/<your-profile>/config.yaml`:

```yaml
mcp_servers:
  brain-memory:
    command: "C:/Users/notta/AppData/Local/hermes/hermes-agent/venv/Scripts/python.exe"
    args:
      - "C:/Users/notta/brain_mcp_server.py"
    enabled: true
```

### Verify MCP Tools Available

Restart Hermes and check:
```
# In Hermes chat:
> What brain-memory tools are available?
# Should show: store_memory, search_memory, log_conversation, search_conversations, health
```

---

## 📦 Skill Installation

### Method 1: Copy to Hermes Skills Directory (Recommended)

```bash
# Clone or download this repository
git clone https://github.com/yourusername/hermes-memory-loop-goap.git
cd hermes-memory-loop-goap

# Copy to your Hermes profile skills
# Windows (PowerShell):
Copy-Item -Path ".\hermes-memory-loop-goap" -Destination "$env:APPDATA\hermes\profiles\<your-profile>\skills\autonomous-ai-agents\" -Recurse

# Windows (Command Prompt):
xcopy /E /I "hermes-memory-loop-goap" "%APPDATA%\hermes\profiles\<your-profile>\skills\autonomous-ai-agents\hermes-memory-loop-goap"

# Linux/Mac:
cp -r hermes-memory-loop-goap ~/.hermes/profiles/<your-profile>/skills/autonomous-ai-agents/
```

### Method 2: Hermes Skill Hub (If Published)

```bash
# Once published to skill hub
hermes skills install hermes-memory-loop-goap
```

### Method 3: Symlink (Development)

```bash
# For active development - symlink so changes are immediate
# Windows (Admin PowerShell):
New-Item -ItemType SymbolicLink -Path "$env:APPDATA\hermes\profiles\<your-profile>\skills\autonomous-ai-agents\hermes-memory-loop-goap" -Target "C:\path\to\hermes-memory-loop-goap"

# Linux/Mac:
ln -s /path/to/hermes-memory-loop-goap ~/.hermes/profiles/<your-profile>/skills/autonomous-ai-agents/
```

---

## ✅ Verify Installation

1. **Restart Hermes Agent** (required for new skills to load)

2. **Check skill loaded:**
   ```
   # In Hermes chat:
   > List my skills
   # Should show: hermes-memory-loop-goap
   ```

3. **Test memory loop:**
   ```
   # In Hermes chat:
   > Run the hermes memory loop demo
   # Or use the system prompt from templates/system_prompt.txt
   ```

---

## 🎯 Usage in Hermes

### As System Prompt (Paste in Hermes Settings)

Copy `templates/system_prompt.txt` and paste as your **system prompt** in Hermes settings, or use it as the system message for your Qdrant retrieval step in n8n.

### As GOAP Subagent Prompt

Copy `templates/goap_subagent_prompt.txt` for the GOAP research subagent behavior.

### Direct Python Usage

```python
# In any Python context with Hermes venv
import sys
sys.path.append(r"C:\Users\<you>\AppData\Local\hermes\profiles\<profile>\skills\autonomous-ai-agents\hermes-memory-loop-goap\scripts")

from hermes_loop import HermesMemoryLoop, EnvFacts
from goap_research_subagent import GOAPResearchSubagent, create_gap_fill_task
from orchestration import OrchestrationGate

loop = HermesMemoryLoop()
goap = GOAPResearchSubagent(loop)
gate = OrchestrationGate(loop, goap)

# ... use as shown in README examples
```

---

## 🔧 Configuration Options

### Environment Variables (Optional)

```bash
# Override defaults
export QDRANT_URL="http://127.0.0.1:6333"
export OLLAMA_URL="http://127.0.0.1:11434"
export EMBED_MODEL="nomic-embed-text"
export HERMES_MEMORY_THRESHOLD="0.65"
export FRESHNESS_HALF_LIFE_DAYS="30"
```

### In-Code Configuration

```python
from hermes_loop import HermesMemoryLoop, MIN_CONFIDENCE_THRESHOLD, FRESHNESS_HALF_LIFE_DAYS

# Adjust thresholds
MIN_CONFIDENCE_THRESHOLD = 0.7  # Higher = stricter
FRESHNESS_HALF_LIFE_DAYS = 14   # Faster decay

loop = HermesMemoryLoop(qdrant_url="http://custom-host:6333")
```

---

## 🧪 Testing Your Setup

### Quick Health Check

```bash
# Test brain-memory MCP
curl -X POST http://localhost:<mcp-port>/health  # If MCP exposes HTTP
# Or in Hermes:
> Use brain-memory health tool
```

### Run Demo Script

```bash
cd /path/to/hermes-memory-loop-goap/scripts
python demo.py
```

Expected: Full demo output showing both confident-match and GOAP paths.

---

## 🔗 Integration with Dual-Agent Workspace

If using the dual-agent workspace (`/dual-agent-workspace`):

```bash
# The skill includes integration reference
cat references/dual_agent_integration.md
```

This enables:
- Hermes: research, planning, memory loop, GOAP dispatch
- Claude Code: implementation, refactoring, testing
- Shared Qdrant task queue with metadata

---

## 🐛 Troubleshooting

| Issue | Solution |
|-------|----------|
| `ModuleNotFoundError: scripts.hermes_loop` | Use absolute import path or install package with `pip install -e .` |
| `Qdrant connection failed` | Check `docker ps`, verify port 6333, check firewall |
| `Ollama embeddings fail` | Verify `ollama serve` running, `nomic-embed-text` pulled |
| `MCP tools not showing` | Restart Hermes after config change; check `hermes mcp list` |
| `Skill not loading` | Verify skill directory name matches `hermes-memory-loop-goap` |
| `Import errors in demo` | Run from `scripts/` directory or install package |

### Debug Mode

```python
# Enable debug logging
import logging
logging.basicConfig(level=logging.DEBUG)

# Test components individually
from hermes_loop import HermesMemoryLoop
loop = HermesMemoryLoop()
print(loop.retrieve_and_rank("test problem", EnvFacts()))
```

---

## 📚 Next Steps

1. **Read the prompts** - `templates/system_prompt.txt` and `templates/goap_subagent_prompt.txt`
2. **Run the demo** - `python scripts/demo.py`
3. **Try a real problem** - Let Hermes solve something using the loop
4. **Check dual-agent integration** - `references/dual_agent_integration.md`
5. **Customize thresholds** - Adjust confidence, freshness for your use case

---

## 💬 Support

- **Issues**: GitHub Issues on this repository
- **Hermes Discord**: #skills channel
- **Documentation**: [hermes-agent.nousresearch.com/docs](https://hermes-agent.nousresearch.com/docs)

---

**Happy memory building!** 🧠✨