# EduSim-Agent Custom MCP Server

Tài liệu này giải thích kiến trúc, cách cấu hình và cách sử dụng **Custom MCP Server** trong dự án **EduSim-Agent** (Phase 2).

---

## 1. MCP Server này dùng để làm gì?

**Model Context Protocol (MCP)** đóng vai trò cổng giao tiếp chuẩn hóa nằm giữa **tầng dữ liệu** (PostgreSQL, `pgvector`, Hybrid RAG, `data/seeds/`) và **tầng AI Agent** (LangGraph, Claude Desktop, Cursor, MCP Inspector).

- Tách rời logic truy xuất dữ liệu khỏi code Agent.
- Dùng lại cùng 1 server cho nhiều Client khác nhau.
- Giảm kích thước ngữ cảnh LLM bằng cách trả metadata ảnh nhẹ thay vì nhúng base64 trực tiếp vào kết quả tìm kiếm.

```mermaid
flowchart LR
    subgraph Clients["MCP Clients"]
        LG["LangGraph Agents (Phase 3)"]
        CD["Claude Desktop / Cursor"]
        MI["MCP Inspector"]
    end

    subgraph Server["EduSim-Agent MCP Server (mcp_server/server.py)"]
        T["Tools (5)"]
        R["Resources (2)"]
        P["Prompts (2)"]
    end

    subgraph Data["Data & Retrieval Layer"]
        PG[("PostgreSQL + pgvector\n(edusim_db)")]
        OAI["OpenAI Embeddings\n(text-embedding-3-small)"]
        SEEDS["data/seeds/*.json\n(18 Scenarios & Rubrics)"]
    end

    Clients <-->|"stdio / streamable-http"| Server
    T --> PG
    T --> OAI
    R --> PG
    R --> SEEDS
    P --> SEEDS
    P --> PG
```

---

## 2. Cấu trúc thư mục `mcp_server/`

| File | Vai trò |
| :--- | :--- |
| [server.py](file:///Users/macos/Documents/Self-project/EduSim-Agent/mcp_server/server.py) | Khởi tạo `MCPServer("EduSim-Agent")` (`mcp 2.4.0`), đăng ký Tools, Resources, Prompts và hỗ trợ `stdio` / `streamable-http`. |
| [rag.py](file:///Users/macos/Documents/Self-project/EduSim-Agent/mcp_server/rag.py) | Cài đặt Hybrid RAG: `pgvector` HNSW cosine + PostgreSQL Full-Text Search (`ts_rank_cd`) hợp nhất bằng **Reciprocal Rank Fusion (RRF)**. |
| [db.py](file:///Users/macos/Documents/Self-project/EduSim-Agent/mcp_server/db.py) | Các hàm truy vấn PostgreSQL (`document_images`, `users`, `sessions`, `evaluations`, `adaptive_drills`, `scenarios`) và đọc `data/seeds/`. |
| [prompts.py](file:///Users/macos/Documents/Self-project/EduSim-Agent/mcp_server/prompts.py) | Hàm dựng system prompt cho **Simulator Agent** và **Evaluator Agent** bằng tiếng Anh. |
| [test_client.py](file:///Users/macos/Documents/Self-project/EduSim-Agent/mcp_server/test_client.py) | Script kiểm thử end-to-end độc lập qua giao thức `stdio`. |
| [claude_desktop_config.example.json](file:///Users/macos/Documents/Self-project/EduSim-Agent/mcp_server/claude_desktop_config.example.json) | Cấu hình mẫu để tích hợp vào Claude Desktop hoặc Cursor. |

> **Lưu ý phiên bản SDK:** Dự án dùng `mcp 2.4.0`, trong đó `FastMCP` của bản 1.x đã đổi tên thành `MCPServer` (`from mcp.server.mcpserver import MCPServer`).

---

## 3. Chi tiết các thành phần MCP

### 3.1. Tools (5 công cụ hành động)

| Tool | Tham số chính | Chức năng & Kết quả trả về |
| :--- | :--- | :--- |
| `search_knowledge_base` | `query`, `top_k=5`, `topic=None`, `difficulty=None` | Chạy Hybrid RAG (Vector + FTS + RRF) trên bảng `document_chunks`. Trả về chunk sạch kèm `scores` (`rrf`, `cosine_sim`, `fts_rank_score`) và metadata ảnh nhẹ (`id`, `image_key`, `alt_text`, `mime_type`, `size_bytes`). |
| `get_document_image` | `image_id` (UUID) | Lấy chuỗi base64 `data_uri` gốc từ bảng `document_images` khi cần hiển thị sơ đồ lên UI. |
| `save_session_evaluation` | `session_id`, `evaluator_model`, `overall_score`, `rubric_scores`, `weak_topics`, `feedback_summary` | Upsert kết quả chấm điểm vào bảng `evaluations` (khóa duy nhất `session_id + evaluator_model`) và tự động chuyển `sessions.status` sang `completed`. |
| `get_weak_topics` | `user_id` (UUID), `limit=10` | Tổng hợp tần suất lỗ hổng kiến thức từ `evaluations.weak_topics` và lấy danh sách bài tập `pending` trong `adaptive_drills`. |
| `list_scenarios` | `topic=None`, `difficulty=None` | Liệt kê 18 kịch bản phỏng vấn có sẵn trong bảng `scenarios`. |

### 3.2. Resources (2 nguồn dữ liệu đọc)

| URI Template | Nguồn dữ liệu | Nội dung trả về (JSON) |
| :--- | :--- | :--- |
| `learner://profile/{user_id}` | PostgreSQL (`users`, `sessions`, `evaluations`) | Thông tin học viên, `target_level`, số phiên đã học, điểm trung bình và `top_weak_topics`. |
| `curriculum://rubric/{scenario_id}` | `data/seeds/<scenario_id>.json` hoặc bảng `scenarios` | Đầy đủ bối cảnh, `persona`, `objectives`, `expected_key_points`, `rubric_schema` (thang điểm `1–5`) và `source_docs`. |

### 3.3. Prompts (2 mẫu chỉ dẫn chuẩn)

| Prompt | Tham số | Mục đích |
| :--- | :--- | :--- |
| `roleplay_system_prompt` | `scenario_id`, `target_level="Mid"`, `learner_weak_topics=""` | Sinh system prompt tiếng Anh cho **Simulator Agent** nhập vai người phỏng vấn, bám sát `persona`, `objectives` và `guardrails`. |
| `evaluator_prompt` | `scenario_id`, `transcript` | Sinh prompt chấm điểm tiếng Anh kèm toàn bộ thang điểm `1–5` và ép định dạng JSON khớp trực tiếp `save_session_evaluation`. |

---

## 4. Quy trình Hybrid RAG & xử lý ảnh

1. **Embedding sạch:** Trong Phase 1, pipeline đã tách toàn bộ **344 ảnh base64** sang bảng `document_images` và chỉ embed văn bản sạch vào `document_chunks.embedding` (`vector(1536)`).
2. **Truy xuất kết hợp (`rag.py`):**
   - Nhánh 1 (**Dense Vector**): `pgvector` HNSW cosine distance trên `embedding`.
   - Nhánh 2 (**Keyword FTS**): PostgreSQL `tsvector` GIN + `websearch_to_tsquery` + `ts_rank_cd`.
   - Hợp nhất thứ hạng bằng **RRF** với hằng số `rrf_k = 60`:
     $$\text{RRF}(d) = \frac{1}{60 + \text{rank}_{\text{vec}}(d)} + \frac{1}{60 + \text{rank}_{\text{fts}}(d)}$$
3. **Lấy ảnh theo nhu cầu:** `search_knowledge_base` chỉ trả danh sách metadata ảnh nhẹ (`images`). Client (hoặc frontend FastAPI/Streamlit) gọi `get_document_image(image_id)` khi cần render ảnh gốc.

---

## 5. Cách cấu hình & chạy kiểm thử

### Yêu cầu môi trường (`.env`)
- `DATABASE_URL`: Chuỗi kết nối PostgreSQL tới `edusim_db`.
- `OPENAI_API_KEY`: API key để embed câu truy vấn bằng `text-embedding-3-small`.
- `EMBEDDING_MODEL` *(tùy chọn)*: Mặc định `text-embedding-3-small`.

### Chạy kiểm thử tự động (CLI)
```bash
.venv/bin/python -m mcp_server.test_client
```

### Mở MCP Inspector (Giao diện kiểm thử)
```bash
npx @modelcontextprotocol/inspector .venv/bin/python -m mcp_server.server
```

### Chạy chế độ HTTP (`streamable-http`)
```bash
.venv/bin/python -m mcp_server.server --transport http --host 127.0.0.1 --port 8000
```

### Gắn vào Claude Desktop / Cursor
Sao chép nội dung từ [claude_desktop_config.example.json](file:///Users/macos/Documents/Self-project/EduSim-Agent/mcp_server/claude_desktop_config.example.json) vào file cấu hình MCP của client:

```json
{
  "mcpServers": {
    "edusim-agent": {
      "command": "/Users/macos/Documents/Self-project/EduSim-Agent/.venv/bin/python",
      "args": ["-m", "mcp_server.server"],
      "cwd": "/Users/macos/Documents/Self-project/EduSim-Agent"
    }
  }
}
```

---

## 6. MCP còn cần làm thêm gì trong các phase sau?

Phần **cấu hình cốt lõi của MCP Server đã hoàn tất trong Phase 2**. Trong các phase tiếp theo, bạn chỉ tái sử dụng và mở rộng nhẹ nếu cần:

- **Phase 3 (LangGraph Multi-Agent):** Đóng vai trò **MCP Client** kết nối tới server qua `langchain-mcp-adapters`. Có thể thêm tool nhỏ như `create_session` hoặc `save_adaptive_drill` nếu muốn Agent ghi lịch sử phiên trực tiếp qua MCP.
- **Phase 4 (Synthetic Data & Fine-tuning QLoRA):** Tận dụng `search_knowledge_base`, `curriculum://rubric/{scenario_id}` và `evaluator_prompt` để sinh dữ liệu huấn luyện nhất quán.
- **Phase 5 (Evaluation & Observability):** Đo `Faithfulness` và `Context Recall` (RAGAS) cho `search_knowledge_base`.
- **Phase 6 (Prototype & Ops):** Viết unit test (`Pytest`) cho các tool và đóng gói MCP Server vào `docker-compose.yml`.
