#!/usr/bin/env python3
"""Minimal recipe invariant extraction and reconciliation prototype."""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable


@dataclass
class Recipe:
    recipe_id: str
    title: str
    ingredients: list[str]
    steps: list[str]


@dataclass
class NormalizedIngredient:
    raw: str
    quantity: str | None
    unit: str | None
    item: str
    prep_note: str | None = None


@dataclass
class Invariant:
    key: str
    statement: str
    support_recipe_ids: list[str] = field(default_factory=list)


QUANTITY_RE = re.compile(r"^\s*(\d+(?:/\d+)?(?:\.\d+)?)\s+", re.IGNORECASE)
UNIT_RE = re.compile(
    r"\b(cups?|tbsp|tsp|tablespoons?|teaspoons?|grams?|g|kg|oz|ounces?|ml|l|cloves?)\b",
    re.IGNORECASE,
)


def parse_ingredient(raw: str) -> NormalizedIngredient:
    quantity = None
    unit = None
    item = raw.strip().lower()

    q = QUANTITY_RE.search(item)
    if q:
        quantity = q.group(1)
        item = item[q.end() :].strip()

    u = UNIT_RE.search(item)
    if u:
        unit = u.group(1).lower()
        item = (item[: u.start()] + item[u.end() :]).strip()

    prep_note = None
    if "," in item:
        parts = [p.strip() for p in item.split(",", maxsplit=1)]
        item, prep_note = parts[0], parts[1]

    return NormalizedIngredient(raw=raw, quantity=quantity, unit=unit, item=item, prep_note=prep_note)


def normalize_recipe(recipe: Recipe) -> dict:
    return {
        "recipe_id": recipe.recipe_id,
        "title": recipe.title,
        "ingredients": [parse_ingredient(i).__dict__ for i in recipe.ingredients],
        "steps": [{"step_id": i + 1, "text": step} for i, step in enumerate(recipe.steps)],
    }


def extract_invariants(recipe: Recipe) -> list[Invariant]:
    text = " ".join(recipe.steps).lower()
    invariants: list[Invariant] = []

    def add(key: str, statement: str) -> None:
        invariants.append(Invariant(key=key, statement=statement, support_recipe_ids=[recipe.recipe_id]))

    if "toast" in text and "rice" in text:
        add("toast_rice", "Toast rice before adding most liquid")

    if "ladle" in text or "one ladle" in text:
        add("gradual_liquid", "Add broth gradually while stirring")

    if "do not rinse" in text or "don't rinse" in text:
        add("rinse_policy:no", "Do not rinse rice before cooking")
    elif "rinse" in text:
        add("rinse_policy:yes", "Rinse rice before cooking")

    if "white wine" in text:
        add("wine_optional", "Use white wine after toasting/aromatics")

    if "stir" in text:
        add("stirring", "Stir regularly to release starch and control texture")

    if "al dente" in text or "tender" in text:
        add("doneness", "Cook to al dente/tender with slight bite")

    if "off the heat" in text and ("butter" in text or "parmesan" in text):
        add("finish_off_heat", "Finish with fat/cheese off heat for emulsification")

    return invariants


def reconcile(all_invariants: Iterable[Invariant]) -> dict:
    grouped: dict[str, Invariant] = {}
    for inv in all_invariants:
        if inv.key not in grouped:
            grouped[inv.key] = Invariant(key=inv.key, statement=inv.statement, support_recipe_ids=[])
        grouped[inv.key].support_recipe_ids.extend(inv.support_recipe_ids)

    contradictions = []
    if "rinse_policy:yes" in grouped and "rinse_policy:no" in grouped:
        contradictions.append(
            {
                "topic": "rinse_policy",
                "sides": {
                    "yes": grouped["rinse_policy:yes"].support_recipe_ids,
                    "no": grouped["rinse_policy:no"].support_recipe_ids,
                },
            }
        )

    consensus = []
    optional = []
    for key, inv in grouped.items():
        if key.startswith("rinse_policy"):
            continue
        if len(set(inv.support_recipe_ids)) >= 2:
            consensus.append(inv)
        else:
            optional.append(inv)

    return {
        "consensus": [inv.__dict__ for inv in consensus],
        "optional": [inv.__dict__ for inv in optional],
        "contradictions": contradictions,
    }


def beginner_plan(reconciled: dict) -> dict:
    steps = [
        "Prep aromatics and measure hot broth.",
        "Toast rice in fat until edges look translucent.",
        "Add liquid gradually, stir regularly, and monitor texture.",
        "Stop at al dente, then finish off heat with butter/cheese if desired.",
    ]

    follow_up_queries = []
    if reconciled["contradictions"]:
        follow_up_queries.append("Refine by style: e.g., 'traditional Milanese risotto do not rinse'")
        follow_up_queries.append("Refine by goal: e.g., 'beginner creamy risotto rinse policy'")

    return {
        "plan_steps": steps,
        "consensus_count": len(reconciled["consensus"]),
        "optional_count": len(reconciled["optional"]),
        "needs_refinement": bool(reconciled["contradictions"]),
        "follow_up_queries": follow_up_queries,
    }


def load_recipes(path: Path) -> list[Recipe]:
    data = json.loads(path.read_text())
    return [Recipe(**item) for item in data["recipes"]]


def run(path: Path) -> dict:
    recipes = load_recipes(path)
    normalized = [normalize_recipe(r) for r in recipes]

    invs: list[Invariant] = []
    for r in recipes:
        invs.extend(extract_invariants(r))

    reconciled = reconcile(invs)
    plan = beginner_plan(reconciled)

    return {
        "normalized": normalized,
        "reconciled": reconciled,
        "beginner_plan": plan,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    args = parser.parse_args()

    print(json.dumps(run(args.input), indent=2))


if __name__ == "__main__":
    main()
