import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

PRIORITY = Literal["high", "medium", "low"]
DURATIONS = Literal[7, 15, 30, 60, 90]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AnalysisRequest(StrictModel):
    current_skills: str = Field(default="", max_length=20000)
    resume_text: str = Field(default="", max_length=40000)
    job_description: str = Field(min_length=1, max_length=40000)

    @model_validator(mode="after")
    def require_skills_source(self) -> "AnalysisRequest":
        if not self.current_skills.strip() and not self.resume_text.strip():
            raise ValueError("Enter current skills or paste resume text.")
        return self


class RequiredSkill(StrictModel):
    skill: str = Field(min_length=1, max_length=120)
    priority: PRIORITY
    job_evidence: str = Field(min_length=1, max_length=500)


class DemonstratedSkill(StrictModel):
    skill: str = Field(min_length=1, max_length=120)
    evidence: str = Field(min_length=1, max_length=500)
    proficiency_score: int = Field(ge=0, le=100)


class AnalysisDraft(StrictModel):
    summary: str = Field(min_length=1, max_length=1000)
    required_skills: list[RequiredSkill] = Field(min_length=1, max_length=40)
    demonstrated_skills: list[DemonstratedSkill] = Field(max_length=40)


class SkillFinding(StrictModel):
    skill: str
    priority: PRIORITY
    evidence: str
    proficiency_score: int = Field(ge=0, le=100)


class AnalysisResult(StrictModel):
    id: int
    target_role: str
    summary: str
    required_skills: list[str]
    matched_skills: list[SkillFinding]
    missing_skills: list[SkillFinding]
    match_score: int = Field(ge=0, le=100)
    match_score_method: str
    analysis_input: AnalysisRequest | None = None
    source_interview_count: int = Field(ge=0, default=0)
    is_current: bool = True
    created_at: str


class Course(StrictModel):
    id: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")
    title: str = Field(min_length=1, max_length=200)
    provider: str = Field(min_length=1, max_length=100)
    level: str = Field(min_length=1, max_length=80)
    hours: float | None = Field(default=None, ge=0, le=10000)
    cost: str = Field(min_length=1, max_length=80)
    link: HttpUrl
    skills: list[str] = Field(min_length=1, max_length=20)
    prerequisites: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("link")
    @classmethod
    def require_https_link(cls, value: HttpUrl) -> HttpUrl:
        if value.scheme != "https":
            raise ValueError("Course links must use HTTPS.")
        return value


class CourseMatch(StrictModel):
    skill: str
    priority: PRIORITY
    courses: list[Course]


class CourseRecommendations(StrictModel):
    id: int
    analysis_id: int
    recommendations: list[CourseMatch]
    message: str
    source_interview_count: int = Field(ge=0)
    is_current: bool
    created_at: str


class RoadmapRequest(StrictModel):
    duration_days: DURATIONS
    available_hours_per_week: float = Field(gt=0, le=80)


class RoadmapDraftMilestone(StrictModel):
    focus_skills: list[str] = Field(min_length=1, max_length=10)
    topic: str = Field(min_length=1, max_length=200)
    objectives: list[str] = Field(min_length=1, max_length=8)
    practice_task: str = Field(min_length=1, max_length=1000)
    mini_project: str = Field(min_length=1, max_length=1000)
    interview_questions: list[str] = Field(min_length=1, max_length=8)
    resource_ids: list[str] = Field(default_factory=list, max_length=8)
    hours: float = Field(gt=0, le=80)


class RoadmapDraft(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    milestones: list[RoadmapDraftMilestone] = Field(min_length=1, max_length=13)


class RoadmapMilestone(StrictModel):
    id: int
    week: int = Field(ge=1, le=13)
    focus_skills: list[str]
    topic: str
    objectives: list[str]
    practice_task: str
    mini_project: str
    interview_questions: list[str]
    resources: list[Course]
    hours: float = Field(gt=0, le=80)
    completed: bool


class RoadmapResult(StrictModel):
    id: int
    analysis_id: int
    duration_days: DURATIONS
    available_hours_per_week: float
    title: str
    progress_percentage: int = Field(ge=0, le=100)
    source_interview_count: int = Field(ge=0)
    is_current: bool
    milestones: list[RoadmapMilestone]
    created_at: str
    updated_at: str


def normalize_skill(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9+#.]+", " ", value.casefold()).split())


def calculate_match_score(required_skills: list[str], matched_skills: list[str]) -> int:
    required = {normalize_skill(skill) for skill in required_skills if normalize_skill(skill)}
    if not required:
        raise ValueError("At least one required skill is needed to calculate a match score.")
    matched = {normalize_skill(skill) for skill in matched_skills}
    return round(100 * len(required.intersection(matched)) / len(required))


def build_analysis_result(
    analysis_id: int,
    target_role: str,
    draft: AnalysisDraft,
    created_at: str,
) -> AnalysisResult:
    required: dict[str, RequiredSkill] = {}
    for skill in draft.required_skills:
        normalized = normalize_skill(skill.skill)
        if not normalized or normalized in required:
            raise ValueError("The model returned empty or duplicate required skills.")
        required[normalized] = skill

    demonstrated: dict[str, DemonstratedSkill] = {}
    for skill in draft.demonstrated_skills:
        normalized = normalize_skill(skill.skill)
        if normalized not in required:
            raise ValueError("The model marked a skill matched that is not in the job requirements.")
        if normalized in demonstrated:
            raise ValueError("The model returned duplicate demonstrated skills.")
        demonstrated[normalized] = skill

    matched = [
        SkillFinding(
            skill=requirement.skill,
            priority=requirement.priority,
            evidence=demonstrated[normalized].evidence,
            proficiency_score=demonstrated[normalized].proficiency_score,
        )
        for normalized, requirement in required.items()
        if normalized in demonstrated
    ]
    missing = [
        SkillFinding(
            skill=requirement.skill,
            priority=requirement.priority,
            evidence=requirement.job_evidence,
            proficiency_score=0,
        )
        for normalized, requirement in required.items()
        if normalized not in demonstrated
    ]
    return AnalysisResult(
        id=analysis_id,
        target_role=target_role,
        summary=draft.summary,
        required_skills=[skill.skill for skill in required.values()],
        matched_skills=matched,
        missing_skills=missing,
        match_score=calculate_match_score(
            list(required), list(demonstrated)
        ),
        match_score_method="Matched unique required skills / all unique required skills × 100",
        created_at=created_at,
    )


def load_course_catalog(path: Path | None = None) -> list[Course]:
    catalog_path = path or Path(__file__).resolve().with_name("courses.json")
    try:
        raw = json.loads(catalog_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not read course catalog at {catalog_path.name}.") from exc
    if not isinstance(raw, list):
        raise ValueError("The course catalog must be a JSON array.")
    courses = [Course.model_validate(item) for item in raw]
    ids = [course.id for course in courses]
    if len(ids) != len(set(ids)):
        raise ValueError("Course IDs in courses.json must be unique.")
    return courses


def match_courses(
    missing_skills: list[SkillFinding], courses: list[Course]
) -> list[CourseMatch]:
    matches = []
    for gap in missing_skills:
        skill_key = normalize_skill(gap.skill)
        selected = [
            course
            for course in courses
            if skill_key in {normalize_skill(tag) for tag in course.skills}
        ]
        matches.append(
            CourseMatch(
                skill=gap.skill,
                priority=gap.priority,
                courses=selected,
            )
        )
    return matches


def build_roadmap_milestones(
    draft: RoadmapDraft,
    missing_skills: list[SkillFinding],
    courses: list[Course],
    duration_days: int,
    available_hours_per_week: float,
) -> list[dict[str, Any]]:
    week_count = (duration_days + 6) // 7
    if len(draft.milestones) != week_count:
        raise ValueError(f"The roadmap must contain exactly {week_count} weekly milestones.")

    gap_by_name = {normalize_skill(skill.skill): skill.skill for skill in missing_skills}
    courses_by_id = {course.id: course for course in courses}
    skill_week: dict[str, int] = {}
    result = []
    total_hours = 0.0
    for week, phase in enumerate(draft.milestones, start=1):
        if phase.hours > available_hours_per_week:
            raise ValueError("A roadmap milestone exceeds the available weekly study hours.")
        focus_skills = []
        for name in phase.focus_skills:
            normalized = normalize_skill(name)
            if normalized not in gap_by_name:
                raise ValueError("A roadmap milestone references a skill outside the current gaps.")
            focus_skills.append(gap_by_name[normalized])
            skill_week.setdefault(normalized, week)
        resources = []
        for resource_id in phase.resource_ids:
            course = courses_by_id.get(resource_id)
            if course is None:
                raise ValueError("A roadmap milestone references a course outside courses.json.")
            resources.append(course.model_dump(mode="json"))
        result.append(
            {
                "focus_skills": focus_skills,
                "topic": phase.topic,
                "objectives": phase.objectives,
                "practice_task": phase.practice_task,
                "mini_project": phase.mini_project,
                "interview_questions": phase.interview_questions,
                "resources": resources,
                "hours": phase.hours,
            }
        )
        total_hours += phase.hours

    if set(skill_week) != set(gap_by_name):
        raise ValueError("The roadmap must cover every missing skill.")
    if total_hours > week_count * available_hours_per_week:
        raise ValueError("The roadmap exceeds the total available study hours.")

    for week, phase in enumerate(draft.milestones, start=1):
        focus = {normalize_skill(skill) for skill in phase.focus_skills}
        for resource_id in phase.resource_ids:
            for prerequisite in courses_by_id[resource_id].prerequisites:
                prerequisite_key = normalize_skill(prerequisite)
                if prerequisite_key in gap_by_name and (
                    skill_week.get(prerequisite_key, week) >= week
                    or prerequisite_key in focus
                ):
                    raise ValueError("A roadmap prerequisite must be scheduled in an earlier week.")
    return result
