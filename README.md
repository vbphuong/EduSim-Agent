# EduSim-Agent

> **Multi-Agent System Design Interview Simulator & Adaptive Learning Platform** powered by **Hybrid RAG (`pgvector` + FTS + RRF)**, a **Custom FastMCP Server**, **LangGraph**, **QLoRA Fine-tuning (`Qwen2.5-7B-Instruct`)**, **FastAPI**, and **Next.js / React**.

---

## Architecture

1. **Data & ETL (`ingestion/`):** Cleans 108 System Design documents into **2,191 chunks**, extracts **344 diagrams** separately into PostgreSQL `document_images` (preventing base64 vector pollution), and embeds with OpenAI `text-embedding-3-small` (`vector(1536)`).
2. **Custom MCP Server (`mcp_server/`):** Exposes **5 Tools**, **2 Resources**, and **2 Prompts** over `stdio` / `streamable-http`.
3. **Multi-Agent Core (`agents/`):** `LangGraph` `StateGraph` orchestrating `Content Agent`, `Simulator Agent` (with prompt-injection guardrails), `Evaluator Agent`, and `Adaptive Drill Generator`.
4. **QLoRA Fine-tuning (`training/`):** Fine-tuned `Qwen2.5-7B-Instruct` on **1,022 validated synthetic transcripts** (919 train / 103 val) on an RTX 5070 Ti.
5. **Evaluation & Observability (`evaluation/`):** Benchmarked on the unseen **Group 4 Golden Evaluation Set** (`data/golden_eval/`), with optional **Langfuse** tracing.
6. **Full-Stack Web App (`app/` + `frontend/`):**
   - **FastAPI Backend:** Google OAuth2 (`GOOGLE_CLIENT_ID`) + local email/password JWT auth, SSE streaming chat, scenarios, history, drills, and on-demand diagram loading.
   - **Next.js (App Router) + React Frontend:** Public pages (`Home`, `About`, `Contact`, `Login`) and protected studio pages (`Studio`, `History`, `Drills`).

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

## Quick Start (Local Dev)

### 1. Backend (`FastAPI`)
```bash
.venv/bin/uvicorn app.main:app --reload --port 8000
```

### 2. Frontend (`Next.js / React`)
```bash
npm --prefix frontend install
npm --prefix frontend run dev
```
Open `http://localhost:3000`.

### 3. Run Unit Tests (`Pytest`)
```bash
.venv/bin/pytest -v
```

### 4. Docker Compose
```bash
docker compose up --build
```

---

## Documentation
- [edusim_agent_project_blueprint.md](edusim_agent_project_blueprint.md) — Full 6-phase blueprint.
- [documents/README_ERD.md](documents/README_ERD.md) — PostgreSQL + `pgvector` schema & ERD.
- [documents/README_MCP.md](documents/README_MCP.md) — Custom FastMCP Server guide.
- [documents/README_EVALUATION.md](documents/README_EVALUATION.md) — Evaluation concepts & benchmark analysis.
- [training/README.md](training/README.md) — QLoRA fine-tuning guide.
