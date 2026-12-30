import os
import sqlite3
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
TEST_DATABASE = tempfile.TemporaryDirectory()
os.environ["DATABASE_PATH"] = str(Path(TEST_DATABASE.name) / "career-tests.db")

import career_plan
import database
import main


@pytest.fixture
def client():
    with TestClient(main.app) as test_client:
        response = test_client.get("/api/browser-session")
        assert response.json() == {"status": "ready"}
        assert "httponly" in response.headers["set-cookie"].lower()
        yield test_client


def _analysis_output():
    return {
        "summary": "Python evidence is strong; SQL and React are not documented.",
        "required_skills": [
            {"skill": "Python", "priority": "high", "job_evidence": "Required for backend services."},
            {"skill": "SQL", "priority": "medium", "job_evidence": "Used for data queries."},
            {"skill": "React", "priority": "low", "job_evidence": "Used for the UI."},
        ],
        "demonstrated_skills": [
            {
                "skill": "Python",
                "evidence": "Resume lists Python API development.",
                "proficiency_score": 78,
            }
        ],
    }


def _create_analysis(client, monkeypatch):
    async def fake_llm_json(_system_prompt, _user_prompt):
        return _analysis_output()

    monkeypatch.setattr(main, "_request_llm_json", fake_llm_json)
    return client.post(
        "/api/career-plan/analysis",
        json={
            "current_skills": "Python, FastAPI",
            "job_description": "Build backend services using Python, SQL, and React.",
        },
    )


def test_match_score_uses_unique_required_skills():
    score = career_plan.calculate_match_score(
        ["Python", "python", "SQL"], ["Python"]
    )
    assert score == 50


def test_match_score_rejects_an_empty_requirement_set():
    with pytest.raises(ValueError):
        career_plan.calculate_match_score([], [])


def test_course_matching_only_returns_catalog_entries():
    catalog = career_plan.load_course_catalog()
    gap = career_plan.SkillFinding(
        skill="SQL", priority="high", evidence="SQL is required by the job description.",
        proficiency_score=0,
    )
    matches = career_plan.match_courses([gap], catalog)
    assert matches[0].courses
    assert all(course.id in {item.id for item in catalog} for course in matches[0].courses)
    assert all(course.link.scheme == "https" for course in matches[0].courses)


def test_analysis_endpoint_calculates_score_and_persists(client, monkeypatch):
    client.put("/api/profile", json={"target_role": "Backend engineer"})
    response = _create_analysis(client, monkeypatch)
    assert response.status_code == 200
    assert response.json()["match_score"] == 33
    assert response.json()["matched_skills"][0]["proficiency_score"] == 78

    saved = client.get("/api/career-plan/analysis/latest")
    assert saved.status_code == 200
    assert saved.json()["id"] == response.json()["id"]
    assert saved.json()["missing_skills"][0]["skill"] == "SQL"


def test_analysis_requires_skills_or_resume(client):
    response = client.post(
        "/api/career-plan/analysis",
        json={"job_description": "A valid role description."},
    )
    assert response.status_code == 422


def test_model_cannot_supply_the_match_score(client, monkeypatch):
    async def fake_llm_json(_system_prompt, _user_prompt):
        return {**_analysis_output(), "match_score": 100}

    monkeypatch.setattr(main, "_request_llm_json", fake_llm_json)
    response = client.post(
        "/api/career-plan/analysis",
        json={"current_skills": "Python", "job_description": "Python, SQL, React"},
    )
    assert response.status_code == 502
    assert client.get("/api/career-plan/analysis/latest").json() is None


def test_analysis_becomes_stale_after_a_scored_interview(client, monkeypatch):
    client.put("/api/profile", json={"target_role": "Backend engineer"})
    response = _create_analysis(client, monkeypatch)
    assert response.json()["is_current"] is True

    session = client.post("/api/sessions", json={}).json()
    visitor_id = database.get_browser_visitor(
        client.cookies.get(main.SESSION_COOKIE)
    )
    assert visitor_id is not None
    database.add_message(
        visitor_id,
        session["id"],
        "assistant",
        "Evaluation",
        {"score": 8, "weak_areas": ["SQL joins"]},
    )
    saved = client.get("/api/career-plan/analysis/latest")
    assert saved.json()["is_current"] is False


def test_session_profile_and_career_results_are_browser_isolated(client, monkeypatch):
    session = client.post("/api/sessions", json={}).json()
    client.put("/api/profile", json={"target_role": "Backend engineer"})
    assert _create_analysis(client, monkeypatch).status_code == 200

    other_browser = TestClient(main.app)
    other_browser.get("/api/browser-session")
    assert other_browser.get("/api/sessions").json() == []
    assert other_browser.get(f"/api/sessions/{session['id']}").status_code == 404
    assert other_browser.get("/api/profile").json()["target_role"] == ""
    assert other_browser.get("/api/career-plan/analysis/latest").json() is None
    other_browser.close()


def test_course_endpoint_never_invents_a_course(client, monkeypatch):
    assert _create_analysis(client, monkeypatch).status_code == 200
    response = client.post("/api/career-plan/courses")
    assert response.status_code == 200
    data = response.json()
    known_ids = {item.id for item in career_plan.load_course_catalog()}
    for recommendation in data["recommendations"]:
        for course in recommendation["courses"]:
            assert course["id"] in known_ids
            assert course["link"].startswith("https://")


def test_course_endpoint_reports_gaps_with_no_catalog_match(client, monkeypatch):
    async def fake_llm_json(_system_prompt, _user_prompt):
        return {
            "summary": "Go is not documented.",
            "required_skills": [
                {"skill": "Go", "priority": "high", "job_evidence": "Go is required."}
            ],
            "demonstrated_skills": [],
        }

    monkeypatch.setattr(main, "_request_llm_json", fake_llm_json)
    assert client.post(
        "/api/career-plan/analysis",
        json={"current_skills": "Python", "job_description": "Build services with Go."},
    ).status_code == 200
    recommendations = client.post("/api/career-plan/courses")
    assert recommendations.status_code == 200
    assert recommendations.json()["recommendations"][0]["courses"] == []
    assert "No catalog courses" in recommendations.json()["message"]


def test_roadmap_progress_is_persisted_and_owned(client, monkeypatch):
    assert _create_analysis(client, monkeypatch).status_code == 200

    async def fake_roadmap(_system_prompt, _user_prompt):
        return {
            "title": "Backend skill sprint",
            "milestones": [
                {
                    "focus_skills": ["SQL", "React"],
                    "topic": "Data access and UI basics",
                    "objectives": ["Write a parameterized query", "Build a small component"],
                    "practice_task": "Implement a filtered results endpoint and UI.",
                    "mini_project": "Build a searchable role tracker.",
                    "interview_questions": ["How do database indexes help?", "How does React state update?"],
                    "resource_ids": ["sqlbolt", "react_learn"],
                    "hours": 4,
                }
            ],
        }

    monkeypatch.setattr(main, "_request_llm_json", fake_roadmap)
    roadmap = client.post(
        "/api/career-plan/roadmap",
        json={"duration_days": 7, "available_hours_per_week": 5},
    )
    assert roadmap.status_code == 200
    milestone_id = roadmap.json()["milestones"][0]["id"]
    completed = client.patch(
        f"/api/career-plan/roadmap/milestones/{milestone_id}",
        json={"completed": True},
    )
    assert completed.status_code == 200
    assert completed.json()["progress_percentage"] == 100
    assert client.get("/api/career-plan/roadmap/latest").json()["progress_percentage"] == 100

    other_browser = TestClient(main.app)
    other_browser.get("/api/browser-session")
    assert other_browser.patch(
        f"/api/career-plan/roadmap/milestones/{milestone_id}",
        json={"completed": False},
    ).status_code == 404
    other_browser.close()


def test_roadmap_retries_once_after_invalid_model_output(client, monkeypatch):
    assert _create_analysis(client, monkeypatch).status_code == 200
    calls = 0
    roadmap_result = {
        "title": "Backend skill sprint",
        "milestones": [
            {
                "focus_skills": ["SQL", "React"],
                "topic": "Data access and UI basics",
                "objectives": ["Write a query", "Build a component"],
                "practice_task": "Implement a filtered results endpoint.",
                "mini_project": "Build a searchable role tracker.",
                "interview_questions": ["How do database indexes help?"],
                "resource_ids": ["sqlbolt", "react_learn"],
                "hours": 4,
            }
        ],
    }

    async def fake_roadmap(_system_prompt, _user_prompt):
        nonlocal calls
        calls += 1
        if calls == 1:
            return {
                **roadmap_result,
                "milestones": [{**roadmap_result["milestones"][0], "hours": 6}],
            }
        return roadmap_result

    monkeypatch.setattr(main, "_request_llm_json", fake_roadmap)
    response = client.post(
        "/api/career-plan/roadmap",
        json={"duration_days": 7, "available_hours_per_week": 5},
    )

    assert response.status_code == 200
    assert calls == 2
    assert response.json()["milestones"][0]["hours"] == 4


def test_roadmap_prerequisite_must_be_scheduled_first():
    gaps = [
        career_plan.SkillFinding(
            skill="JavaScript", priority="medium", evidence="Not documented.",
            proficiency_score=0,
        ),
        career_plan.SkillFinding(
            skill="React", priority="high", evidence="Not documented.",
            proficiency_score=0,
        ),
    ]
    catalog = career_plan.load_course_catalog()
    reverse_order = career_plan.RoadmapDraft.model_validate(
        {
            "title": "Reverse plan",
            "milestones": [
                {
                    "focus_skills": ["React"],
                    "topic": "React",
                    "objectives": ["Build a component"],
                    "practice_task": "Create a form.",
                    "mini_project": "Create an interactive page.",
                    "interview_questions": ["How does state work?"],
                    "resource_ids": ["react_learn"],
                    "hours": 2,
                },
                {
                    "focus_skills": ["JavaScript"],
                    "topic": "JavaScript",
                    "objectives": ["Use functions"],
                    "practice_task": "Write a small utility.",
                    "mini_project": "Build a parser.",
                    "interview_questions": ["Explain closures."],
                    "resource_ids": ["javascript_guide"],
                    "hours": 2,
                },
                {
                    "focus_skills": ["React"],
                    "topic": "React practice",
                    "objectives": ["Explain component state"],
                    "practice_task": "Refactor a component.",
                    "mini_project": "Add a search view.",
                    "interview_questions": ["How does reconciliation work?"],
                    "resource_ids": ["react_learn"],
                    "hours": 1,
                },
            ],
        }
    )
    with pytest.raises(ValueError, match="prerequisite"):
        career_plan.build_roadmap_milestones(
            reverse_order, gaps, catalog, 15, 5
        )


def test_reset_memory_clears_career_results_and_sessions(client, monkeypatch):
    client.post("/api/sessions", json={})
    assert _create_analysis(client, monkeypatch).status_code == 200
    assert client.delete("/api/memory").status_code == 200
    assert client.get("/api/sessions").json() == []
    assert client.get("/api/career-plan/analysis/latest").json() is None


def test_legacy_rows_remain_unassigned_during_migration(tmp_path, monkeypatch):
    path = tmp_path / "legacy.sqlite"
    with sqlite3.connect(path) as connection:
        connection.executescript(
            """
            CREATE TABLE sessions (
                id INTEGER PRIMARY KEY, title TEXT, created_at TEXT, updated_at TEXT
            );
            INSERT INTO sessions VALUES (1, 'old session', 'now', 'now');
            CREATE TABLE user_context (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                target_role TEXT NOT NULL,
                topics_json TEXT NOT NULL,
                weak_areas_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            INSERT INTO user_context VALUES (1, 'old role', '[]', '[]', 'now');
            """
        )
    monkeypatch.setenv("DATABASE_PATH", str(path))
    database.initialize_database()
    with sqlite3.connect(path) as connection:
        legacy_session = connection.execute(
            "SELECT visitor_id FROM sessions WHERE id = 1"
        ).fetchone()
        legacy_context = connection.execute(
            "SELECT target_role FROM legacy_user_context WHERE id = 1"
        ).fetchone()
    assert legacy_session == ("legacy",)
    assert legacy_context == ("old role",)
