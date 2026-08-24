# Contributing to Hermes Memory Loop + GOAP

Thank you for your interest in contributing! This project implements a persistent memory system for AI agents with strict validation gates.

## 🎯 Ways to Contribute

- **Bug fixes** - Memory loop edge cases, GOAP research improvements
- **Features** - New memory sources, better ranking algorithms, sweep strategies
- **Documentation** - Usage examples, integration guides, API docs
- **Tests** - Unit tests, integration tests, scenario tests
- **Integrations** - Other agent frameworks, vector databases, embedding models

## 🚀 Development Setup

```bash
# 1. Fork and clone
git clone https://github.com/yourusername/hermes-memory-loop-goap.git
cd hermes-memory-loop-goap

# 2. Create virtual environment
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# 3. Install in development mode
pip install -e ".[dev]"

# 4. Start dependencies (Qdrant + Ollama)
docker run -d --name qdrant -p 6333:6333 qdrant/qdrant:v1.19.0
ollama pull nomic-embed-text
ollama serve &

# 5. Run tests
python -m pytest tests/ -v
```

## 📝 Code Style

- **Formatter**: Black (line length 88)
- **Linter**: Ruff
- **Type hints**: Required for all public functions
- **Docstrings**: Google style for all public classes/functions

```bash
# Format code
black scripts/

# Lint
ruff check scripts/

# Type check (if mypy configured)
mypy scripts/
```

## 🧪 Testing Guidelines

### Test Categories

1. **Unit tests** - Individual functions (ranking, decay, scope matching)
2. **Integration tests** - Full loop with real Qdrant/Ollama
3. **Scenario tests** - End-to-end problem solving flows

### Writing Tests

```python
# tests/test_hermes_loop.py
import pytest
from hermes_loop import HermesMemoryLoop, EnvFacts, MemoryStatus

def test_freshness_decay():
    loop = HermesMemoryLoop()
    # Test decay calculation
    ...

def test_scope_match():
    # Test scope matching logic
    ...

def test_ranking():
    # Test candidate ranking with weights
    ...
```

## 🔧 Pull Request Process

1. **Create issue first** - Discuss the change before implementing
2. **Branch naming** - `feature/description`, `fix/description`, `docs/description`
3. **Small commits** - One logical change per commit
4. **Tests required** - New features need tests; bug fixes need regression tests
5. **Update docs** - README, docstrings, integration guides as needed
6. **CI must pass** - All checks green before merge

## 🏗 Architecture Decisions

When proposing changes, consider:

| Component | Change Impact |
|-----------|---------------|
| `hermes_loop.py` | Core loop - affects all memory operations |
| `goap_research_subagent.py` | Research behavior - affects discovery quality |
| `orchestration.py` | Gate logic - affects safety/trust boundaries |
| `qdrant_schema.py` | Data model - breaking change if fields modified |

## 📋 Commit Message Convention

```
type(scope): description

[optional body]

[optional footer]
```

Types: `feat`, `fix`, `docs`, `style`, `refactor`, `test`, `chore`

Examples:
```
feat(loop): add cross-session memory compression
fix(gate): prevent race condition in write_lock
docs(readme): add dual-agent integration example
test(schema): add validation for supersedes field
```

## 🐛 Bug Reports

Include:
- Hermes version, Python version, OS
- Qdrant/Ollama versions
- Steps to reproduce
- Expected vs actual behavior
- Relevant logs (sanitize any sensitive data)

## 💡 Feature Requests

- Describe the problem it solves
- Sketch the proposed API/interface
- Consider backward compatibility
- Note any new dependencies

## 📞 Questions?

- Open a Discussion for design questions
- Check existing issues/PRs first
- Tag maintainers for urgent items

---

**Remember**: This system handles agent memory - correctness > speed. Every change affects what agents "know" and trust.