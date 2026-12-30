import React, { useCallback, useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import {
  ArrowDownToLine,
  ArrowUp,
  BookOpen,
  BriefcaseBusiness,
  Check,
  ChevronDown,
  Clock3,
  MessageSquare,
  Plus,
  RotateCcw,
  Sparkles,
  Target,
  Trash2,
  X,
} from "lucide-react";
import remarkGfm from "remark-gfm";
import CareerPlan from "./CareerPlan.jsx";

const API_BASE = (
  import.meta.env.VITE_API_BASE_URL ||
  (import.meta.env.DEV ? "http://localhost:8000" : "")
).replace(/\/+$/, "");

const BROWSER_TOKEN_KEY = "practice-room-browser-token-v1";

function getBrowserToken() {
  let token = localStorage.getItem(BROWSER_TOKEN_KEY);

  if (!token || !/^[0-9a-f]{64}$/.test(token)) {
    const bytes = new Uint8Array(32);

    window.crypto.getRandomValues(bytes);

    token = Array.from(bytes, (byte) =>
      byte.toString(16).padStart(2, "0")
    ).join("");

    localStorage.setItem(BROWSER_TOKEN_KEY, token);
  }

  return token;
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers);

  headers.set("Content-Type", "application/json");
  headers.set("Authorization", `Bearer ${getBrowserToken()}`);

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: "omit",
    cache: "no-store",
  });

  if (!response.ok) {
    const body = await response.json().catch(() => ({}));

    throw new Error(
      body.detail || `Request failed (${response.status})`
    );
  }

  return response.status === 204 ? null : response.json();
}

function formatTime(value) {
  return new Date(value).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function App() {
  const [sessions, setSessions] = useState([]);
  const [session, setSession] = useState(null);
  const [profile, setProfile] = useState({ target_role: "", topics: [], weak_areas: [] });
  const [roleDraft, setRoleDraft] = useState("");
  const [topic, setTopic] = useState("");
  const [mode, setMode] = useState("interview");
  const [activeView, setActiveView] = useState("chat");
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(false);
  const [savingRole, setSavingRole] = useState(false);
  const [error, setError] = useState("");
  const [showRole, setShowRole] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [deletingSessionId, setDeletingSessionId] = useState(null);
  const endRef = useRef(null);
  const inputRef = useRef(null);
  const initialized = useRef(false);

  const refreshSessions = useCallback(async () => {
    const updatedSessions = await api("/api/sessions");
    setSessions(updatedSessions);
    return updatedSessions;
  }, []);

  const openSession = useCallback(async (id) => {
    const opened = await api(`/api/sessions/${id}`);
    setSession(opened);
  }, []);

  useEffect(() => {
    if (initialized.current) return;
    initialized.current = true;
    async function initialize() {
      try {
        await api("/api/browser-session");
        const [allSessions, savedProfile] = await Promise.all([
          api("/api/sessions"),
          api("/api/profile"),
        ]);
        setSessions(allSessions);
        setProfile(savedProfile);
        setRoleDraft(savedProfile.target_role);
        if (allSessions.length) {
          setSession(await api(`/api/sessions/${allSessions[0].id}`));
        } else {
          const created = await api("/api/sessions", { method: "POST", body: JSON.stringify({}) });
          setSession({ ...created, messages: [] });
          setSessions([created]);
        }
      } catch (reason) {
        setError(reason.message);
      }
    }
    initialize();
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [session?.messages, loading]);

  async function createSession() {
    setError("");
    try {
      setActiveView("chat");
      const created = await api("/api/sessions", {
        method: "POST",
        body: JSON.stringify({}),
      });
      setSession({ ...created, messages: [] });
      await refreshSessions();
      inputRef.current?.focus();
    } catch (reason) {
      setError(reason.message);
    }
  }

  async function deleteSession(item) {
    if (!window.confirm(`Permanently delete "${item.title}" and all its messages? This cannot be undone.`)) {
      return;
    }

    setDeletingSessionId(item.id);
    setError("");
    try {
      await api(`/api/sessions/${item.id}`, { method: "DELETE" });
      const remainingSessions = await refreshSessions();
      if (session?.id === item.id) {
        setSession(null);
        if (remainingSessions.length) {
          await openSession(remainingSessions[0].id);
        } else {
          const created = await api("/api/sessions", {
            method: "POST",
            body: JSON.stringify({}),
          });
          setSession({ ...created, messages: [] });
          await refreshSessions();
        }
      }
    } catch (reason) {
      setError(reason.message);
    } finally {
      setDeletingSessionId(null);
    }
  }

  async function saveRole() {
    setSavingRole(true);
    setError("");
    try {
      const result = await api("/api/profile", {
        method: "PUT",
        body: JSON.stringify({ target_role: roleDraft }),
      });
      setProfile((current) => ({ ...current, target_role: result.target_role }));
      setRoleDraft(result.target_role);
      setShowRole(false);
    } catch (reason) {
      setError(reason.message);
    } finally {
      setSavingRole(false);
    }
  }

  async function sendMessage(event) {
    event?.preventDefault();
    const content = draft.trim();
    if (!content || !session || loading) return;
    setDraft("");
    setError("");
    setLoading(true);
    const optimistic = {
      id: `pending-${Date.now()}`,
      role: "user",
      content,
      created_at: new Date().toISOString(),
    };
    setSession((current) => ({ ...current, messages: [...current.messages, optimistic] }));
    try {
      const result = await api(`/api/sessions/${session.id}/messages`, {
        method: "POST",
        body: JSON.stringify({
          content,
          mode,
          topic,
          target_role: profile.target_role,
        }),
      });
      const refreshedSession = await api(`/api/sessions/${session.id}`);
      setSession(refreshedSession);
      setProfile(result.context);
      const updatedSessions = await refreshSessions();
      const updatedSession = updatedSessions.find((item) => item.id === session.id);
      if (updatedSession) {
        setSession((current) => ({ ...current, title: updatedSession.title }));
      }
    } catch (reason) {
      setSession((current) => ({
        ...current,
        messages: current.messages.filter((message) => message.id !== optimistic.id),
      }));
      setDraft(content);
      setError(reason.message);
    } finally {
      setLoading(false);
    }
  }

  async function downloadTranscript() {
    setError("");
    try {
      const transcript = await api("/api/transcript");
      if (!transcript.length) {
        setError("There are no messages to export yet.");
        return;
      }
      const text = transcript
        .map((message) => {
          const role = message.role === "user" ? "YOU" : "COACH";
          const time = new Date(message.created_at).toLocaleString();
          const lines = [`[${time}] ${role} — ${message.session_title}`, message.content];
          if (message.feedback) {
            if (message.feedback.score != null) lines.push(`Score: ${message.feedback.score}/10`);
            if (message.feedback.improved_answer) {
              lines.push(`Improved answer:\n${message.feedback.improved_answer}`);
            }
          }
          return lines.join("\n");
        })
        .join("\n\n----------------------------------------\n\n");
      const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `interview-coach-transcript-${new Date().toISOString().slice(0, 10)}.txt`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (reason) {
      setError(reason.message);
    }
  }

  async function resetMemory() {
    if (!window.confirm("Reset all sessions, chat history, target role, and coaching memory? This cannot be undone.")) {
      return;
    }
    setResetting(true);
    setError("");
    try {
      await api("/api/memory", { method: "DELETE" });
      setActiveView("chat");
      setProfile({ target_role: "", topics: [], weak_areas: [] });
      setRoleDraft("");
      setTopic("");
      setSessions([]);
      const created = await api("/api/sessions", { method: "POST", body: JSON.stringify({}) });
      setSession({ ...created, messages: [] });
      setSessions([created]);
    } catch (reason) {
      setError(reason.message);
    } finally {
      setResetting(false);
    }
  }

  const messages = session?.messages || [];

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><Sparkles size={18} /></div>
          <div><strong>practice<span>room</span></strong><small>AI INTERVIEW COACH</small></div>
        </div>

        <button className="new-session" onClick={createSession}><Plus size={16} /> New session</button>

        <nav className="feature-nav" aria-label="Application views">
          <button
            className={activeView === "chat" ? "active" : ""}
            onClick={() => { setActiveView("chat"); setError(""); }}
          >
            <MessageSquare size={15} /><span>Interview coach</span>
          </button>
          <button
            className={activeView === "career" ? "active" : ""}
            onClick={() => { setActiveView("career"); setError(""); }}
          >
            <BriefcaseBusiness size={15} /><span>Career plan</span>
          </button>
        </nav>

        <section className="side-section">
          <div className="section-label"><span>YOUR SESSIONS</span><span className="count">{sessions.length}</span></div>
          <div className="session-list">
            {sessions.map((item) => (
              <div className="session-row" key={item.id}>
                <button
                  className={`session-item ${session?.id === item.id ? "active" : ""}`}
                  onClick={() => openSession(item.id).catch((reason) => setError(reason.message))}
                >
                  <MessageSquare size={15} />
                  <span className="session-copy">
                    <span className="session-title">{item.title}</span>
                    <span className="session-meta">{item.message_count || 0} messages</span>
                  </span>
                </button>
                <button
                  className="delete-session"
                  type="button"
                  title={`Delete ${item.title}`}
                  aria-label={`Permanently delete ${item.title}`}
                  disabled={deletingSessionId === item.id || (loading && session?.id === item.id)}
                  onClick={() => deleteSession(item)}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            ))}
            {!sessions.length && <p className="empty-sidebar">Your practice history will show up here.</p>}
          </div>
        </section>

        <section className="side-section topics-section">
          <div className="section-label"><span>PRACTICE TOPICS</span><BookOpen size={14} /></div>
          <div className="topic-list">
            {profile.topics?.length ? profile.topics.slice(-8).reverse().map((item) => (
              <button className="topic-chip" key={item} onClick={() => setTopic(item)}>{item}</button>
            )) : <p className="empty-sidebar">Topics you practice are remembered here.</p>}
          </div>
        </section>

        <div className="sidebar-bottom">
          <div className="memory-note"><div className="memory-icon"><Clock3 size={15} /></div><div><strong>Memory is on</strong><span>Your progress is saved locally.</span></div></div>
          <button className="reset-button" disabled={resetting} onClick={resetMemory}>
            <RotateCcw size={14} /> {resetting ? "Resetting…" : "Reset memory"}
          </button>
          <div className="local-note"><span className="online-dot" /> PRIVATE LOCAL STORAGE</div>
        </div>
      </aside>

      <main className="main-panel">
        <header className="topbar">
          <div className="breadcrumb"><span>COACHING SPACE</span><span className="slash">/</span><strong>{activeView === "career" ? "Career plan" : session?.title || "Loading session"}</strong></div>
          <div className="top-actions">
            <button className="export-button" onClick={downloadTranscript}><ArrowDownToLine size={15} /><span>Download transcript</span></button>
            <div className="role-wrapper">
              <button className={`role-button ${profile.target_role ? "has-role" : ""}`} onClick={() => setShowRole((shown) => !shown)}>
                <BriefcaseBusiness size={15} /><span>{profile.target_role || "Set target role"}</span><ChevronDown size={14} />
              </button>
              {showRole && (
                <form className="role-popover" onSubmit={(event) => { event.preventDefault(); saveRole(); }}>
                  <label htmlFor="target-role">Your target role</label>
                  <input id="target-role" autoFocus maxLength="160" placeholder="e.g. Senior frontend engineer" value={roleDraft} onChange={(event) => setRoleDraft(event.target.value)} />
                  <div className="popover-actions"><button type="button" className="icon-button" onClick={() => setShowRole(false)}><X size={15} /></button><button type="submit" className="save-role" disabled={savingRole}>{savingRole ? "Saving…" : <><Check size={14} /> Save</>}</button></div>
                </form>
              )}
            </div>
          </div>
        </header>

        {activeView === "career" && error && (
          <div className="error-banner global-error" role="alert">
            <span>{error}</span><button onClick={() => setError("")} aria-label="Dismiss error"><X size={15} /></button>
          </div>
        )}

        {activeView === "career" ? (
          <section className="conversation career-scroll">
            <CareerPlan api={api} profile={profile} onError={setError} />
          </section>
        ) : <section className="conversation">
          {!messages.length ? (
            <div className="welcome">
              <div className="welcome-icon"><Sparkles size={20} /></div>
              <p className="eyebrow">YOUR NEXT OPPORTUNITY STARTS HERE</p>
              <h1>Get interview-ready.<br /><span>One answer at a time.</span></h1>
              <p className="welcome-copy">Learn a concept, practice a response, and get honest feedback that helps you improve.</p>
              <div className="starter-grid">
                <button onClick={() => { setMode("interview"); setDraft("Ask me a technical interview question about system design."); inputRef.current?.focus(); }}><Target size={17} /><span><strong>Technical interview</strong><small>Practice a realistic question</small></span><ArrowUp size={15} /></button>
                <button onClick={() => { setMode("interview"); setDraft("Help me practice a behavioral interview question using the STAR method."); inputRef.current?.focus(); }}><MessageSquare size={17} /><span><strong>Behavioral practice</strong><small>Shape a compelling story</small></span><ArrowUp size={15} /></button>
                <button onClick={() => { setMode("learn"); setDraft("Teach me the key concepts I should know for my next interview."); inputRef.current?.focus(); }}><BookOpen size={17} /><span><strong>Learn a concept</strong><small>Understand it, then explain it</small></span><ArrowUp size={15} /></button>
              </div>
            </div>
          ) : (
            <div className="message-list">
              {messages.map((message) => <ChatMessage key={message.id} message={message} />)}
              {loading && <div className="thinking"><span /><span /><span /> <small>Coach is thinking</small></div>}
              <div ref={endRef} />
            </div>
          )}
        </section>
        }

        {activeView === "chat" && <footer className="composer-wrap">
          {error && <div className="error-banner" role="alert"><span>{error}</span><button onClick={() => setError("")} aria-label="Dismiss error"><X size={15} /></button></div>}
          <div className="composer-meta">
            <div className="mode-toggle" aria-label="Coaching mode">
              <button className={mode === "interview" ? "selected" : ""} onClick={() => setMode("interview")}><Target size={13} /> Interview</button>
              <button className={mode === "learn" ? "selected" : ""} onClick={() => setMode("learn")}><BookOpen size={13} /> Learn</button>
            </div>
            <label className="topic-field"><span>TOPIC</span><input value={topic} onChange={(event) => setTopic(event.target.value)} placeholder="Optional" maxLength="160" /></label>
          </div>
          <form className="composer" onSubmit={sendMessage}>
            <textarea
              ref={inputRef}
              rows={2}
              maxLength={12000}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); sendMessage(); } }}
              placeholder={mode === "learn" ? "What would you like to learn?" : "Answer the question or tell your coach what to practice…"}
              aria-label="Message your interview coach"
            />
            <button className="send-button" type="submit" disabled={!draft.trim() || loading || !session} aria-label="Send message">
              <ArrowUp size={18} />
            </button>
          </form>
          <div className="composer-hint">Press <kbd>Enter</kbd> to send <span>·</span> <kbd>Shift + Enter</kbd> for a new line</div>
        </footer>}
      </main>
    </div>
  );
}

function ChatMessage({ message }) {
  const isUser = message.role === "user";
  const feedback = message.feedback;
  return (
    <article className={`chat-message ${isUser ? "user-message" : "coach-message"}`}>
      <div className={`avatar ${isUser ? "user-avatar" : "coach-avatar"}`}>{isUser ? "Y" : <Sparkles size={16} />}</div>
      <div className="message-body">
        <div className="message-heading"><strong>{isUser ? "You" : "Coach"}</strong><time>{formatTime(message.created_at)}</time>{feedback?.score != null && <span className="score-pill">{feedback.score}/10</span>}</div>
        <div className={`message-content ${isUser ? "plain-message" : "markdown-message"}`}>
          {isUser ? (
            message.content
          ) : (
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
          )}
        </div>
        {!isUser && feedback?.agent_actions?.length > 0 && (
          <div className="weak-spots">
            <span>AGENT ACTIONS</span>
            {feedback.agent_actions.map((action) => <span className="weak-tag" key={action}>{action.replaceAll("_", " ")}</span>)}
          </div>
        )}
        {feedback?.improved_answer && <div className="feedback-card"><div className="feedback-heading"><Sparkles size={14} /> STRONGER ANSWER</div><p>{feedback.improved_answer}</p></div>}
        {feedback?.weak_areas?.length > 0 && <div className="weak-spots"><span>FOCUS NEXT</span>{feedback.weak_areas.map((area) => <span className="weak-tag" key={area}>{area}</span>)}</div>}
      </div>
    </article>
  );
}

export default App;
