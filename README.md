# Recipe Invariants Prototype

You now have two ways to run this project:

1. **Direct CLI loop** (`prototype/agent_loop.py`) for scripted runs.
2. **Chef interface** (`prototype/chat_cli.py`) for interactive typing + iterative refinement.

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
- You choose provider (`local`, `themealdb`, `spoonacular`, `edamam`).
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

- `--provider {local,themealdb,spoonacular,edamam}`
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
| `--llm-rerank` | `OPENAI_API_KEY` | LLM ranking of recipe candidates. |
| `--llm-invariants` | `OPENAI_API_KEY` | LLM extraction of execution invariants + evidence/confidence. |
| `--llm-decision` | `OPENAI_API_KEY` | LLM stop/expand decision logic. |

---

## Minimal architecture in code

- **Providers**: local, TheMealDB, Spoonacular, Edamam.
- **Reranking**: lexical baseline + optional LLM reranking.
- **Invariant extraction**: heuristic baseline + optional LLM extractor.
- **Reconciliation**: consensus / optional / contradictions.
- **Decision policy**: heuristic or LLM (`expand_search` vs `stop`).

## Notes

- This is a prototype for workflow validation.
- In production add retries, rate-limit guards, caching, schema validation, observability, and legal-compliance controls per provider.
