#!/usr/bin/env python3
"""Agentic recipe loop with provider search, reranking, LLM analysis, and expansion decision."""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


# ---------- Data models ----------


@dataclass
class RecipeCandidate:
    recipe_id: str
    title: str
    ingredients: list[str]
    steps: list[str]
    source: str
    score: float = 0.0


@dataclass
class Invariant:
    key: str
    statement: str
    evidence: list[str]
    explicit: bool
    confidence: float
    support_recipe_ids: list[str] = field(default_factory=list)


@dataclass
class LoopIterationResult:
    query: str
    provider: str
    fetched: int
    selected: int
    contradictions: int
    decision: str


API_REQUIREMENTS = {
    "local": {
        "required_env": [],
        "notes": "No external API. Reads local JSON fixture.",
    },
    "spoonacular": {
        "required_env": ["SPOONACULAR_API_KEY"],
        "notes": "Uses complexSearch + recipe information endpoints.",
    },
    "edamam": {
        "required_env": ["EDAMAM_APP_ID", "EDAMAM_APP_KEY"],
        "notes": "Recipe Search API often returns metadata/link for many web recipes.",
    },
    "themealdb": {
        "required_env": [],
        "notes": "Free API; simpler schema and smaller corpus.",
    },
    "foodkg": {
        "required_env": [],
        "notes": "Public SPARQL endpoint for FoodKG recipe graph search.",
    },
    "openai": {
        "required_env": ["OPENAI_API_KEY"],
        "notes": "Needed for llm-rerank, llm-invariants, and llm-decision flags.",
    },
}


# ---------- Utilities ----------


def _get_json(url: str, headers: dict[str, str] | None = None, timeout: int = 20) -> Any:
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-zA-Z]+", text.lower()))


def lexical_score(query: str, candidate: RecipeCandidate) -> float:
    q = _tokenize(query)
    corpus = _tokenize(candidate.title + " " + " ".join(candidate.ingredients))
    if not q:
        return 0.0
    overlap = len(q & corpus) / len(q)
    return overlap


def print_api_requirements() -> None:
    print("API requirements by provider/feature:\n")
    for key, value in API_REQUIREMENTS.items():
        req = ", ".join(value["required_env"]) if value["required_env"] else "None"
        print(f"- {key}: env={req}; {value['notes']}")


# ---------- Providers ----------


def provider_local(query: str, input_path: Path, limit: int = 20) -> list[RecipeCandidate]:
    data = json.loads(input_path.read_text())
    rows = []
    for row in data["recipes"]:
        rows.append(
            RecipeCandidate(
                recipe_id=row["recipe_id"],
                title=row["title"],
                ingredients=row["ingredients"],
                steps=row["steps"],
                source="local",
            )
        )
    rows.sort(key=lambda r: lexical_score(query, r), reverse=True)
    return rows[:limit]


def provider_themealdb(query: str, limit: int = 20) -> list[RecipeCandidate]:
    url = "https://www.themealdb.com/api/json/v1/1/search.php?s=" + urllib.parse.quote(query)
    data = _get_json(url)
    meals = data.get("meals") or []
    out = []
    for meal in meals[:limit]:
        ingredients = []
        for i in range(1, 21):
            ing = (meal.get(f"strIngredient{i}") or "").strip()
            meas = (meal.get(f"strMeasure{i}") or "").strip()
            if ing:
                ingredients.append(f"{meas} {ing}".strip())
        steps = [s.strip() for s in (meal.get("strInstructions") or "").split(".") if s.strip()]
        out.append(
            RecipeCandidate(
                recipe_id=str(meal.get("idMeal")),
                title=meal.get("strMeal") or "",
                ingredients=ingredients,
                steps=steps,
                source="themealdb",
            )
        )
    return out


def provider_spoonacular(query: str, limit: int = 20) -> list[RecipeCandidate]:
    api_key = os.getenv("SPOONACULAR_API_KEY")
    if not api_key:
        raise RuntimeError("SPOONACULAR_API_KEY is required for provider=spoonacular")

    base = "https://api.spoonacular.com/recipes/complexSearch"
    params = urllib.parse.urlencode(
        {
            "query": query,
            "number": min(limit, 10),
            "addRecipeInformation": "true",
            "fillIngredients": "true",
        }
    )
    data = _get_json(f"{base}?{params}", headers={"x-api-key": api_key})
    out = []
    for row in data.get("results", []):
        ingredients = [x.get("original", "") for x in row.get("extendedIngredients", []) if x.get("original")]
        steps = []
        for analyzed in row.get("analyzedInstructions", []):
            for st in analyzed.get("steps", []):
                text = st.get("step")
                if text:
                    steps.append(text)
        out.append(
            RecipeCandidate(
                recipe_id=str(row.get("id")),
                title=row.get("title") or "",
                ingredients=ingredients,
                steps=steps,
                source="spoonacular",
            )
        )
    return out


def provider_edamam(query: str, limit: int = 20) -> list[RecipeCandidate]:
    app_id = os.getenv("EDAMAM_APP_ID")
    app_key = os.getenv("EDAMAM_APP_KEY")
    if not app_id or not app_key:
        raise RuntimeError("EDAMAM_APP_ID and EDAMAM_APP_KEY are required for provider=edamam")

    base = "https://api.edamam.com/api/recipes/v2"
    params = urllib.parse.urlencode(
        {
            "type": "public",
            "q": query,
            "app_id": app_id,
            "app_key": app_key,
            "random": "false",
        }
    )
    data = _get_json(f"{base}?{params}")
    hits = data.get("hits", [])[:limit]
    out = []
    for hit in hits:
        r = hit.get("recipe", {})
        out.append(
            RecipeCandidate(
                recipe_id=(r.get("uri") or r.get("url") or "unknown"),
                title=r.get("label") or "",
                ingredients=r.get("ingredientLines") or [],
                steps=[],
                source="edamam",
            )
        )
    return out


def provider_foodkg(query: str, limit: int = 20) -> list[RecipeCandidate]:
    endpoint = "https://inciteprojects.idea.rpi.edu/foodkg/namespace/kb/sparql"
    escaped_query = query.replace('"', '\\"')
    sparql = f"""
PREFIX recipe-kg: <http://idea.rpi.edu/heals/kb/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?recipe ?label (GROUP_CONCAT(DISTINCT ?ingredientText;separator=" || ") AS ?ingredients)
WHERE {{
  ?recipe rdfs:label ?label .
  FILTER(CONTAINS(LCASE(STR(?label)), LCASE("{escaped_query}")))
  OPTIONAL {{
    ?recipe recipe-kg:uses ?ingredient .
    OPTIONAL {{ ?ingredient rdfs:label ?ingredientLabel . }}
    BIND(COALESCE(?ingredientLabel, STR(?ingredient)) AS ?ingredientText)
  }}
}}
GROUP BY ?recipe ?label
LIMIT {max(1, min(limit, 50))}
""".strip()
    params = urllib.parse.urlencode({"query": sparql, "format": "application/sparql-results+json"})
    data = _get_json(
        f"{endpoint}?{params}",
        headers={"Accept": "application/sparql-results+json"},
    )

    out = []
    for row in data.get("results", {}).get("bindings", []):
        ing_blob = row.get("ingredients", {}).get("value", "")
        ingredients = [x.strip() for x in ing_blob.split(" || ") if x.strip()]
        out.append(
            RecipeCandidate(
                recipe_id=row.get("recipe", {}).get("value", "unknown"),
                title=row.get("label", {}).get("value", ""),
                ingredients=ingredients,
                steps=[],
                source="foodkg",
            )
        )
    return out


PROVIDERS = {
    "local": provider_local,
    "themealdb": provider_themealdb,
    "spoonacular": provider_spoonacular,
    "edamam": provider_edamam,
    "foodkg": provider_foodkg,
}


# ---------- LLM helpers ----------


def openai_chat(model: str, messages: list[dict[str, str]], temperature: float = 0.1) -> str:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is required for LLM features")

    url = "https://api.openai.com/v1/chat/completions"
    payload = json.dumps(
        {
            "model": model,
            "temperature": temperature,
            "messages": messages,
            "response_format": {"type": "json_object"},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        out = json.loads(resp.read().decode("utf-8"))
    return out["choices"][0]["message"]["content"]


def llm_rerank(query: str, candidates: list[RecipeCandidate], top_k: int, model: str) -> list[RecipeCandidate]:
    mini = [
        {
            "idx": i,
            "title": c.title,
            "ingredients": c.ingredients[:12],
            "source": c.source,
        }
        for i, c in enumerate(candidates)
    ]
    prompt = {
        "query": query,
        "task": "return the best candidate indices for a beginner-safe plan",
        "top_k": top_k,
        "candidates": mini,
        "output_schema": {"indices": [0, 1]},
    }
    content = openai_chat(
        model=model,
        messages=[
            {"role": "system", "content": "You rerank recipe candidates for beginner execution reliability."},
            {"role": "user", "content": json.dumps(prompt)},
        ],
    )
    parsed = json.loads(content)
    indices = [i for i in parsed.get("indices", []) if isinstance(i, int) and 0 <= i < len(candidates)]
    unique = []
    for i in indices:
        if i not in unique:
            unique.append(i)
    if not unique:
        return candidates[:top_k]
    return [candidates[i] for i in unique[:top_k]]


# ---------- Invariant extraction + reconciliation ----------


def heuristic_invariants(candidate: RecipeCandidate) -> list[Invariant]:
    text = " ".join(candidate.steps).lower()
    invs: list[Invariant] = []

    def add(key: str, statement: str, evidence: list[str], explicit: bool = True, conf: float = 0.7) -> None:
        invs.append(
            Invariant(
                key=key,
                statement=statement,
                evidence=evidence,
                explicit=explicit,
                confidence=conf,
                support_recipe_ids=[candidate.recipe_id],
            )
        )

    if "toast" in text and "rice" in text:
        add("toast_rice", "Toast rice before most liquid additions", ["toast rice"], True, 0.9)
    if "do not rinse" in text or "don't rinse" in text:
        add("rinse:no", "Do not rinse rice before cooking", ["do not rinse"], True, 0.95)
    elif "rinse" in text:
        add("rinse:yes", "Rinse rice before cooking", ["rinse"], True, 0.9)
    if "ladle" in text or "gradually" in text or "batches" in text:
        add("gradual_liquid", "Add liquid gradually", ["ladle/gradually/batches"], False, 0.75)
    if "stir" in text:
        add("stirring", "Stir regularly", ["stir"], False, 0.75)
    if "off the heat" in text:
        add("finish_off_heat", "Finish off heat with enrichers", ["off the heat"], True, 0.8)

    return invs


def llm_invariants(candidate: RecipeCandidate, model: str) -> list[Invariant]:
    prompt = {
        "title": candidate.title,
        "ingredients": candidate.ingredients,
        "steps": candidate.steps,
        "task": "extract execution invariants for beginner-safe cooking",
        "schema": {
            "invariants": [
                {
                    "key": "string",
                    "statement": "string",
                    "evidence": ["short quotes or paraphrases"],
                    "explicit": True,
                    "confidence": 0.0,
                }
            ]
        },
    }
    content = openai_chat(
        model=model,
        messages=[
            {"role": "system", "content": "Extract only high-value cooking invariants with evidence."},
            {"role": "user", "content": json.dumps(prompt)},
        ],
    )
    parsed = json.loads(content)
    out = []
    for item in parsed.get("invariants", []):
        out.append(
            Invariant(
                key=str(item.get("key", "unknown")),
                statement=str(item.get("statement", "")),
                evidence=[str(e) for e in item.get("evidence", [])],
                explicit=bool(item.get("explicit", False)),
                confidence=float(item.get("confidence", 0.5)),
                support_recipe_ids=[candidate.recipe_id],
            )
        )
    return out


def reconcile(invariants: list[Invariant]) -> dict[str, Any]:
    grouped: dict[str, Invariant] = {}
    for inv in invariants:
        if inv.key not in grouped:
            grouped[inv.key] = Invariant(
                key=inv.key,
                statement=inv.statement,
                evidence=list(inv.evidence),
                explicit=inv.explicit,
                confidence=inv.confidence,
                support_recipe_ids=[],
            )
        grouped[inv.key].support_recipe_ids.extend(inv.support_recipe_ids)
        grouped[inv.key].confidence = max(grouped[inv.key].confidence, inv.confidence)

    contradictions = []
    if "rinse:yes" in grouped and "rinse:no" in grouped:
        contradictions.append(
            {
                "topic": "rinse_policy",
                "yes": grouped["rinse:yes"].support_recipe_ids,
                "no": grouped["rinse:no"].support_recipe_ids,
            }
        )

    consensus = []
    optional = []
    for key, inv in grouped.items():
        if key.startswith("rinse:"):
            continue
        if len(set(inv.support_recipe_ids)) >= 2:
            consensus.append(asdict(inv))
        else:
            optional.append(asdict(inv))

    return {
        "consensus": consensus,
        "optional": optional,
        "contradictions": contradictions,
        "mean_confidence": statistics.mean([i.confidence for i in invariants]) if invariants else 0.0,
    }


# ---------- Decision logic ----------


def heuristic_decision(reconciled: dict[str, Any], contradiction_threshold: int = 1) -> tuple[str, str]:
    contradictions = len(reconciled["contradictions"])
    if contradictions >= contradiction_threshold:
        return "expand_search", "Contradictions exceed threshold"
    if reconciled.get("mean_confidence", 0.0) < 0.6:
        return "expand_search", "Low confidence invariants"
    return "stop", "Sufficient consistency for beginner plan"


def llm_decision(query: str, reconciled: dict[str, Any], model: str) -> tuple[str, str]:
    prompt = {
        "query": query,
        "reconciled": reconciled,
        "task": "Decide if search should expand",
        "schema": {"decision": "expand_search|stop", "reason": "short reason"},
    }
    content = openai_chat(
        model=model,
        messages=[
            {"role": "system", "content": "You are a cautious planner for beginner-safe recipe synthesis."},
            {"role": "user", "content": json.dumps(prompt)},
        ],
    )
    parsed = json.loads(content)
    decision = parsed.get("decision", "stop")
    reason = parsed.get("reason", "No reason provided")
    if decision not in {"expand_search", "stop"}:
        decision = "stop"
    return decision, str(reason)


# ---------- Main loop ----------


def run_loop(args: argparse.Namespace) -> dict[str, Any]:
    provider_fn = PROVIDERS[args.provider]
    provider_warning: str | None = None

    try:
        if args.provider == "local":
            fetched = provider_fn(args.query, Path(args.input), args.fetch_k)
        else:
            fetched = provider_fn(args.query, args.fetch_k)
    except Exception as exc:  # noqa: BLE001
        fetched = []
        provider_warning = f"{args.provider} provider request failed: {exc}"

    for cand in fetched:
        cand.score = lexical_score(args.query, cand)
    fetched = sorted(fetched, key=lambda x: x.score, reverse=True)

    if args.llm_rerank:
        selected = llm_rerank(args.query, fetched, args.select_k, args.model)
    else:
        selected = fetched[: args.select_k]

    all_invariants: list[Invariant] = []
    for cand in selected:
        if args.llm_invariants:
            all_invariants.extend(llm_invariants(cand, args.model))
        else:
            all_invariants.extend(heuristic_invariants(cand))

    reconciled = reconcile(all_invariants)

    if args.llm_decision:
        decision, reason = llm_decision(args.query, reconciled, args.model)
    else:
        decision, reason = heuristic_decision(reconciled, args.contradiction_threshold)
    if provider_warning and not fetched:
        decision = "expand_search"
        reason = f"{reason}; {provider_warning}"

    iteration = LoopIterationResult(
        query=args.query,
        provider=args.provider,
        fetched=len(fetched),
        selected=len(selected),
        contradictions=len(reconciled["contradictions"]),
        decision=decision,
    )

    return {
        "iteration": asdict(iteration),
        "decision_reason": reason,
        "selected": [asdict(s) for s in selected],
        "reconciled": reconciled,
        "api_requirements": API_REQUIREMENTS,
        "provider_warning": provider_warning,
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Recipe search + rerank + invariants + expand/stop decision loop")
    p.add_argument("--query", default="beginner risotto")
    p.add_argument("--provider", choices=sorted(PROVIDERS.keys()), default="local")
    p.add_argument("--input", default="examples/risotto_recipes.json", help="Used when provider=local")
    p.add_argument("--fetch-k", type=int, default=20)
    p.add_argument("--select-k", type=int, default=5)
    p.add_argument("--model", default="gpt-4.1-mini")
    p.add_argument("--llm-rerank", action="store_true")
    p.add_argument("--llm-invariants", action="store_true")
    p.add_argument("--llm-decision", action="store_true")
    p.add_argument("--contradiction-threshold", type=int, default=1)
    p.add_argument("--print-api-requirements", action="store_true")
    return p


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.print_api_requirements:
        print_api_requirements()
        return

    result = run_loop(args)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
