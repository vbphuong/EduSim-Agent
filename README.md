# EduSim-Agent

> **Multi-Agent System Design Interview Simulator & Adaptive Learning Platform** powered by **Hybrid RAG (`pgvector` + FTS + RRF)**, a **Custom FastMCP Server**, **LangGraph**, **QLoRA Fine-tuning (`Qwen2.5-7B-Instruct`)**, **FastAPI**, and **Next.js / React**.

---

## Key Features

- **Flexible Interview Studio:** Modern chat UX inspired by ChatGPT and Gemini — viewport-responsive layout, collapsible Rubric/Score/MCP/RAG side panel, auto-resizing multi-line composer (`Enter` to send, `Shift + Enter` for newline), Markdown rendering (code blocks, inline code, lists, bold), copy action, typing indicator, and smart auto-scroll.
- **Session Persistence & Resume:** Every interview session is stored in PostgreSQL. Click any session in **History** to resume an `in_progress` interview or inspect a `completed` report (`/studio?session_id=<id>`).
- **Hybrid RAG with Clean Diagrams:** 108 System Design documents cleaned into **2,191 chunks** and embedded with OpenAI `text-embedding-3-small` (`vector(1536)`). All **344 diagrams** are stored separately in `document_images` so base64 never pollutes embeddings, and loaded on demand in the Studio UI.
- **Custom FastMCP Server:** Exposes **5 Tools**, **2 Resources**, and **2 Prompts** over `stdio` or `streamable-http` — reusable by LangGraph, MCP Inspector, Claude Desktop, and Cursor.
- **Multi-Agent LangGraph Workflow:** Orchestrates `Content Agent`, `Simulator Agent` (with prompt-injection guardrails), `Evaluator Agent` (strict 1–5 rubric anchors + deterministic weighting), and `Adaptive Drill Generator`.
- **Auth & Learner Profiles:** Supports **Google OAuth2 (Sign in with Google)** with profile avatar fallback (`referrerPolicy="no-referrer"` + initial fallback) and **local email/password JWT** authentication.
- **Adaptive Drills & Benchmarking:** Generates targeted drills from weak topics and includes reproducible RAGAS-style and evaluator benchmark pipelines.

---

## Architecture

```mermaid
flowchart LR
    UI["Next.js / React Studio"] -->|REST + SSE| API["FastAPI Backend"]
    API --> LG["LangGraph Multi-Agent Core"]
    LG --> Content["Content Agent"]
    LG --> Sim["Simulator Agent + Guardrails"]
    LG --> Eval["Evaluator Agent + Drills"]
    Content & Sim & Eval -->|stdio MCP| MCP["EduSim FastMCP Server"]
    MCP --> DB[("PostgreSQL + pgvector")]
    Eval -.->|Optional| QLoRA["QLoRA Qwen2.5-7B Adapter"]
```

---

## Verified Benchmark Results

| Component | Metric | Result |
| :--- | :--- | :--- |
| **Hybrid RAG (`hybrid_rrf`, n=30 golden)** | Hit@5 / MRR | **96.7%** / **0.8861** |
| **RAGAS LLM-as-a-Judge (`hybrid_rrf`)** | Faithfulness / Context Recall | **0.9933** / **0.9867** |
| **Evaluator `gpt-4o-mini` (n=60 unseen)** | Valid JSON / MAE / Pearson r | **100.0%** / **0.5892** / **0.8831** |
| **Evaluator `Qwen2.5-7B` Base (val n=15)** | Valid JSON / MAE | 86.7% / 0.9770 |
| **Evaluator `Qwen2.5-7B` QLoRA v2 (val n=25)** | Valid JSON / MAE | **92.0%** / **0.1330** (**−86.4% error**) |

---

## Project Structure

```text
EduSim-Agent/
├── agents/                 # LangGraph StateGraph, guardrails, MCP client bridge, session store
├── app/                    # FastAPI backend (auth, sessions, SSE streaming, drills, images)
├── artifacts/              # Fine-tuned QLoRA adapter (Qwen2.5-7B-Instruct)
├── data/
│   ├── seeds/              # 18 curated Junior/Mid/Senior System Design scenarios
│   ├── processed/          # Cleaned chunked corpus
│   ├── golden_eval/        # Unseen Group 4 golden evaluation sets
│   └── raw/                # Source System Design documents & case studies
├── db_connection/          # PostgreSQL + pgvector schema (schema.sql)
├── documents/              # Technical docs (ERD, MCP, Evaluation)
├── evaluation/             # Hybrid RAG & evaluator benchmark scripts and reports
├── frontend/               # Next.js 15 (App Router) + React 19 + Tailwind CSS
├── ingestion/              # Data cleaning, classification, chunking, embedding & DB loader
├── mcp_server/             # Custom FastMCP server (tools, resources, prompts)
├── tests/                  # Pytest unit tests
├── training/               # Dataset preparation & QLoRA fine-tuning notebook
├── Dockerfile.backend      # Backend container image
└── docker-compose.yml      # Full-stack local stack (db + backend + frontend)
```

---

## Environment Variables

Create a `.env` file in the project root:

```env
DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/edusim_db
POSTGRES_PASSWORD=postgres
OPENAI_API_KEY=sk-...
JWT_SECRET_KEY=replace-with-a-strong-random-secret
GOOGLE_CLIENT_ID=your-google-oauth-client-id.apps.googleusercontent.com
CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
```

Optional frontend variable (`frontend/.env.local`):

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
```

---

## Quick Start (Local Development)

### 1. Run with Docker Compose (Recommended for clean setup)

```bash
docker compose up --build
```

Services started:
- **PostgreSQL + pgvector (`pg17`):** `localhost:5432`
- **FastAPI Backend:** `http://localhost:8000`
- **Next.js Frontend:** `http://localhost:3000`

### 2. Run Manually

#### Backend (`FastAPI`)
```bash
.venv/bin/uvicorn app.main:app --reload --port 8000
```

#### Frontend (`Next.js / React`)
```bash
npm --prefix frontend install
npm --prefix frontend run dev
```
Open `http://localhost:3000`.

### 3. Run Unit Tests (`Pytest`)

```bash
.venv/bin/pytest -v
```

### 4. Type-check Frontend

```bash
cd frontend && npx tsc --noEmit
```

---

## Custom FastMCP Server

Run standalone over `stdio` (for MCP Inspector, Claude Desktop, or Cursor):

```bash
.venv/bin/python -m mcp_server.server
```

Or over Streamable HTTP:

```bash
.venv/bin/python -m mcp_server.server --transport http --host 127.0.0.1 --port 8000
```

Exposed capabilities:
- **Tools:** `search_knowledge_base`, `get_document_image`, `save_session_evaluation`, `get_weak_topics`, `list_scenarios`
- **Resources:** `learner://profile/{user_id}`, `curriculum://rubric/{scenario_id}`
- **Prompts:** `roleplay_system_prompt`, `evaluator_prompt`

See [mcp_server/claude_desktop_config.example.json](mcp_server/claude_desktop_config.example.json) for desktop client setup.

---

## Backend API Overview

| Group | Endpoints |
| :--- | :--- |
| **Public** | `GET /api/health`, `GET /api/auth/config`, `GET /api/public/stats`, `POST /api/contact` |
| **Auth** | `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/google`, `GET /api/auth/me`, `PATCH /api/auth/me` |
| **Studio** | `GET /api/scenarios`, `POST /api/sessions`, `GET /api/sessions`, `GET /api/sessions/{session_id}` |
| **Chat & Eval** | `POST /api/sessions/{session_id}/message`, `POST /api/sessions/{session_id}/message/stream` (SSE), `POST /api/sessions/{session_id}/evaluate` |
| **Drills & Media** | `GET /api/drills`, `PATCH /api/drills/{drill_id}`, `GET /api/images/{image_id}` |

---

## Web App Routes

| Route | Access | Description |
| :--- | :--- | :--- |
| `/` | Public | Landing page with verified benchmarks and pipeline overview |
| `/about` | Public | System architecture and evaluation summary |
| `/contact` | Public | Contact form backed by `POST /api/contact` |
| `/login` | Public | Google Sign-In and local email/password login or registration |
| `/studio` | Protected | Interactive System Design interview studio (supports `?session_id=<id>`) |
| `/history` | Protected | Past & in-progress sessions — click any card to continue or view report |
| `/drills` | Protected | Adaptive drills generated from weak topics (`pending` / `mastered`) |

---

## Documentation

- [edusim_agent_project_blueprint.md](edusim_agent_project_blueprint.md) — Full 6-phase blueprint.
- [documents/README_ERD.md](documents/README_ERD.md) — PostgreSQL + `pgvector` schema & ERD.
- [documents/README_MCP.md](documents/README_MCP.md) — Custom FastMCP Server guide.
- [documents/README_EVALUATION.md](documents/README_EVALUATION.md) — Evaluation concepts & benchmark analysis.
- [evaluation/reports/PHASE5_BENCHMARK_REPORT.md](evaluation/reports/PHASE5_BENCHMARK_REPORT.md) — Phase 5 benchmark report.
- [training/README.md](training/README.md) — QLoRA fine-tuning guide.
