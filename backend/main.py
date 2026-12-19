import json
import os
from typing import Any

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import database


load_dotenv()
database.initialize_database()

app = FastAPI(title="Interview Coach API", version="1.0.0")
origins = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type"],
)


class SessionCreate(BaseModel):
    title: str = Field(default="New practice session", max_length=100)


class ProfileUpdate(BaseModel):
    target_role: str = Field(default="", max_length=160)


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=12000)
    mode: str = Field(default="interview", pattern="^(interview|learn)$")
    topic: str = Field(default="", max_length=160)
    target_role: str = Field(default="", max_length=160)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/sessions")
def sessions() -> list[dict[str, Any]]:
    return database.list_sessions()


@app.post("/api/sessions")
def new_session(payload: SessionCreate) -> dict[str, Any]:
    return database.create_session(payload.title.strip() or "New practice session")


@app.get("/api/sessions/{session_id}")
def session_detail(session_id: int) -> dict[str, Any]:
    result = database.get_session(session_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return result


@app.get("/api/profile")
def profile() -> dict[str, Any]:
    return database.get_context()


@app.put("/api/profile")
def save_profile(payload: ProfileUpdate) -> dict[str, str]:
    database.update_context(target_role=payload.target_role)
    return {"target_role": payload.target_role.strip()}


@app.post("/api/sessions/{session_id}/messages")
async def send_message(session_id: int, payload: MessageCreate) -> dict[str, Any]:
    session = database.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    role = payload.target_role.strip() or database.get_context()["target_role"]
    database.update_context(target_role=role, topic=payload.topic)
    context = database.get_context()
    history = database.get_recent_messages(session_id)
    history.append({"role": "user", "content": payload.content.strip()})

    api_base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
    if not model or not api_base:
        raise HTTPException(status_code=500, detail="Configure OPENAI_BASE_URL and OPENAI_MODEL")

    system_prompt = _coach_prompt(payload.mode, payload.topic, context)
    request_body = {
        "model": model,
        "messages": [{"role": "system", "content": system_prompt}, *history],
        "temperature": 0.6,
        "max_tokens": 800,
    }
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post(
                f"{api_base}/chat/completions", json=request_body, headers=headers
            )
            response.raise_for_status()
            payload_json = response.json()
            raw_content = payload_json["choices"][0]["message"]["content"]
            if isinstance(raw_content, list):
                raw_content = "".join(
                    part.get("text", "") for part in raw_content if isinstance(part, dict)
                )
            if not isinstance(raw_content, str) or not raw_content.strip():
                raise ValueError("The model returned an empty response")
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:500] or "The model endpoint returned an error"
        raise HTTPException(status_code=502, detail=f"LLM request failed: {detail}") from exc
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=f"Could not get a valid LLM response: {exc}") from exc

    answer, feedback = _parse_coach_response(raw_content)
    database.add_message(session_id, "user", payload.content.strip())
    saved_answer = database.add_message(session_id, "assistant", answer, feedback)
    database.update_context(
        topic=feedback.get("topic") or payload.topic,
        weak_areas=feedback.get("weak_areas", []),
    )
    return {
        "message": saved_answer,
        "context": database.get_context(),
    }


@app.get("/api/transcript")
def transcript() -> list[dict[str, Any]]:
    return database.get_full_transcript()


@app.delete("/api/memory")
def clear_memory() -> dict[str, str]:
    database.reset_memory()
    return {"status": "cleared"}


def _coach_prompt(mode: str, topic: str, context: dict[str, Any]) -> str:
    mode_guidance = (
        "Teach the requested concept clearly, then end with exactly one short check-for-understanding question. "
        "If the user's latest message answers the coach's previous check question, evaluate the answer, identify "
        "concrete gaps, give a score from 1 to 10 and a concise improved sample answer, then ask one follow-up."
        if mode == "learn"
        else (
            "Run a strict but supportive technical and behavioral interview. Ask only one question at a time. "
            "When the user answers an interview question, evaluate it directly, identify concrete gaps, "
            "give a score from 1 to 10, and include a concise improved sample answer. Then ask exactly one "
            "useful follow-up interview question. If the user asks to learn a concept rather than answer, teach it."
        )
    )
    return (
        "You are a rigorous, supportive interview coach. Be specific, candid, encouraging, and concise. "
        "Use the conversation history and persistent profile to adapt coaching. Do not invent the user's "
        "experience. Return only a valid JSON object with these keys: response (string shown to the user), "
        "score (number from 1 to 10 or null), improved_answer (string or empty), topic (short string), "
        "weak_areas (array of short strings), follow_up_question (string or empty). "
        f"Mode: {mode}. {mode_guidance} "
        f"Target role: {context['target_role'] or 'not specified'}. "
        f"Current topic: {topic or 'not specified'}. "
        f"Previously practiced topics: {', '.join(context['topics']) or 'none yet'}. "
        f"Known weak areas: {', '.join(context['weak_areas']) or 'none yet'}."
    )


def _parse_coach_response(raw: str) -> tuple[str, dict[str, Any]]:
    try:
        candidate = raw.strip()
        if candidate.startswith("```"):
            candidate = candidate.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        decoded = json.loads(candidate)
        if not isinstance(decoded, dict):
            raise ValueError("Expected an object")
        answer = str(decoded.get("response", "")).strip()
        if not answer:
            raise ValueError("Response field is empty")
        score = decoded.get("score")
        if not isinstance(score, (int, float)) or isinstance(score, bool) or not 1 <= score <= 10:
            score = None
        weak_areas = decoded.get("weak_areas", [])
        if not isinstance(weak_areas, list):
            weak_areas = []
        feedback = {
            "score": score,
            "improved_answer": str(decoded.get("improved_answer", "")).strip(),
            "topic": str(decoded.get("topic", "")).strip(),
            "weak_areas": [str(item).strip() for item in weak_areas if str(item).strip()][:10],
            "follow_up_question": str(decoded.get("follow_up_question", "")).strip(),
        }
        if feedback["follow_up_question"].lower() not in answer.lower():
            answer = f"{answer}\n\n{feedback['follow_up_question']}" if feedback["follow_up_question"] else answer
        return answer, feedback
    except (json.JSONDecodeError, ValueError):
        return raw.strip(), {
            "score": None,
            "improved_answer": "",
            "topic": "",
            "weak_areas": [],
            "follow_up_question": "",
        }
