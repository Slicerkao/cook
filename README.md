# Recipe Invariants Prototype

You now have two ways to run this project:

1. **Direct CLI loop** (`prototype/agent_loop.py`) for scripted runs.
2. **Chef interface** (`prototype/chat_cli.py`) for interactive typing + iterative refinement.

---

## Dependencies

- **Python 3.10+** (uses standard-library only).
- **No pip packages are required** for local/offline mode.
- Internet providers and LLM features require API keys via environment variables (see API matrix below).

Optional: use a virtualenv, but `pip install -r requirements.txt` is not required for this prototype.

---

## 1) Quick test (works offline)

Run this first to verify everything is wired correctly:

```bash
python3 prototype/agent_loop.py --provider local --query "beginner risotto"
```

Expected: JSON output containing `iteration`, `selected`, `reconciled`, and a decision like `expand_search` if contradictions exist.

Also verify API matrix rendering:

```bash
python3 prototype/agent_loop.py --print-api-requirements
```

---

## 2) Chef interactive interface (what you asked for)

Start the interface:

```bash
python3 prototype/chat_cli.py
```

What happens in the interface:

- You type what you want to cook.
- You choose provider (`local`, `themealdb`, `spoonacular`, `edamam`, `foodkg`).
- You choose whether to enable LLM rerank / LLM invariants / LLM decision.
- The tool prints the **deep research loop outcome**:
  - fetched/selected candidates,
  - consensus invariants,
  - optional invariants,
  - contradictions,
  - expand/stop decision and reason.
- If decision is `expand_search`, you can refine query and run another iteration.

Optional: save run history for later inspection:

```bash
python3 prototype/chat_cli.py --max-iters 3 --output-json runs.json
```

---

## 3) Full scripted loop command (internet + LLM)

```bash
python3 prototype/agent_loop.py \
  --provider spoonacular \
  --query "beginner mushroom risotto" \
  --fetch-k 20 \
  --select-k 5 \
  --llm-rerank \
  --llm-invariants \
  --llm-decision
```

---

## Feature flags

- `--provider {local,themealdb,spoonacular,edamam,foodkg}`
- `--llm-rerank`
- `--llm-invariants`
- `--llm-decision`
- `--contradiction-threshold N`
- `--print-api-requirements`

---

## API requirements by option

| Flag/Provider | Required env vars | What you get |
|---|---|---|
| `--provider local` | none | Local fixture search only (offline baseline). |
| `--provider themealdb` | none | Internet search on free TheMealDB API (simple schema). |
| `--provider spoonacular` | `SPOONACULAR_API_KEY` | Rich recipe structure + ingredients/instructions for deeper analysis. |
| `--provider edamam` | `EDAMAM_APP_ID`, `EDAMAM_APP_KEY` | Broad web recipe metadata and ingredient lines. |
| `--provider foodkg` | none | Public FoodKG SPARQL search (recipe labels + ingredient graph links). |
| `--llm-rerank` | `OPENAI_API_KEY` | LLM ranking of recipe candidates. |
| `--llm-invariants` | `OPENAI_API_KEY` | LLM extraction of execution invariants + evidence/confidence. |
| `--llm-decision` | `OPENAI_API_KEY` | LLM stop/expand decision logic. |

---

## Setting API keys

macOS/Linux:

```bash
export SPOONACULAR_API_KEY="your_key_here"
export EDAMAM_APP_ID="your_app_id"
export EDAMAM_APP_KEY="your_app_key"
export OPENAI_API_KEY="your_openai_key"
```

Windows PowerShell:

```powershell
$env:SPOONACULAR_API_KEY="your_key_here"
$env:EDAMAM_APP_ID="your_app_id"
$env:EDAMAM_APP_KEY="your_app_key"
$env:OPENAI_API_KEY="your_openai_key"
```

Note: the Spoonacular adapter authenticates with the `x-api-key` header (not by printing your key in the URL), while still using the official `recipes/complexSearch` endpoint.

---

## Minimal architecture in code

- **Providers**: local, TheMealDB, Spoonacular, Edamam, FoodKG.
- **Reranking**: lexical baseline + optional LLM reranking.
- **Invariant extraction**: heuristic baseline + optional LLM extractor.
- **Reconciliation**: consensus / optional / contradictions.
- **Decision policy**: heuristic or LLM (`expand_search` vs `stop`).

## Notes

- This is a prototype for workflow validation.
- In production add retries, rate-limit guards, caching, schema validation, observability, and legal-compliance controls per provider.
- If an internet provider is unreachable (for example proxy/tunnel `403`), the CLI now returns JSON with `provider_warning` instead of crashing, so the loop still executes and you can switch/refine providers.
