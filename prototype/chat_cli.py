#!/usr/bin/env python3
"""Interactive chef-facing CLI for the deep-research recipe loop."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prototype.agent_loop import run_loop


def yn(prompt: str, default: bool = False) -> bool:
    suffix = "[Y/n]" if default else "[y/N]"
    raw = input(f"{prompt} {suffix} ").strip().lower()
    if not raw:
        return default
    return raw in {"y", "yes"}


def choose_provider() -> str:
    options = ["local", "themealdb", "spoonacular", "edamam"]
    print("\nChoose provider:")
    for idx, opt in enumerate(options, start=1):
        print(f"  {idx}. {opt}")
    raw = input("Provider number [1]: ").strip() or "1"
    try:
        idx = int(raw)
        if 1 <= idx <= len(options):
            return options[idx - 1]
    except ValueError:
        pass
    print("Invalid choice; defaulting to local")
    return "local"


def summarize_result(result: dict) -> None:
    iteration = result["iteration"]
    print("\n=== Deep Research Loop Outcome ===")
    print(f"Query: {iteration['query']}")
    print(f"Provider: {iteration['provider']}")
    print(f"Fetched: {iteration['fetched']} | Selected: {iteration['selected']}")
    print(f"Decision: {iteration['decision']} ({result['decision_reason']})")

    reconciled = result["reconciled"]
    print("\nConsensus invariants:")
    if reconciled["consensus"]:
        for inv in reconciled["consensus"]:
            print(f"- {inv['statement']} (support={len(set(inv['support_recipe_ids']))})")
    else:
        print("- none")

    print("\nOptional invariants:")
    if reconciled["optional"]:
        for inv in reconciled["optional"][:8]:
            print(f"- {inv['statement']} (from {','.join(inv['support_recipe_ids'])})")
    else:
        print("- none")

    print("\nContradictions:")
    if reconciled["contradictions"]:
        for c in reconciled["contradictions"]:
            print(f"- {c['topic']}: yes={c.get('yes', [])} vs no={c.get('no', [])}")
    else:
        print("- none")

    print("\nTop selected recipes:")
    for r in result["selected"][:5]:
        print(f"- [{r['source']}] {r['title']} (score={r['score']:.2f})")


def run_interactive(max_iters: int, output_json: Path | None = None) -> None:
    print("Chef interface: deep research recipe loop")
    query = input("\nWhat are you looking for? ").strip() or "beginner risotto"
    provider = choose_provider()

    llm_rerank = yn("Enable LLM reranking?", default=False)
    llm_invariants = yn("Enable LLM invariant extraction?", default=False)
    llm_decision = yn("Enable LLM expand/stop decision?", default=False)

    args = SimpleNamespace(
        query=query,
        provider=provider,
        input="examples/risotto_recipes.json",
        fetch_k=20,
        select_k=5,
        model="gpt-4.1-mini",
        llm_rerank=llm_rerank,
        llm_invariants=llm_invariants,
        llm_decision=llm_decision,
        contradiction_threshold=1,
    )

    history = []
    for i in range(max_iters):
        print(f"\n--- Iteration {i + 1} ---")
        result = run_loop(args)
        history.append(result)
        summarize_result(result)

        if result["iteration"]["decision"] != "expand_search":
            break

        if not yn("Decision says expand search. Refine query and continue?", default=True):
            break
        query = input("New refined query: ").strip()
        if not query:
            break
        args.query = query

    if output_json:
        output_json.write_text(json.dumps({"runs": history}, indent=2))
        print(f"\nSaved run history to: {output_json}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Interactive CLI for chef-facing deep recipe loop")
    parser.add_argument("--max-iters", type=int, default=3)
    parser.add_argument("--output-json", type=Path)
    args = parser.parse_args()

    run_interactive(max_iters=args.max_iters, output_json=args.output_json)


if __name__ == "__main__":
    main()
