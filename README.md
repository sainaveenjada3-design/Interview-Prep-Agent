# Practice Room — AI Interview Coach

A full-stack interview practice app with a React frontend and a FastAPI backend. Practice technical and behavioral interviews, learn concepts, receive scored feedback and improved sample answers, and retain your sessions locally between visits.

## Features

- **Interview and learning modes:** practice interview questions or ask the coach to explain a concept.
- **Actionable feedback:** receive a score, weak areas to focus on, and an improved sample answer.
- **Career plan:** compare skills or resume text with a job description, calculate a skill match, find courses, and create a progress-tracked weekly roadmap.
- **Verified course catalog:** maintain course metadata and HTTPS links in `backend\courses.json`; recommendations never invent course URLs.
- **Persistent memory:** save chat history, target role, practiced topics, and weak areas in a local SQLite database.
- **Transcript export:** download the conversation history as a timestamped `.txt` file, including scores and improved answers.
- **OpenAI-compatible API:** configured for OpenRouter by default; OpenAI, Ollama, and other compatible endpoints can also be used.
- **Browser isolation:** an HttpOnly cookie scopes sessions, coaching profiles, and career plans to the browser that created them.
- **Session controls:** revisit sessions, permanently delete individual sessions, set your target role, and reset stored memory.

## Requirements

- Windows PowerShell
- Python 3.12
- Node.js and npm
- An OpenRouter account and API key (or another OpenAI-compatible chat completions endpoint).

## Project structure

```text
.
├── backend/
│   ├── .env.example
│   ├── ai_provider.py
│   ├── career_database.py
│   ├── career_plan.py
│   ├── coach.py
│   ├── courses.json
│   ├── database.py
│   ├── database_support.py
│   ├── main.py
│   ├── requirements-dev.txt
│   ├── requirements.txt
│   └── tests/
│       └── test_career_plan.py
└── frontend/
    ├── index.html
    ├── package.json
    └── src/
        ├── App.jsx
        ├── CareerPlan.jsx
        ├── main.jsx
        └── styles.css
```

## Setup and run

Open **two PowerShell terminals** in the project root.

### 1. Start the backend

In the first terminal:

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\Activate.ps1
notepad .env
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

Run `Copy-Item .env.example .env` only the first time, when `backend\.env` does not already exist. It creates `.env` from the example template.

The example `.env` is configured for OpenRouter. Replace the placeholder API key with your OpenRouter key, and select a model available to your account:

```dotenv
OPENAI_BASE_URL=https://openrouter.ai/api/v1
OPENAI_API_KEY=your-openrouter-api-key
OPENAI_MODEL=openai/gpt-4o-mini
DATABASE_PATH=./interview_coach.db
CORS_ORIGINS=http://localhost:5173
```

The settings keep the `OPENAI_` names because the backend uses the OpenAI-compatible chat completions format; they work with OpenRouter.

For OpenAI, change the endpoint, key, and model, for example:

```dotenv
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_API_KEY=your-openai-api-key
OPENAI_MODEL=gpt-4o-mini
```

For Ollama, use its OpenAI-compatible endpoint and a model available on your machine, for example:

```dotenv
OPENAI_BASE_URL=http://localhost:11434/v1
OPENAI_API_KEY=
OPENAI_MODEL=your-ollama-model
```

Keep the backend terminal running. The API is available at `http://localhost:8000`; interactive API documentation is at `http://localhost:8000/docs`.

### 2. Start the frontend

In the second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open the local URL printed by Vite, usually `http://localhost:5173`.

### Career plan catalog

Edit `backend\courses.json` to maintain the resources used by course matching and roadmaps. Each entry has an ID, title, provider, level, optional estimated hours, cost, HTTPS link, skill tags, and prerequisite skills. The API validates catalog entries with Pydantic and rejects non-HTTPS URLs. An empty list is valid; gaps with no matching catalog item are reported without substituting invented courses.

Paste either current skills or resume text, along with a job description, in the Career plan view. The resume and job description are sent to the configured OpenAI-compatible provider and retained with the browser's analysis in SQLite. The overall match percentage is calculated in Python from unique required skills; per-skill proficiency values are estimates based on submitted evidence.

### Run tests

From the project root:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q tests
```

## Local data and privacy

The backend creates the SQLite database at `backend\interview_coach.db` by default. Browser identities are random, stored server-side by token hash, and sent in an `HttpOnly` cookie that frontend JavaScript cannot read. Session, profile, transcript, analysis, recommendation, and roadmap queries are scoped to that identity. `CORS_ORIGINS` must contain the exact frontend origin for credentialed cross-origin requests.

Pre-existing sessions and profile rows did not have an owner identifier. During migration they remain unassigned and are not exposed to newly created browsers, preventing one visitor from receiving another visitor's history. They are not deleted. **Reset memory** clears the current browser's sessions, coaching profile, analyses, recommendations, roadmaps, and progress. Chat messages and supplied resume/job-description content are sent to the configured LLM provider.

On Vercel, the existing SQLite configuration uses `/tmp`, which is ephemeral and instance-local. For durable multi-instance deployment, configure a shared persistent database before relying on cross-request persistence.

The Career plan API uses the existing OpenAI-compatible provider and SQLite database. It adds no runtime packages; `pytest` is test-only in `backend\requirements-dev.txt`.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/browser-session` | Create or resume the private browser identity |
| `POST` / `GET` | `/api/career-plan/analysis` and `/api/career-plan/analysis/latest` | Analyze supplied skills/resume and job description; retrieve the latest result |
| `POST` / `GET` | `/api/career-plan/courses` and `/api/career-plan/courses/latest` | Match skill gaps against `courses.json`; retrieve recommendations |
| `POST` / `GET` | `/api/career-plan/roadmap` and `/api/career-plan/roadmap/latest` | Generate/read a 7-, 15-, 30-, 60-, or 90-day plan using available weekly hours |
| `PATCH` | `/api/career-plan/roadmap/milestones/{milestone_id}` | Update a milestone checkbox and recalculate progress |

## Troubleshooting

- **LLM request fails:** check that the backend is running and `OPENAI_BASE_URL`, `OPENAI_MODEL`, and (if required) `OPENAI_API_KEY` are correct.
- **Browser cannot reach the API:** verify `CORS_ORIGINS` includes the frontend's origin, normally `http://localhost:5173`.
- **Frontend cannot start:** run `npm install` from the `frontend` directory.
- **Python command fails:** confirm Python 3.12 is installed and available through the Windows `py` launcher.
