import json
from typing import Any

import database


def coach_prompt(mode: str, topic: str, context: dict[str, Any]) -> str:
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


def agent_tools() -> list[dict[str, Any]]:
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


def execute_agent_tool(
    visitor_id: str,
    session_id: int,
    name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    if name == "get_coaching_profile":
        return database.get_context(visitor_id)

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
            visitor_id,
            target_role=target_role if isinstance(target_role, str) else None,
            topic=topic if isinstance(topic, str) else None,
            weak_areas=normalized_weak_areas,
        )
        return {"updated": True, "context": database.get_context(visitor_id)}

    if name == "retrieve_session_history":
        limit = arguments.get("limit", 20)
        if not isinstance(limit, int) or isinstance(limit, bool):
            limit = 20
        limit = max(1, min(limit, 50))
        return {"messages": database.get_recent_messages(session_id, visitor_id, limit)}

    return {"error": f"Unknown tool: {name}"}


def parse_coach_response(raw: str) -> tuple[str, dict[str, Any]]:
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
