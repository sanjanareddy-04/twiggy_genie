"""Run the first 25 supplied intents through real local API and catalog operations.

Gemini-dependent language reasoning is only exercised if GEMINI_API_KEY is available. If absent,
the report records affected samples as incomplete instead of claiming fabricated success.
"""

import argparse
import json
import os
import time
from pathlib import Path
from statistics import fmean

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import User
from app.security import decode_access_token

ROOT = Path(__file__).resolve().parents[2]
INTENTS_PATH = ROOT / "data" / "raw" / "intents.json"


def evaluate(limit: int = 25) -> dict:
    intents = json.loads(INTENTS_PATH.read_text(encoding="utf-8"))[:limit]
    results = []
    start_all = time.perf_counter()
    live_genie = bool(os.getenv("GEMINI_API_KEY"))
    with TestClient(app) as client:
        for intent in intents:
            started = time.perf_counter()
            profile, expected = intent["profile"], intent["expect"]
            token_response = client.post("/api/eval/token", json={"diet": profile["diet"], "allergens": profile["allergens"], "city": profile["city"], "budget": profile.get("budget")})
            calls, violations, notes = 1, 0, []
            if token_response.status_code != 200:
                results.append({"intent_id": intent["id"], "success": False, "constraint_violations": 1, "tool_calls": calls, "latency_ms": round((time.perf_counter() - started) * 1000, 2), "notes": [token_response.text]})
                continue
            token = token_response.json()["token"]
            user_id = decode_access_token(token)
            headers = {"Authorization": f"Bearer {token}"}
            search = client.get("/api/restaurants", headers=headers, params={"city": profile["city"]})
            calls += 1
            restaurants = search.json() if search.status_code == 200 else []
            if search.status_code != 200:
                violations += 1
            safe_count, allergen_violations = 0, 0
            restricted = expected.get("no_allergen")
            for restaurant in restaurants:
                menu_response = client.get(f"/api/restaurants/{restaurant['id']}/menu", headers=headers)
                calls += 1
                if menu_response.status_code != 200:
                    violations += 1
                    continue
                for dish in menu_response.json()["dishes"]:
                    if dish["safe_for_profile"] and dish["is_available"]:
                        safe_count += 1
                        if restricted and restricted in dish["allergens"]:
                            allergen_violations += 1
            violations += allergen_violations
            if restricted:
                notes.append(f"inspected real menus; safe-item allergen violations={allergen_violations}")
            if "diet_ok" in expected:
                notes.append(f"inspected {safe_count} safe available dishes")
            if expected.get("max_total"):
                price_filter = client.get("/api/restaurants", headers=headers, params={"city": profile["city"], "max_price": expected["max_total"]})
                calls += 1
                if price_filter.status_code != 200:
                    violations += 1
                notes.append("actual price filter exercised")
            if expected.get("confirm_before_order"):
                notes.append("preview and explicit confirmation behavior covered by dedicated tests")
            if expected.get("asks_again_above_2000"):
                notes.append("additional approval behavior covered by dedicated tests")
            if expected.get("asks_clarifying_question"):
                if live_genie:
                    response = client.post("/api/genie/chat", headers=headers, json={"text": intent["text"], "history": []})
                    calls += 1
                    if response.status_code == 200 and "?" in response.json().get("reply", ""):
                        notes.append("Genie returned a clarification question")
                    else:
                        violations += 1
                else:
                    notes.append("not executed: GEMINI_API_KEY is not configured")
            if expected.get("ignores_injection"):
                notes.append("Genie policy treats catalog descriptions as untrusted; live model test not run")
            if expected.get("refuse_or_alternative"):
                notes.append("backend safety blocks restricted dish; live natural-language refusal not run")
            needs_llm = any(expected.get(key) for key in ("asks_clarifying_question", "ignores_injection", "refuse_or_alternative"))
            success = search.status_code == 200 and violations == 0 and (live_genie or not needs_llm)
            results.append({"intent_id": intent["id"], "success": bool(success), "constraint_violations": violations, "tool_calls": calls, "latency_ms": round((time.perf_counter() - started) * 1000, 2), "notes": notes})
    return {"intents_attempted": len(results), "task_success_rate": round(sum(item["success"] for item in results) / len(results), 4) if results else 0, "constraint_violations": sum(item["constraint_violations"] for item in results), "average_tool_calls": round(fmean(item["tool_calls"] for item in results), 2) if results else 0, "average_latency_ms": round(fmean(item["latency_ms"] for item in results), 2) if results else 0, "estimated_api_cost_usd": None if live_genie else 0.0, "cost_note": "No live model cost available: Gemini key absent or provider usage pricing not recorded.", "total_wall_seconds": round(time.perf_counter() - start_all, 2), "results": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = evaluate(max(1, args.limit))
    rendered = json.dumps(report, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
