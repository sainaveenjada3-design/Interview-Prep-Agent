import json
import os
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

ENV_FILE = Path(__file__).resolve().with_name(".env")
load_dotenv(ENV_FILE, override=False)
import database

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
    return {
        "status": "ok",
        "configured_model": os.getenv("OPENAI_MODEL", ""),
    }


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


@app.delete("/api/sessions/{session_id}", status_code=204)
def remove_session(session_id: int) -> None:
    if not database.delete_session(session_id):
        raise HTTPException(status_code=404, detail="Session not found")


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
    placeholder_keys = (
        "",
        "your-openrouter-api-key",
        "replace-with-your-key",
        "replace-with-your-openrouter-api-key",
    )
    if api_key.lower() in placeholder_keys:
        raise HTTPException(
            status_code=500,
            detail="Configure OPENAI_API_KEY in backend/.env before sending messages",
        )

    system_prompt = _coach_prompt(payload.mode, payload.topic, context)
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    messages = [{"role": "system", "content": system_prompt}, *history]
    agent_actions: list[str] = []
    raw_content = ""
    try:
        async with httpx.AsyncClient(timeout=90) as client:
            for _ in range(4):
                request_body = {
                    "model": model,
                    "messages": messages,
                    "temperature": 0.6,
                    "max_tokens": 800,
                    "tools": _agent_tools(),
                    "tool_choice": "auto",
                }
                response = await client.post(
                    f"{api_base}/chat/completions", json=request_body, headers=headers
                )
                response.raise_for_status()
                payload_json = response.json()
                choice = payload_json["choices"][0]
                assistant_message = choice["message"]
                tool_calls = assistant_message.get("tool_calls") or []

                if not tool_calls:
                    raw_content = assistant_message.get("content", "")
                    if isinstance(raw_content, list):
                        raw_content = "".join(
                            part.get("text", "")
                            for part in raw_content
                            if isinstance(part, dict)
                        )
                    if not isinstance(raw_content, str) or not raw_content.strip():
                        raise ValueError("The model returned an empty response")
                    break

                messages.append(assistant_message)
                for tool_call in tool_calls:
                    tool_name = tool_call["function"]["name"]
                    raw_arguments = tool_call["function"].get("arguments", "{}")
                    if isinstance(raw_arguments, dict):
                        arguments = raw_arguments
                    else:
                        try:
                            arguments = json.loads(raw_arguments)
                        except (json.JSONDecodeError, TypeError):
                            arguments = {}
                    tool_call_id = tool_call.get("id")
                    if not isinstance(tool_call_id, str) or not tool_call_id:
                        tool_call_id = f"call-{len(agent_actions) + 1}"
                    tool_result = _execute_agent_tool(
                        session_id=session_id,
                        name=tool_name,
                        arguments=arguments,
                    )
                    agent_actions.append(tool_name)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tool_call_id,
                            "name": tool_name,
                            "content": json.dumps(tool_result),
                        }
                    )
            else:
                raise ValueError("The agent exceeded its tool-use limit")
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:500] or "The model endpoint returned an error"
        raise HTTPException(status_code=502, detail=f"LLM request failed: {detail}") from exc
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=f"Could not get a valid LLM response: {exc}") from exc

    answer, feedback = _parse_coach_response(raw_content)
    if agent_actions:
        feedback["agent_actions"] = list(dict.fromkeys(agent_actions))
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
        "Format responses as clean Markdown with short paragraphs, useful headings or bullets, and fenced code "
        "blocks for code examples. Avoid unnecessary walls of text. "
        "Use the conversation history and persistent profile to adapt coaching. Do not invent the user's "
        "experience. You are an action-taking interview agent, not only a chatbot. Use the provided tools "
        "when they improve coaching: retrieve session history, inspect the coaching profile, or update the "
        "persistent profile with evidence from the conversation. Do not claim to perform an action unless "
        "you used the relevant tool. Keep tool use bounded and avoid tools that are not useful. "
        "Return only a valid JSON object with these keys: response (string shown to the user), "
        "score (number from 1 to 10 or null), improved_answer (string or empty), topic (short string), "
        "weak_areas (array of short strings), follow_up_question (string or empty). "
        f"Mode: {mode}. {mode_guidance} "
        f"Target role: {context['target_role'] or 'not specified'}. "
        f"Current topic: {topic or 'not specified'}. "
        f"Previously practiced topics: {', '.join(context['topics']) or 'none yet'}. "
        f"Known weak areas: {', '.join(context['weak_areas']) or 'none yet'}."
    )


def _agent_tools() -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "get_coaching_profile",
                "description": "Retrieve the user's persistent target role, practiced topics, and weak areas.",
                "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "update_coaching_profile",
                "description": "Persist evidence-based coaching context learned from the conversation.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "target_role": {
                            "type": "string",
                            "description": "The user's target interview role.",
                            "maxLength": 160,
                        },
                        "topic": {
                            "type": "string",
                            "description": "A topic practiced in this conversation.",
                            "maxLength": 160,
                        },
                        "weak_areas": {
                            "type": "array",
                            "description": "Concrete areas the user should improve.",
                            "items": {"type": "string", "maxLength": 160},
                            "maxItems": 10,
                        },
                    },
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "retrieve_session_history",
                "description": "Retrieve recent messages from the current interview practice session.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "limit": {
                            "type": "integer",
                            "description": "Maximum number of recent messages to retrieve.",
                            "minimum": 1,
                            "maximum": 50,
                            "default": 20,
                        }
                    },
                    "additionalProperties": False,
                },
            },
        },
    ]


def _execute_agent_tool(
    session_id: int,
    name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    if name == "get_coaching_profile":
        return database.get_context()

    if name == "update_coaching_profile":
        target_role = arguments.get("target_role")
        topic = arguments.get("topic")
        weak_areas = arguments.get("weak_areas")
        normalized_weak_areas = (
            [str(item).strip() for item in weak_areas if str(item).strip()][:10]
            if isinstance(weak_areas, list)
            else None
        )
        database.update_context(
            target_role=target_role if isinstance(target_role, str) else None,
            topic=topic if isinstance(topic, str) else None,
            weak_areas=normalized_weak_areas,
        )
        return {"updated": True, "context": database.get_context()}

    if name == "retrieve_session_history":
        limit = arguments.get("limit", 20)
        if not isinstance(limit, int) or isinstance(limit, bool):
            limit = 20
        limit = max(1, min(limit, 50))
        return {"messages": database.get_recent_messages(session_id, limit)}

    return {"error": f"Unknown tool: {name}"}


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
