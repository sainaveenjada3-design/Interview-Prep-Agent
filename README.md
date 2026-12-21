# Practice Room — AI Interview Coach

A full-stack interview practice app with a React frontend and a FastAPI backend. Practice technical and behavioral interviews, learn concepts, receive scored feedback and improved sample answers, and retain your sessions locally between visits.

## Features

- **Interview and learning modes:** practice interview questions or ask the coach to explain a concept.
- **Actionable feedback:** receive a score, weak areas to focus on, and an improved sample answer.
- **Persistent memory:** save chat history, target role, practiced topics, and weak areas in a local SQLite database.
- **Transcript export:** download the conversation history as a timestamped `.txt` file, including scores and improved answers.
- **OpenAI-compatible API:** configured for OpenRouter by default; OpenAI, Ollama, and other compatible endpoints can also be used.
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
│   ├── database.py
│   ├── main.py
│   └── requirements.txt
└── frontend/
    ├── index.html
    ├── package.json
    └── src/
        ├── App.jsx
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

## Local data and privacy

The backend creates the SQLite database at `backend\interview_coach.db` by default. Chat history, the target role, practiced topics, and weak areas are stored there. Use **Reset memory** in the app to delete saved sessions and clear the coaching profile. Chat messages are sent to the configured LLM provider to generate responses.

## Troubleshooting

- **LLM request fails:** check that the backend is running and `OPENAI_BASE_URL`, `OPENAI_MODEL`, and (if required) `OPENAI_API_KEY` are correct.
- **Browser cannot reach the API:** verify `CORS_ORIGINS` includes the frontend's origin, normally `http://localhost:5173`.
- **Frontend cannot start:** run `npm install` from the `frontend` directory.
- **Python command fails:** confirm Python 3.12 is installed and available through the Windows `py` launcher.
