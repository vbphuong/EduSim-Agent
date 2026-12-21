# EduSim-Agent Database ERD & Table Guide

Tài liệu này mô tả chi tiết sơ đồ quan hệ thực thể (ERD), ý nghĩa từng bảng, cột, chỉ mục và luồng đọc/ghi trong database **`edusim_db`** (PostgreSQL + `pgvector`) theo [schema.sql](file:///Users/macos/Documents/Self-project/EduSim-Agent/db_connection/schema.sql).

---

## 1. Sơ đồ ERD tổng thể

```mermaid
erDiagram
    users ||--o{ documents : "uploads (nullable)"
    users ||--o{ sessions : "attends"
    users ||--o{ adaptive_drills : "receives"

    documents ||--o{ document_chunks : "split into"
    documents ||--o{ document_images : "extracts"

    scenarios ||--o{ sessions : "used by"
    sessions ||--o{ messages : "records"
    sessions ||--o{ evaluations : "graded by"
    sessions ||--o{ adaptive_drills : "triggers (nullable)"

    users {
        uuid id PK
        varchar username UK
        varchar target_level "Junior | Mid | Senior"
        timestamptz created_at
    }

    documents {
        uuid id PK
        uuid user_id FK "NULL = system/public"
        varchar filename
        varchar visibility "private | public"
        varchar status "processing | ready | failed"
        timestamptz created_at
    }

    document_chunks {
        bigserial id PK
        uuid document_id FK
        int chunk_index
        text content
        jsonb metadata "topic, difficulty, image_ids..."
        vector_1536 embedding "OpenAI text-embedding-3-small"
        tsvector fts "GENERATED STORED"
        timestamptz created_at
    }

    document_images {
        uuid id PK
        uuid document_id FK
        varchar image_key UK "unique per doc"
        text alt_text
        varchar mime_type
        text data_uri "base64"
        int size_bytes
        char_64 content_hash
        timestamptz created_at
    }

    scenarios {
        uuid id PK
        varchar title
        varchar topic
        varchar difficulty "Junior | Mid | Senior"
        text prompt_context
        jsonb rubric_schema "persona, objectives, criteria 1-5"
        jsonb source_doc_ids "array of document UUIDs"
        timestamptz created_at
    }

    sessions {
        uuid id PK
        uuid user_id FK
        uuid scenario_id FK
        varchar status "in_progress | completed"
        timestamptz started_at
        timestamptz completed_at
    }

    messages {
        bigserial id PK
        uuid session_id FK
        varchar role "user | simulator | system"
        text content
        int turn_index
        timestamptz created_at
    }

    evaluations {
        uuid id PK
        uuid session_id FK
        varchar evaluator_model "UK with session_id"
        numeric overall_score "0.00 - 5.00"
        jsonb rubric_scores
        jsonb weak_topics
        text feedback_summary
        timestamptz created_at
    }

    adaptive_drills {
        uuid id PK
        uuid user_id FK
        uuid session_id FK "SET NULL on delete"
        varchar weak_topic
        jsonb drill_content
        varchar status "pending | mastered"
        timestamptz updated_at
    }
```

---

## 2. Giải thích chi tiết từng bảng (9 bảng)

### 2.1. `users` — Hồ sơ người học
Lưu thông tin định danh và trình độ mục tiêu của học viên (dùng làm long-term profile).

| Cột | Kiểu dữ liệu | Ý nghĩa |
| :--- | :--- | :--- |
| `id` | `UUID` (PK) | Mã định danh duy nhất của học viên. |
| `username` | `VARCHAR(100)` (UNIQUE) | Tên đăng nhập / định danh dễ đọc (vd: `demo_learner`). |
| `target_level` | `VARCHAR(20)` | Trình độ mục tiêu: `Junior`, `Mid` (mặc định), hoặc `Senior`. |
| `created_at` | `TIMESTAMPTZ` | Thời điểm tạo tài khoản. |

---

### 2.2. `documents` — Quản lý tài liệu nguồn (Nhóm 1)
Theo dõi vòng đời của từng tài liệu System Design được nạp qua ETL Pipeline.

| Cột | Kiểu dữ liệu | Ý nghĩa |
| :--- | :--- | :--- |
| `id` | `UUID` (PK) | Mã tài liệu. |
| `user_id` | `UUID` (FK → `users.id`) | `NULL` nếu là tài liệu hệ thống dùng chung (`public`). |
| `filename` | `VARCHAR(255)` | Đường dẫn tương đối trong `data/raw/` (vd: `caching/kps_caching.md`). |
| `visibility` | `VARCHAR(20)` | `private` hoặc `public`. |
| `status` | `VARCHAR(20)` | Trạng thái xử lý: `processing`, `ready`, hoặc `failed`. |
| `created_at` | `TIMESTAMPTZ` | Thời điểm nạp tài liệu. |

- **Xóa lan truyền (`ON DELETE CASCADE`):** Xóa 1 document sẽ tự động xóa toàn bộ `document_chunks` và `document_images` liên quan.

---

### 2.3. `document_chunks` — Kho kiến thức Hybrid RAG
Lưu từng đoạn văn bản sạch (đã loại bỏ base64) kèm vector embedding và chỉ mục tìm kiếm toàn văn.

| Cột | Kiểu dữ liệu | Ý nghĩa |
| :--- | :--- | :--- |
| `id` | `BIGSERIAL` (PK) | Khóa chính tự tăng. |
| `document_id` | `UUID` (FK → `documents.id`) | Tài liệu gốc chứa chunk này. |
| `chunk_index` | `INT` | Thứ tự chunk trong tài liệu (bắt đầu từ `0`). |
| `content` | `TEXT` | Nội dung sạch có tiền tố `[Topic: ... \| Section: ...]`. |
| `metadata` | `JSONB` | Chứa `chunk_id`, `source`, `topic`, `title`, `difficulty`, `section_title`, `token_count`, `image_ids`, `image_keys`, `company`. |
| `embedding` | `vector(1536)` | Vector từ OpenAI `text-embedding-3-small`. |
| `fts` | `tsvector` (GENERATED) | Tự động sinh bởi PostgreSQL: `to_tsvector('english', content)`. |
| `created_at` | `TIMESTAMPTZ` | Thời điểm tạo chunk. |

- **Chỉ mục tối ưu:**
  - `idx_chunks_embedding`: Chỉ mục **HNSW** (`vector_cosine_ops`) tăng tốc tìm kiếm vector.
  - `idx_chunks_fts`: Chỉ mục **GIN** tăng tốc tìm kiếm từ khóa Full-Text Search.
  - `idx_chunks_doc_id`: Tăng tốc join và lọc theo `document_id`.

---

### 2.4. `document_images` — Kho ảnh gốc (Base64) tách riêng
Tách chuỗi base64 ảnh khỏi `document_chunks` để không làm nhiễu vector embedding và không tốn token LLM.

| Cột | Kiểu dữ liệu | Ý nghĩa |
| :--- | :--- | :--- |
| `id` | `UUID` (PK) | UUID của ảnh (được lưu trong `document_chunks.metadata.image_ids`). |
| `document_id` | `UUID` (FK → `documents.id`) | Tài liệu gốc chứa ảnh. |
| `image_key` | `VARCHAR(128)` | Khóa ổn định trong tài liệu (vd: `kps_caching_img_005`). |
| `alt_text` | `TEXT` | Chú thích ảnh gốc (vd: `global-cache`). |
| `mime_type` | `VARCHAR(100)` | Loại ảnh (vd: `image/png`, `image/jpeg`). |
| `data_uri` | `TEXT` | Chuỗi `data:image/...;base64,...` đầy đủ. |
| `size_bytes` | `INT` | Kích thước chuỗi `data_uri`. |
| `content_hash` | `CHAR(64)` | Mã băm SHA-256 của dữ liệu ảnh. |
| `created_at` | `TIMESTAMPTZ` | Thời điểm lưu ảnh. |

- **Cách truy xuất:** `search_knowledge_base` chỉ trả metadata nhẹ; client gọi `get_document_image(image_id)` khi cần render ảnh gốc.

---

### 2.5. `scenarios` — Kịch bản phỏng vấn & Rubric chuẩn (Nhóm 2)
Lưu bộ 18 kịch bản tiếng Anh được đồng bộ từ `data/seeds/*.json`.

| Cột | Kiểu dữ liệu | Ý nghĩa |
| :--- | :--- | :--- |
| `id` | `UUID` (PK) | Mã kịch bản trong DB. |
| `title` | `VARCHAR(255)` | Tên bài toán phỏng vấn. |
| `topic` | `VARCHAR(100)` | Chủ đề chính (`caching`, `databases_sharding`, ...). |
| `difficulty` | `VARCHAR(20)` | Độ khó: `Junior`, `Mid`, hoặc `Senior`. |
| `prompt_context` | `TEXT` | Bối cảnh kỹ thuật và ràng buộc ban đầu của đề bài. |
| `rubric_schema` | `JSONB` | Chứa `scenario_id`, `persona`, `objectives`, `expected_key_points`, `scale` (`1-5`) và `criteria` (trọng số + anchors `1–5`). |
| `source_doc_ids` | `JSONB` | Danh sách UUID trỏ về các tài liệu gốc trong `documents`. |
| `created_at` | `TIMESTAMPTZ` | Thời điểm tạo kịch bản. |

---

### 2.6. `sessions` — Phiên phỏng vấn giả lập
Đại diện cho 1 buổi phỏng vấn cụ thể của 1 học viên với 1 kịch bản.

| Cột | Kiểu dữ liệu | Ý nghĩa |
| :--- | :--- | :--- |
| `id` | `UUID` (PK) | Mã phiên (được dùng làm `thread_id` trong LangGraph). |
| `user_id` | `UUID` (FK → `users.id`) | Học viên tham gia phiên. |
| `scenario_id` | `UUID` (FK → `scenarios.id`) | Kịch bản được phỏng vấn (`ON DELETE RESTRICT`). |
| `status` | `VARCHAR(20)` | `in_progress` hoặc `completed`. |
| `started_at` | `TIMESTAMPTZ` | Thời điểm bắt đầu phiên. |
| `completed_at` | `TIMESTAMPTZ` | Thời điểm hoàn thành và chấm điểm. |

---

### 2.7. `messages` — Lịch sử hội thoại từng lượt
Lưu bền vững toàn bộ transcript của từng phiên phỏng vấn.

| Cột | Kiểu dữ liệu | Ý nghĩa |
| :--- | :--- | :--- |
| `id` | `BIGSERIAL` (PK) | Khóa chính tự tăng. |
| `session_id` | `UUID` (FK → `sessions.id`) | Phiên chứa lượt chat. |
| `role` | `VARCHAR(20)` | `user` (ứng viên), `simulator` (người phỏng vấn), hoặc `system`. |
| `content` | `TEXT` | Nội dung tin nhắn. |
| `turn_index` | `INT` | Thứ tự lượt hội thoại trong phiên. |
| `created_at` | `TIMESTAMPTZ` | Thời điểm ghi tin nhắn. |

- **Chỉ mục:** `idx_messages_session (session_id, turn_index)` giúp đọc lại hội thoại đúng thứ tự rất nhanh.

---

### 2.8. `evaluations` — Kết quả chấm điểm (Evaluator Agent)
Lưu điểm số, bằng chứng, lỗ hổng kiến thức và nhận xét tổng kết.

| Cột | Kiểu dữ liệu | Ý nghĩa |
| :--- | :--- | :--- |
| `id` | `UUID` (PK) | Mã bản ghi đánh giá. |
| `session_id` | `UUID` (FK → `sessions.id`) | Phiên được chấm điểm. |
| `evaluator_model` | `VARCHAR(100)` | Tên model chấm (vd: `gpt-4o-mini`, `qwen2.5-7b-qlora`). |
| `overall_score` | `NUMERIC(4,2)` | Điểm trung bình có trọng số (`0.00` – `5.00`). |
| `rubric_scores` | `JSONB` | Điểm từng tiêu chí kèm `evidence` và `gap`. |
| `weak_topics` | `JSONB` | Mảng các chủ đề yếu cần luyện thêm. |
| `feedback_summary` | `TEXT` | Nhận xét tổng hợp và gợi ý bước tiếp theo. |
| `created_at` | `TIMESTAMPTZ` | Thời điểm chấm. |

- **Ràng buộc đặc biệt:** `UNIQUE (session_id, evaluator_model)` cho phép benchmark **nhiều model khác nhau** (Base Model vs API Model vs Fine-tuned QLoRA Model ở Phase 5) trên cùng 1 phiên phỏng vấn.

---

### 2.9. `adaptive_drills` — Bài tập bù đắp lỗ hổng kiến thức
Lưu các bài tập luyện nhanh được sinh tự động dựa trên `weak_topics` của học viên.

| Cột | Kiểu dữ liệu | Ý nghĩa |
| :--- | :--- | :--- |
| `id` | `UUID` (PK) | Mã bài tập. |
| `user_id` | `UUID` (FK → `users.id`) | Học viên được giao bài. |
| `session_id` | `UUID` (FK → `sessions.id`) | Phiên đã phát sinh bài tập (`ON DELETE SET NULL`). |
| `weak_topic` | `VARCHAR(150)` | Chủ đề yếu mà bài tập nhắm tới. |
| `drill_content` | `JSONB` | Chứa `drill_title`, `question_prompt`, `key_concepts_to_cover`, `reference_hints`, `difficulty`. |
| `status` | `VARCHAR(20)` | `pending` (chưa thành thạo) hoặc `mastered` (đã nắm vững). |
| `updated_at` | `TIMESTAMPTZ` | Thời điểm cập nhật gần nhất. |

---

## 3. Ma trận đọc/ghi theo thành phần hệ thống

| Bảng | Ghi bởi | Đọc bởi |
| :--- | :--- | :--- |
| `documents` | `ingestion/pipeline.py` | `mcp_server/rag.py` |
| `document_chunks` | `ingestion/pipeline.py` | MCP Tool `search_knowledge_base` |
| `document_images` | `ingestion/pipeline.py` | MCP Tool `get_document_image` |
| `scenarios` | `ingestion/seed_loader.py` | MCP Tool `list_scenarios`, Resource `curriculum://rubric/{id}` |
| `users` | `agents/session_store.py` | MCP Resource `learner://profile/{id}` |
| `sessions` | `agents/session_store.py`, `save_session_evaluation` | MCP Resource `learner://profile/{id}` |
| `messages` | `agents/nodes.py` (`simulator_node`) | `agents/cli.py`, Backend/UI (Phase 6) |
| `evaluations` | MCP Tool `save_session_evaluation` | MCP Tool `get_weak_topics`, Benchmark (Phase 5) |
| `adaptive_drills` | `agents/nodes.py` (`drill_node`) | MCP Tool `get_weak_topics` |
