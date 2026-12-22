# EduSim-Agent: Project Blueprint & Execution Roadmap

> **Tên dự án:** EduSim-Agent — Multi-Agent Simulation & Adaptive Learning Platform with Custom MCP Server  
> **Mục tiêu:** Xây dựng một dự án GenAI / Agentic hoàn chỉnh có chiều sâu kỹ thuật (Data Pipeline, Hybrid RAG, Custom MCP, Multi-Agent, Fine-tuning QLoRA, Evaluation & Observability) để đưa vào CV ứng tuyển các vị trí AI/GenAI Engineer.

---

## 1. Ý tưởng dự án (Project Concept)

Thay vì xây dựng một chatbot hỏi-đáp thông thường, **EduSim-Agent** là nền tảng mô phỏng tình huống học tập tương tác và tạo học liệu thích ứng.

Người dùng cung cấp bộ tài liệu chuyên môn (ví dụ: System Design, Backend Engineering, hoặc quy trình CSKH/IT Helpdesk). Hệ thống sẽ:
1. **Tự động sinh kịch bản mô phỏng** (bối cảnh, nhân vật, mục tiêu) và **bộ tiêu chí chấm điểm (Rubric)** bám sát tài liệu gốc.
2. **Nhập vai (Role-play) tương tác đa lượt** theo thời gian thực với người học, có cơ chế chống "vỡ vai" và ghi nhớ ngữ cảnh.
3. **Chấm điểm & phân tích lỗ hổng kiến thức** bằng một mô hình nhỏ (7B–8B) đã được **fine-tune (QLoRA)** chuyên biệt cho tác vụ đánh giá.
4. **Lưu tiến độ và sinh bài tập bù đắp** dựa trên đúng điểm yếu của người học.
5. Toàn bộ tầng truy xuất kiến thức, hồ sơ người học và mẫu prompt được tách rời và chuẩn hóa thông qua một **Custom MCP (Model Context Protocol) Server** tự xây dựng.

---

## 2. Phạm vi dự án (Project Scope)

### 2.1. Trong phạm vi (In-Scope)
- **Domain tập trung:** Chọn **1 lĩnh vực duy nhất** để đảm bảo dữ liệu sạch và dễ kiểm chứng (khuyến nghị: *Mô phỏng phỏng vấn System Design/Backend* hoặc *Đào tạo xử lý sự cố CSKH/IT Helpdesk*).
- **Data Engineering:** Pipeline ETL làm sạch PDF/Markdown, semantic/recursive chunking, gắn metadata, Hybrid RAG (Vector + BM25 + Cross-Encoder Reranker).
- **Custom MCP Server (`FastMCP`):** Cài đặt đủ 3 thành phần chuẩn MCP:
  - *Tools:* `search_knowledge_base`, `save_session_evaluation`, `get_weak_topics`.
  - *Resources:* `learner://profile/{user_id}`, `curriculum://rubric/{scenario_id}`.
  - *Prompts:* `roleplay_system_prompt`, `evaluator_prompt`.
- **Multi-Agent Orchestration (`LangGraph`):** Kết nối MCP Server với vai trò Client, điều phối 3 Agent (`Content Agent`, `Simulator Agent`, `Evaluator Agent`) kèm State Memory, Human-in-the-loop và Guardrails.
- **Model Fine-tuning:** Tạo Synthetic Dataset và fine-tune QLoRA (`Qwen2.5-7B-Instruct` hoặc `Llama-3.1-8B-Instruct`) trên GPU miễn phí (Colab/Kaggle) cho Evaluator Agent.
- **Evaluation & Observability:** Tích hợp Langfuse (tracing/latency/cost), RAGAS (đánh giá RAG), và DeepEval / LLM-as-a-Judge (benchmark so sánh Base Model vs. Prompted API vs. Fine-tuned Model).
- **Prototype & DevOps:** Backend `FastAPI` (REST + streaming + JWT/Google OAuth2), Frontend `Next.js` (App Router + React.js: landing pages `Home`, `About`, `Contact` + authenticated Simulation Studio, History & Adaptive Drills), Unit Tests (`Pytest`), và đóng gói `Docker Compose`.

### 2.2. Ngoài phạm vi (Out-of-Scope)
- Không làm nền tảng đa lĩnh vực cùng lúc (tránh loãng dữ liệu và khó chấm điểm).
- Không xây dựng hệ thống phân quyền doanh nghiệp phức tạp (RBAC multi-tenant, thanh toán/billing).
- Không huấn luyện mô hình từ đầu (pre-training) hay xử lý âm thanh/video thời gian thực (Voice/Avatar).

### 2.3. Kiến trúc & Tech Stack
| Tầng kiến trúc | Vai trò chính | Công nghệ |
| :--- | :--- | :--- |
| **Data & Knowledge** | Làm sạch dữ liệu, lưu vector + từ khóa + hồ sơ học tập | `PyMuPDF` / `Docling`, `Qdrant` (hoặc `Chroma`), `BM25`, `SQLite` |
| **Custom MCP Server** | Chuẩn hóa giao tiếp dữ liệu, công cụ và prompt | Python `mcp` (`FastMCP`) |
| **Multi-Agent Core** | Điều phối luồng mô phỏng & gọi MCP Tools | `LangGraph`, `langchain-mcp-adapters`, `Pydantic` |
| **Fine-tuning & Eval** | Tinh chỉnh Evaluator Agent & đo lường định lượng | `Unsloth` / `PEFT` / `TRL`, `RAGAS`, `DeepEval`, `Langfuse` |
| **App & Ops** | API streaming, Auth, Landing/Studio UI và đóng gói | `FastAPI`, `Next.js`, `React.js`, `Pytest`, `Docker Compose` |

### 2.4. Cấu trúc thư mục
```text
edusim-agent/
├── data/
│   ├── raw/                  # Nhóm 1: Tài liệu gốc (PDF, Markdown)
│   ├── processed/            # Văn bản sạch + chunks có metadata
│   ├── seeds/                # Nhóm 2: Kịch bản & Rubric mẫu (JSON)
│   ├── synthetic/            # Nhóm 3: Dữ liệu sinh tự động để fine-tune
│   └── golden_eval/          # Nhóm 4: Tập test chuẩn đã kiểm duyệt
├── ingestion/                # ETL pipeline: parse, clean, deduplicate, index
├── mcp_server/               # Custom MCP Server (server, tools, resources, prompts)
├── agents/                   # LangGraph Multi-Agent (state, graph, nodes)
├── training/                 # Script tạo Synthetic Data & notebook Fine-tune QLoRA
├── evaluation/               # Benchmark RAGAS, LLM-as-a-Judge & báo cáo so sánh
├── app/                      # Backend FastAPI + Frontend Streamlit
├── tests/                    # Unit test cho ETL, MCP Tools và Agent Graph
├── docker-compose.yml
└── README.md
```

---

## 3. Chi tiết 4 nhóm dữ liệu (Data Strategy)

> **Lưu ý quan trọng:** Không cần đợi đủ cả 4 nhóm mới bắt đầu code. Chỉ cần chuẩn bị trước **Nhóm 1** và **3–5 mẫu của Nhóm 2** để triển khai từ Tuần 1–3. **Nhóm 3** và **Nhóm 4** sẽ được tạo ở Tuần 4–5 khi hệ thống RAG và schema prompt đã ổn định.

| Nhóm dữ liệu | Mục đích sử dụng | Quy mô đề xuất | Cách thu thập / Xây dựng |
| :--- | :--- | :--- | :--- |
| **Nhóm 1: Domain Knowledge Corpus** | ETL Pipeline, Data Cleaning, Hybrid RAG | 30 – 80 tài liệu (~200–500 trang PDF/Markdown) | Thu thập tài liệu mã nguồn mở sạch về 1 domain (VD: *System Design Primer*, *AWS Well-Architected Framework*, hoặc *GitLab Handbook* / *Stripe Docs*). |
| **Nhóm 2: Seed Scenarios & Rubrics** | Few-shot Prompting, MCP Resources & chuẩn hóa JSON | 10 – 15 kịch bản chuẩn | Tự biên soạn thủ công gồm: bối cảnh, vai trò nhân vật, mục tiêu và thang điểm 1–5 cho từng tiêu chí đánh giá. |
| **Nhóm 3: Synthetic Training Dataset** | Fine-tune QLoRA cho Evaluator Agent | 600 – 1.000 mẫu hội thoại | Dùng LLM mạnh sinh tự động các cuộc hội thoại giả lập ở nhiều mức độ (xuất sắc, trung bình, sai kiến thức, lạc đề) kèm điểm số & giải thích; chạy script validate JSON và lọc mẫu mâu thuẫn. |
| **Nhóm 4: Golden Evaluation Set** | Benchmark cuối cùng (RAGAS, LLM-as-a-Judge) | 50 – 100 mẫu test | Tách biệt hoàn toàn với tập train (không trùng kịch bản), được kiểm duyệt thủ công để làm Ground Truth đánh giá khách quan. |

---

## 4. Lộ trình triển khai 6 phases (Gắn chi tiết vị trí 4 nhóm Data)

### Phase 1: Data Ingestion Pipeline & Hybrid RAG
- **Data sử dụng:** `[Nhóm 1: Domain Knowledge Corpus]` (đưa vào `data/raw/`).
- **Công việc chính:**
  - Viết pipeline đọc PDF/Markdown (`PyMuPDF` / `Docling`), xóa header/footer lặp lại, xử lý bảng biểu và loại bỏ trùng lặp.
  - Thử nghiệm Recursive vs. Semantic Chunking; gắn metadata (`source`, `topic`, `difficulty`) lưu ra `data/processed/`.
  - Nạp vào Vector DB (`Qdrant`/`Chroma`) kết hợp `BM25` và Cross-Encoder Reranker.
  - Khởi tạo SQLite lưu hồ sơ và lịch sử học tập.
- **Đầu ra:** Script ETL chạy qua CLI + module Hybrid Search trả về ngữ cảnh chính xác kèm nguồn trích dẫn.

### Phase 2: Xây dựng Custom MCP Server (`FastMCP`)
- **Data sử dụng:** `[Nhóm 1 đã index]` + `[Nhóm 2: 3–5 mẫu Seed Scenarios & Rubrics ban đầu]` (đưa vào `data/seeds/`).
- **Công việc chính:**
  - Đóng gói Hybrid RAG và SQLite vào `EduSim MCP Server`.
  - Cài đặt đủ 3 thành phần: **Tools**, **Resources** (đọc từ SQLite & `data/seeds/`), và **Prompts**.
  - Kiểm thử độc lập bằng **MCP Inspector** và kết nối thử vào Claude Desktop / Cursor.
- **Đầu ra:** MCP Server hoạt động độc lập, chuẩn hóa, gọi được tool và đọc được resource mượt mà.

### Phase 3: Dựng hệ thống Multi-Agent với LangGraph
- **Data sử dụng:** `[Nhóm 2: Mở rộng đủ 15-20 Seed Scenarios & Rubrics]` làm Few-shot examples.
- **Công việc chính:**
  - Kết nối LangGraph vào `EduSim MCP Server` qua `langchain-mcp-adapters`.
  - Xây dựng `StateGraph` với 3 Agent:
    1. **Content Agent:** Gọi MCP Tool lấy tài liệu -> sinh kịch bản & Rubric chuẩn Pydantic JSON.
    2. **Simulator Agent:** Nạp prompt từ MCP Prompts -> nhập vai đa lượt, có Human-in-the-loop và Guardrails chống prompt injection.
    3. **Evaluator Agent (v1 dùng LLM API):** Chấm điểm theo Rubric -> gọi MCP Tool lưu điểm yếu.
- **Đầu ra:** Luồng mô phỏng khép kín chạy được trên CLI (nhập vai -> chấm điểm -> lưu điểm yếu -> sinh bài tập bù đắp).

### Phase 4: Tạo Synthetic Data & Fine-tuning QLoRA
- **Data tạo mới & sử dụng:** `[Nhóm 3: Synthetic Training Dataset]` (lưu tại `data/synthetic/`).
- **Công việc chính:**
  - Dựa trên tài liệu (Nhóm 1) và cấu trúc chuẩn (Nhóm 2), viết script dùng LLM mạnh sinh 600–1.000 mẫu hội thoại mô phỏng kèm nhãn điểm & nhận xét.
  - Viết bộ lọc dữ liệu: kiểm tra schema JSON bằng Pydantic, loại bỏ mẫu có điểm số mâu thuẫn với nhận xét.
  - Dùng `Unsloth` / `PEFT` trên Colab/Kaggle GPU fine-tune QLoRA cho `Qwen2.5-7B-Instruct` (hoặc `Llama-3.1-8B-Instruct`).
  - Tích hợp model đã fine-tune vào **Evaluator Agent (v2)**.
- **Đầu ra:** LoRA Adapter lưu trên HuggingFace + Evaluator Agent chạy bằng model fine-tuned.

### Phase 5: Evaluation Pipeline & Observability
- **Data tạo mới & sử dụng:** `[Nhóm 4: Golden Evaluation Set]` (lưu tại `data/golden_eval/`, tách biệt hoàn toàn với Nhóm 3).
- **Công việc chính:**
  - Tích hợp **Langfuse** để theo dõi trace, latency và chi phí token từng node trong LangGraph.
  - Dùng **RAGAS** đo *Faithfulness* và *Context Recall* cho MCP Search Tool trên tập Golden Eval.
  - Dùng **DeepEval / LLM-as-a-Judge** benchmark so sánh 3 cấu hình Evaluator: *Base Model 7B* vs. *Prompted API Model* vs. *Fine-tuned Model 7B*.
- **Đầu ra:** Bảng báo cáo benchmark định lượng (Accuracy/MAE, Hallucination rate, Latency, Cost).

### Phase 6: Đóng gói Full-Stack Web App, Testing & Portfolio
- **Data sử dụng:** Toàn bộ hệ thống đã hoàn thiện.
- **Công việc chính:**
  - Mở rộng bảng `users` trong PostgreSQL hỗ trợ đăng nhập **Google OAuth (`GOOGLE_CLIENT_ID`)** và tài khoản local (`email` + `password`).
  - Dựng backend **FastAPI** (`app/`): xác thực JWT/Google ID token, endpoints scenarios/sessions/chat/evaluate/history/drills/images và streaming hội thoại.
  - Dựng frontend **Next.js (App Router) + React.js** (`frontend/`):
    - Các trang công khai: **Home (`/`)**, **About (`/about`)**, **Contact (`/contact`)**, **Login/Register (`/login`)**.
    - Khu vực yêu cầu đăng nhập: **Simulation Studio (`/studio`)** chia 2 cột (khung chat mô phỏng & bảng theo dõi Rubric/MCP Tool calls/ảnh sơ đồ), **History (`/history`)**, và **Adaptive Drills (`/drills`)**.
  - Viết unit test bằng `Pytest` cho ETL, Guardrails, MCP Helpers và FastAPI auth/endpoints.
  - Đóng gói bằng `Docker Compose`.
  - Hoàn thiện `README.md` kèm bảng kết quả benchmark.
- **Đầu ra:** Repo GitHub hoàn chỉnh, chạy được bằng `docker-compose up`, có xác thực Gmail/tài khoản, sẵn sàng đưa vào CV.

---

## 5. Tiêu chí nghiệm thu (Definition of Done)

- [ ] **Kiến trúc chuẩn:** Tầng dữ liệu tách rời hoàn toàn qua Custom MCP Server (chạy được trên cả LangGraph lẫn MCP Inspector).
- [ ] **Chiều sâu Data & ML:** Có pipeline làm sạch dữ liệu thực tế và quy trình Synthetic Data + QLoRA Fine-tuning tái lập được.
- [ ] **Bằng chứng định lượng:** Có bảng số liệu so sánh rõ ràng trước/sau khi áp dụng Hybrid RAG + Reranker và trước/sau khi Fine-tune.
- [ ] **Triển khai thực tế:** `docker-compose up` chạy mượt, có unit test pass và video demo luồng end-to-end.