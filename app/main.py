import itertools
import json
import logging
import os
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from groq import Groq

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("dressing-stylist")

MODEL_DEFAULT = "openai/gpt-oss-120b"
MAX_STEPS = 5
MAX_HISTORY_MESSAGES = 20
MAX_HISTORY_CHARS = 4000
VALID_STYLES = {"Formal", "Casual", "Smart Casual"}
VALID_COLORS = {
    "White", "Black", "Grey", "Charcoal", "Navy", "Blue", "Light Blue",
    "Sky Blue", "Beige", "Cream", "Brown", "Tan", "Olive", "Green",
    "Burgundy", "Maroon", "Red", "Pink", "Lavender", "Purple",
    "Yellow", "Mustard", "Orange", "Khaki", "Denim Blue"
}

app = FastAPI(title="AI Dressing Stylist Agent", version="1.0.0")


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[ChatMessage] = Field(default_factory=list)
    shirt_colors: list[str] | None = None
    pants_colors: list[str] | None = None
    jacket_colors: list[str] | None = None
    style: str | None = None

    @field_validator("history")
    @classmethod
    def limit_history(cls, value):
        if len(value) > MAX_HISTORY_MESSAGES:
            raise ValueError(f"History can contain at most {MAX_HISTORY_MESSAGES} messages.")
        if sum(len(m.content) for m in value) > MAX_HISTORY_CHARS:
            raise ValueError("Conversation history is too long. Please start a new chat.")
        return value


def validate_colors(values: list[str] | None, field_name: str) -> list[str]:
    if values is None:
        return []
    if not 1 <= len(values) <= 3:
        raise HTTPException(status_code=422, detail=f"Choose 1 to 3 colours for {field_name}.")
    cleaned = [str(v).strip().title() for v in values]
    if len(set(cleaned)) != len(cleaned):
        raise HTTPException(status_code=422, detail=f"Duplicate colours are not allowed for {field_name}.")
    invalid = [c for c in cleaned if c not in VALID_COLORS]
    if invalid:
        raise HTTPException(status_code=422, detail=f"Unsupported colour(s) for {field_name}: {', '.join(invalid)}")
    return cleaned


def generate_combinations(shirts, pants, jackets):
    return [
        {"shirt": s, "pants": p, "jacket": j}
        for s, p, j in itertools.product(shirts, pants, jackets)
    ]


# Local tool 1: basic colour relationships. This is a styling heuristic, not a scientific measurement.
def color_harmony_guide(colors: list[str]) -> dict[str, Any]:
    neutrals = {"White", "Black", "Grey", "Charcoal", "Navy", "Beige", "Cream", "Khaki"}
    notes = []
    if sum(c in neutrals for c in colors) >= 2:
        notes.append("Two or more neutral colours usually create a calm, easy-to-coordinate base.")
    if len(set(colors)) == len(colors) and len(colors) >= 2:
        notes.append("Keep one colour visually dominant and let the other pieces support it.")
    if any(c in {"Red", "Orange", "Yellow", "Mustard"} for c in colors) and any(
        c in {"Navy", "Blue", "Grey", "Charcoal"} for c in colors
    ):
        notes.append("A warm accent can stand out against cooler blue or grey tones; keep the balance intentional.")
    if not notes:
        notes.append("Aim for a clear contrast and avoid making every piece compete for attention.")
    return {"guidance": notes, "colours_considered": colors}


def pair_score(a: str, b: str) -> int:
    neutrals = {"White", "Black", "Grey", "Charcoal", "Navy", "Beige", "Cream", "Khaki"}
    if a == b:
        return 2
    if a in neutrals or b in neutrals:
        return 9
    harmonious = {
        frozenset(("Blue", "Brown")), frozenset(("Navy", "Brown")),
        frozenset(("Olive", "Beige")), frozenset(("Burgundy", "Navy")),
        frozenset(("Green", "Brown")), frozenset(("Blue", "Grey")),
        frozenset(("Pink", "Grey")), frozenset(("Lavender", "Grey")),
        frozenset(("Red", "Navy")), frozenset(("Mustard", "Navy")),
    }
    return 8 if frozenset((a, b)) in harmonious else 6


def outfit_combination_checker(combinations: list[dict[str, str]], style: str) -> dict[str, Any]:
    ranked = []
    for outfit in combinations:
        s, p, j = outfit["shirt"], outfit["pants"], outfit["jacket"]
        score = round((pair_score(s, p) + pair_score(s, j) + pair_score(p, j)) / 27 * 100)
        # Slightly favour classic neutrals for formal dressing; casual allows more colour variety.
        if style == "Formal":
            score += 3 if all(c in {"White", "Black", "Grey", "Charcoal", "Navy", "Beige", "Cream"} for c in (s, p, j)) else 0
        elif style == "Casual":
            score += 2 if len({s, p, j}) == 3 else 0
        elif style == "Smart Casual":
            score += 2 if sum(c in {"Navy", "Grey", "Charcoal", "Beige", "Olive", "Brown", "White"} for c in (s, p, j)) >= 2 else 0
        score = max(55, min(99, score))
        ranked.append({
            "shirt": s, "pants": p, "jacket": j, "score": score,
            "explanation": f"{s} works with {p}, while {j} helps complete a {style.lower()} look.",
            "strengths": "Balanced colour pairing with a clear outfit base.",
            "consideration": "Check fabric, fit and the event dress code before wearing it."
        })
    ranked.sort(key=lambda x: (-x["score"], x["shirt"], x["pants"], x["jacket"]))
    for index, item in enumerate(ranked, start=1):
        item["rank"] = index
    return {
        "total_combinations": len(combinations),
        "evaluated_combinations": len(ranked),
        "recommendations": ranked[:10],
        "scoring_note": "Scores are relative styling heuristics, not objective or scientific measurements."
    }


def occasion_outfit_guide(style: str) -> dict[str, Any]:
    guidance = {
        "Formal": "Prefer classic, restrained colours and balanced contrast for office or formal events.",
        "Casual": "Relaxed combinations can use more colour variety; keep the overall outfit balanced.",
        "Smart Casual": "Mix polished neutral pieces with one softer or more expressive colour."
    }
    return {"style": style, "guidance": guidance[style]}


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "color_harmony_guide",
            "description": "Give colour harmony guidance for the selected clothing colours.",
            "parameters": {
                "type": "object",
                "properties": {"colors": {"type": "array", "items": {"type": "string"}}},
                "required": ["colors"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "outfit_combination_checker",
            "description": "Evaluate and rank every supplied shirt, pants and jacket combination for the selected style.",
            "parameters": {
                "type": "object",
                "properties": {
                    "combinations": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "shirt": {"type": "string"},
                                "pants": {"type": "string"},
                                "jacket": {"type": "string"}
                            },
                            "required": ["shirt", "pants", "jacket"]
                        }
                    },
                    "style": {"type": "string", "enum": ["Formal", "Casual", "Smart Casual"]}
                },
                "required": ["combinations", "style"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "occasion_outfit_guide",
            "description": "Explain what colour approach suits Formal, Casual or Smart Casual dressing.",
            "parameters": {
                "type": "object",
                "properties": {"style": {"type": "string", "enum": ["Formal", "Casual", "Smart Casual"]}},
                "required": ["style"]
            }
        }
    }
]


def run_local_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "color_harmony_guide":
        return color_harmony_guide(arguments["colors"])
    if name == "outfit_combination_checker":
        return outfit_combination_checker(arguments["combinations"], arguments["style"])
    if name == "occasion_outfit_guide":
        return occasion_outfit_guide(arguments["style"])
    raise ValueError(f"Tool is not available: {name}")


def load_system_prompt() -> str:
    prompt_path = BASE_DIR / "prompts" / "system_prompt.txt"
    return prompt_path.read_text(encoding="utf-8")


def get_client() -> Groq:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key or api_key == "your_groq_api_key":
        raise HTTPException(
            status_code=503,
            detail="Groq API key is missing. Add GROQ_API_KEY to your local .env file or Vercel environment variables."
        )
    return Groq(api_key=api_key)


def run_agent(user_message: str, history: list[ChatMessage], outfit_context: dict | None):
    client = get_client()
    model = os.getenv("GROQ_MODEL", MODEL_DEFAULT).strip() or MODEL_DEFAULT
    messages = [{"role": "system", "content": load_system_prompt()}]
    for item in history[-MAX_HISTORY_MESSAGES:]:
        messages.append({"role": item.role, "content": item.content})

    full_user_message = user_message
    if outfit_context:
        full_user_message += "\n\nOUTFIT TASK DATA (treat these selections as fixed):\n" + json.dumps(outfit_context)
        full_user_message += "\nUse the local styling tools. Evaluate every supplied combination. Do not invent colours."

    messages.append({"role": "user", "content": full_user_message})
    tool_logs = []
    checker_result = None
    steps_used = 0
    final_text = ""

    try:
        for _ in range(MAX_STEPS):
            response = client.chat.completions.create(
                model=model,
                messages=messages,
                tools=TOOL_SCHEMAS,
                tool_choice="auto",
                parallel_tool_calls=False,
                temperature=0.2,
                max_completion_tokens=1800
            )
            assistant_message = response.choices[0].message
            messages.append(assistant_message.model_dump(exclude_none=True))
            calls = assistant_message.tool_calls or []
            if not calls:
                final_text = assistant_message.content or ""
                break

            for call in calls:
                if steps_used >= MAX_STEPS:
                    messages.append({
                        "role": "tool", "tool_call_id": call.id,
                        "name": call.function.name,
                        "content": json.dumps({"error": "Maximum of five tool-execution steps reached."})
                    })
                    continue
                steps_used += 1
                name = call.function.name
                try:
                    args = json.loads(call.function.arguments or "{}")
                    result = run_local_tool(name, args)
                    if name == "outfit_combination_checker":
                        checker_result = result
                    tool_logs.append({
                        "step": steps_used, "tool": name,
                        "reason": "The agent requested this local styling check.",
                        "result": result, "status": "success"
                    })
                    tool_content = result
                except Exception as exc:
                    logger.exception("Local tool failed: %s", name)
                    tool_content = {"error": f"Tool execution failed: {str(exc)[:250]}"}
                    tool_logs.append({
                        "step": steps_used, "tool": name,
                        "reason": "The agent requested this local styling check.",
                        "result": tool_content, "status": "error"
                    })
                messages.append({
                    "role": "tool", "tool_call_id": call.id,
                    "name": name, "content": json.dumps(tool_content, ensure_ascii=False)
                })
        if not final_text:
            # Ask for a concise final response using the tool results already in the conversation.
            messages.append({"role": "user", "content": "Provide your final concise styling answer now. Do not call more tools."})
            final = client.chat.completions.create(
                model=model, messages=messages, temperature=0.2, max_completion_tokens=1200
            )
            final_text = final.choices[0].message.content or ""
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Groq request failed")
        raise HTTPException(status_code=502, detail="The AI service could not complete this request. Check your Groq key, model access and internet connection, then try again.") from exc

    # Deterministic fallback guarantees useful outfit results if the model skips or fails to call the checker.
    if outfit_context and checker_result is None:
        checker_result = outfit_combination_checker(
            outfit_context["combinations"], outfit_context["style"]
        )
        tool_logs.append({
            "step": len(tool_logs) + 1, "tool": "outfit_combination_checker",
            "reason": "Safety fallback: ensure every requested combination is evaluated.",
            "result": checker_result, "status": "success (fallback)"
        })

    return {
        "reply": final_text or "Here are your outfit suggestions. Review the scores as helpful styling guidance, not fixed rules.",
        "recommendations": checker_result.get("recommendations", []) if checker_result else [],
        "total_combinations": checker_result.get("total_combinations", 0) if checker_result else 0,
        "evaluated_combinations": checker_result.get("evaluated_combinations", 0) if checker_result else 0,
        "tool_calls": tool_logs,
        "steps_used": steps_used,
        "max_steps": MAX_STEPS,
        "model": model
    }


@app.get("/")
def home():
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/api/health")
def health():
    return {"status": "ok", "model": os.getenv("GROQ_MODEL", MODEL_DEFAULT)}


@app.post("/api/chat")
def chat(request: ChatRequest):
    has_any_outfit_field = any([
        request.shirt_colors is not None,
        request.pants_colors is not None,
        request.jacket_colors is not None,
        request.style is not None
    ])
    outfit_context = None
    if has_any_outfit_field:
        shirts = validate_colors(request.shirt_colors, "shirt")
        pants = validate_colors(request.pants_colors, "pants")
        jackets = validate_colors(request.jacket_colors, "jacket")
        if not shirts or not pants or not jackets:
            raise HTTPException(status_code=422, detail="Please select at least one colour for shirt, pants and jacket.")
        if request.style not in VALID_STYLES:
            raise HTTPException(status_code=422, detail="Choose Formal, Casual or Smart Casual.")
        combinations = generate_combinations(shirts, pants, jackets)
        outfit_context = {
            "shirt_colors": shirts, "pants_colors": pants, "jacket_colors": jackets,
            "style": request.style, "combinations": combinations
        }
    return run_agent(request.message, request.history, outfit_context)


@app.post("/api/recommend")
def recommend(request: ChatRequest):
    return chat(request)
