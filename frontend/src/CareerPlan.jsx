import React, { useEffect, useState } from "react";
import { ArrowUpRight, Check, RefreshCw, Sparkles } from "lucide-react";

const durations = [7, 15, 30, 60, 90];
const tabs = [
  ["analysis", "Skill analysis"],
  ["courses", "Courses"],
  ["roadmap", "Roadmap"],
];

function CareerPlan({ api, profile, onError }) {
  const [activeTab, setActiveTab] = useState("analysis");
  const [analysis, setAnalysis] = useState(null);
  const [recommendations, setRecommendations] = useState(null);
  const [roadmap, setRoadmap] = useState(null);
  const [currentSkills, setCurrentSkills] = useState("");
  const [resumeText, setResumeText] = useState("");
  const [jobDescription, setJobDescription] = useState("");
  const [durationDays, setDurationDays] = useState(30);
  const [availableHours, setAvailableHours] = useState(5);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [busyMilestone, setBusyMilestone] = useState(null);

  useEffect(() => {
    let active = true;
    async function loadSavedPlans() {
      setLoading(true);
      try {
        const [savedAnalysis, savedCourses, savedRoadmap] = await Promise.all([
          api("/api/career-plan/analysis/latest"),
          api("/api/career-plan/courses/latest"),
          api("/api/career-plan/roadmap/latest"),
        ]);
        if (active) {
          setAnalysis(savedAnalysis);
          setRecommendations(savedCourses);
          setRoadmap(savedRoadmap);
          setCurrentSkills(savedAnalysis?.analysis_input?.current_skills || "");
          setResumeText(savedAnalysis?.analysis_input?.resume_text || "");
          setJobDescription(savedAnalysis?.analysis_input?.job_description || "");
        }
      } catch (reason) {
        if (active) onError(reason.message);
      } finally {
        if (active) setLoading(false);
      }
    }
    loadSavedPlans();
    return () => { active = false; };
  }, [api, onError]);

  async function submitAnalysis(event) {
    event.preventDefault();
    setBusy("analysis");
    onError("");
    try {
      const result = await api("/api/career-plan/analysis", {
        method: "POST",
        body: JSON.stringify({
          current_skills: currentSkills,
          resume_text: resumeText,
          job_description: jobDescription,
        }),
      });
      setAnalysis(result);
      setRecommendations(null);
      setRoadmap(null);
    } catch (reason) {
      onError(reason.message);
    } finally {
      setBusy("");
    }
  }

  async function findCourses() {
    setBusy("courses");
    onError("");
    try {
      setRecommendations(await api("/api/career-plan/courses", { method: "POST" }));
    } catch (reason) {
      onError(reason.message);
    } finally {
      setBusy("");
    }
  }

  async function createRoadmap(event) {
    event.preventDefault();
    setBusy("roadmap");
    onError("");
    try {
      setRoadmap(await api("/api/career-plan/roadmap", {
        method: "POST",
        body: JSON.stringify({
          duration_days: durationDays,
          available_hours_per_week: Number(availableHours),
        }),
      }));
    } catch (reason) {
      onError(reason.message);
    } finally {
      setBusy("");
    }
  }

  async function toggleMilestone(milestone, completed) {
    setBusyMilestone(milestone.id);
    onError("");
    try {
      setRoadmap(await api(`/api/career-plan/roadmap/milestones/${milestone.id}`, {
        method: "PATCH",
        body: JSON.stringify({ completed }),
      }));
    } catch (reason) {
      onError(reason.message);
    } finally {
      setBusyMilestone(null);
    }
  }

  if (loading) {
    return <div className="career-loading" role="status"><span className="career-spinner" />Loading your career plan…</div>;
  }

  return (
    <div className="career-page">
      <header className="career-heading">
        <div className="career-mark"><Sparkles size={18} /></div>
        <div>
          <p className="eyebrow">YOUR NEXT CAREER MOVE</p>
          <h1>Career plan</h1>
          <p>Connect your skills to a target role, then turn the gaps into a weekly plan.</p>
        </div>
      </header>

      <nav className="career-tabs" aria-label="Career plan sections">
        {tabs.map(([id, label]) => (
          <button key={id} className={activeTab === id ? "selected" : ""} onClick={() => { setActiveTab(id); onError(""); }}>
            {label}
          </button>
        ))}
      </nav>

      {activeTab === "analysis" && (
        <section className="career-section">
          <div className="career-section-heading">
            <div><h2>Skill-gap analysis</h2><p>Compare your experience with the job description.</p></div>
            {profile.target_role && <span className="career-role">{profile.target_role}</span>}
          </div>
          <form className="career-form" onSubmit={submitAnalysis}>
            <label>
              Current skills
              <textarea rows="3" maxLength="20000" value={currentSkills} onChange={(event) => setCurrentSkills(event.target.value)} placeholder="Type or paste your skills, e.g. Python, REST APIs, PostgreSQL…" />
            </label>
            <div className="form-divider"><span>OR PASTE RESUME TEXT</span></div>
            <label>
              Resume text
              <textarea rows="4" maxLength="40000" value={resumeText} onChange={(event) => setResumeText(event.target.value)} placeholder="Paste relevant resume text. It will be used to identify evidence for required skills." />
            </label>
            <label>
              Job description <span className="required-field">Required</span>
              <textarea rows="5" maxLength="40000" required value={jobDescription} onChange={(event) => setJobDescription(event.target.value)} placeholder="Paste the job description you are targeting…" />
            </label>
            <button id="career-analysis-submit" className="career-primary" type="submit" disabled={busy === "analysis" || (!currentSkills.trim() && !resumeText.trim()) || !jobDescription.trim()}>
              {busy === "analysis" ? <><span className="career-spinner" /> Analyzing…</> : <><Sparkles size={14} /> {analysis?.is_current === false ? "Update analysis" : analysis ? "Refresh analysis" : "Analyze skills"}</>}
            </button>
            <p className="career-privacy-note">The supplied resume and job description are sent to your configured AI provider for analysis and saved with this browser's career plan.</p>
          </form>
          {analysis && (
            <>
              {analysis.is_current === false && <StaleNotice onRefresh={submitAnalysis}>New interview feedback is available. Update this analysis to include it.</StaleNotice>}
              <AnalysisResult data={analysis} />
            </>
          )}
        </section>
      )}

      {activeTab === "courses" && (
        <section className="career-section">
          <div className="career-section-heading">
            <div><h2>Course recommendations</h2><p>Matched only from the editable <code>backend/courses.json</code> catalog.</p></div>
            <button className="career-secondary" disabled={!analysis || busy === "courses"} onClick={findCourses}>
              <RefreshCw size={13} /> {busy === "courses" ? "Matching…" : recommendations ? "Refresh matches" : "Find courses"}
            </button>
          </div>
          {!analysis ? <EmptyState>Run a skill-gap analysis before matching courses.</EmptyState> : !recommendations ? (
            <EmptyState>Select “Find courses” to match each gap against the catalog.</EmptyState>
          ) : (
            <>
              {(analysis.is_current === false || recommendations.is_current === false) && (
                <StaleNotice onRefresh={() => setActiveTab("analysis")}>Interview evidence has changed. Update the analysis before refreshing course matches.</StaleNotice>
              )}
              <p className="career-result-note">{recommendations.message}</p>
              <div className="gap-course-list">
                {recommendations.recommendations.map((item) => (
                  <section className="gap-course" key={item.skill}>
                    <div className="gap-course-heading"><div><span className="career-label">SKILL GAP</span><h3>{item.skill}</h3></div><Priority value={item.priority} /></div>
                    {!item.courses.length ? <p className="no-course-match">No catalog course matches this gap.</p> : (
                      <div className="course-cards">
                        {item.courses.map((course) => <CourseCard course={course} key={course.id} />)}
                      </div>
                    )}
                  </section>
                ))}
              </div>
            </>
          )}
        </section>
      )}

      {activeTab === "roadmap" && (
        <section className="career-section">
          <div className="career-section-heading"><div><h2>Learning roadmap</h2><p>Prerequisites first, with a weekly workload that fits your schedule.</p></div></div>
          <form className="roadmap-form" onSubmit={createRoadmap}>
            <label>Duration
              <select value={durationDays} onChange={(event) => setDurationDays(Number(event.target.value))}>
                {durations.map((days) => <option key={days} value={days}>{days} days</option>)}
              </select>
            </label>
            <label>Available hours per week
              <input type="number" min="0.5" max="80" step="0.5" required value={availableHours} onChange={(event) => setAvailableHours(event.target.value)} />
            </label>
            <button className="career-primary" type="submit" disabled={!analysis || busy === "roadmap"}>
              {busy === "roadmap" ? <><span className="career-spinner" /> Building…</> : <><Sparkles size={14} /> {roadmap ? "Regenerate roadmap" : "Build roadmap"}</>}
            </button>
          </form>
          {!analysis ? <EmptyState>Run a skill-gap analysis before creating a roadmap.</EmptyState> : roadmap ? (
            <>
              {(analysis.is_current === false || roadmap.is_current === false) && (
                <StaleNotice onRefresh={() => setActiveTab("analysis")}>Interview evidence has changed. Update the analysis before regenerating this roadmap.</StaleNotice>
              )}
              <RoadmapView data={roadmap} busyMilestone={busyMilestone} onToggle={toggleMilestone} />
            </>
          ) : <EmptyState>Choose your duration and weekly study hours to create a roadmap.</EmptyState>}
        </section>
      )}
    </div>
  );
}

function AnalysisResult({ data }) {
  return (
    <div className="analysis-result">
      <section className="match-score-card">
        <div className="match-score-ring"><strong>{data.match_score}<small>%</small></strong></div>
        <div><span className="career-label">CALCULATED SKILL MATCH</span><h3>{data.target_role}</h3><p>{data.summary}</p><small>{data.match_score_method}</small></div>
      </section>
      <div className="skill-result-columns">
        <SkillList title="Matched skills" skills={data.matched_skills} matched />
        <SkillList title="Missing skills" skills={data.missing_skills} />
      </div>
      <p className="career-estimate-note">Skill proficiency values are AI estimates grounded in the supplied evidence; a missing skill means no supporting evidence was found, not proof you lack that skill. The overall match percentage is calculated in Python from unique required skills.</p>
    </div>
  );
}

function SkillList({ title, skills, matched = false }) {
  return (
    <section className="skill-result-card">
      <h3>{title}<span>{skills.length}</span></h3>
      {!skills.length ? <p className="skill-empty">None identified.</p> : skills.map((skill) => (
        <article className="skill-finding" key={skill.skill}>
          <div className="skill-finding-heading"><strong>{skill.skill}</strong><Priority value={skill.priority} /></div>
          <div className="proficiency-line"><span>{matched ? "Estimated proficiency" : "Documented proficiency estimate"}</span><b>{skill.proficiency_score}/100</b></div>
          <p>{skill.evidence}</p>
        </article>
      ))}
    </section>
  );
}

function Priority({ value }) {
  return <span className={`priority-tag priority-${value}`}>{value} priority</span>;
}

function CourseCard({ course }) {
  return (
    <article className="career-course-card">
      <div className="career-course-top"><span>{course.provider}</span><span className="course-cost">{course.cost}</span></div>
      <h4>{course.title}</h4>
      <p>{course.level} · {course.hours == null ? "Hours not listed" : `${course.hours} hours`}</p>
      <a href={course.link} target="_blank" rel="noopener noreferrer">Open verified course <ArrowUpRight size={13} /></a>
    </article>
  );
}

function RoadmapView({ data, busyMilestone, onToggle }) {
  return (
    <div className="career-roadmap">
      <header className="roadmap-summary">
        <div><span className="career-label">{data.duration_days}-DAY PLAN · {data.available_hours_per_week} HOURS/WEEK</span><h3>{data.title}</h3></div>
        <strong>{data.progress_percentage}%<small> complete</small></strong>
        <div className="roadmap-progress-track"><span style={{ width: `${data.progress_percentage}%` }} /></div>
      </header>
      <div className="career-timeline">
        {data.milestones.map((milestone) => (
          <article className={`roadmap-phase ${milestone.completed ? "completed" : ""}`} key={milestone.id}>
            <div className="phase-marker">{milestone.completed ? <Check size={13} /> : `W${milestone.week}`}</div>
            <div className="phase-card">
              <header className="phase-heading">
                <div><span className="career-label">WEEK {milestone.week} · {milestone.hours} HOURS</span><h4>{milestone.topic}</h4></div>
                <label className="milestone-toggle"><input type="checkbox" checked={milestone.completed} disabled={busyMilestone === milestone.id} onChange={(event) => onToggle(milestone, event.target.checked)} /><span>Complete</span></label>
              </header>
              <div className="phase-skill-tags">{milestone.focus_skills.map((skill) => <span key={skill}>{skill}</span>)}</div>
              <div className="phase-detail-grid">
                <div><h5>Learning objectives</h5><ul>{milestone.objectives.map((item) => <li key={item}>{item}</li>)}</ul></div>
                <div><h5>Practice task</h5><p>{milestone.practice_task}</p></div>
                <div><h5>Mini-project</h5><p>{milestone.mini_project}</p></div>
                <div><h5>Interview questions</h5><ul>{milestone.interview_questions.map((item) => <li key={item}>{item}</li>)}</ul></div>
              </div>
              {milestone.resources.length > 0 && <div className="phase-resources"><h5>Catalog resources</h5>{milestone.resources.map((course) => <CourseCard course={course} key={course.id} />)}</div>}
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}

function EmptyState({ children }) {
  return <div className="career-empty"><Sparkles size={17} /><p>{children}</p></div>;
}

function StaleNotice({ children, onRefresh }) {
  return (
    <div className="career-stale-notice" role="status">
      <span>{children}</span>
      {onRefresh && <button type="button" onClick={onRefresh}>Update analysis</button>}
    </div>
  );
}

export default CareerPlan;
