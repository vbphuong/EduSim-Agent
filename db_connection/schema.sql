-- 1. Bật extension pgvector
CREATE EXTENSION IF NOT EXISTS vector;

-- 2. Bảng người dùng (supports local email/password and Google OAuth sign-in)
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    username VARCHAR(100) UNIQUE NOT NULL,
    email VARCHAR(255) UNIQUE,
    display_name VARCHAR(150),
    password_hash TEXT,
    auth_provider VARCHAR(20) NOT NULL DEFAULT 'local'
        CHECK (auth_provider IN ('local', 'google')),
    google_sub VARCHAR(255) UNIQUE,
    avatar_url TEXT,
    target_level VARCHAR(20) NOT NULL DEFAULT 'Mid'
        CHECK (target_level IN ('Junior', 'Mid', 'Senior')),
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 3. Bảng quản lý tài liệu (user_id = NULL nếu là tài liệu hệ thống dùng chung)
CREATE TABLE documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    filename VARCHAR(255) NOT NULL,
    visibility VARCHAR(20) NOT NULL DEFAULT 'private'
        CHECK (visibility IN ('private', 'public')),
    status VARCHAR(20) NOT NULL DEFAULT 'processing'
        CHECK (status IN ('processing', 'ready', 'failed')),
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 4. Bảng lưu chunks & vector embeddings (pgvector + Full-Text Search)
-- Lưu ý: Đổi vector(768) cho khớp model embedding của bạn
-- (VD: bge-small = 384, Gemini text-embedding-004 = 768, OpenAI text-embedding-3-small = 1536)
CREATE TABLE document_chunks (
    id BIGSERIAL PRIMARY KEY,
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index INT NOT NULL,
    content TEXT NOT NULL,
    metadata JSONB DEFAULT '{}'::jsonb,
    embedding vector(1536),
    fts tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Index cho Hybrid Search (Vector + Keyword)
CREATE INDEX idx_chunks_embedding ON document_chunks
    USING hnsw (embedding vector_cosine_ops);
CREATE INDEX idx_chunks_fts ON document_chunks USING GIN (fts);
CREATE INDEX idx_chunks_doc_id ON document_chunks (document_id);

-- 4b. Bảng lưu ảnh gốc (base64) tách riêng để không gây nhiễu vector embedding
CREATE TABLE IF NOT EXISTS document_images (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    image_key VARCHAR(128) NOT NULL,
    alt_text TEXT DEFAULT '',
    mime_type VARCHAR(100) NOT NULL DEFAULT 'image/png',
    data_uri TEXT NOT NULL,
    size_bytes INT NOT NULL,
    content_hash CHAR(64) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (document_id, image_key)
);
CREATE INDEX IF NOT EXISTS idx_doc_images_doc_id ON document_images (document_id);

-- 5. Bảng kịch bản phỏng vấn & Rubric chuẩn
CREATE TABLE scenarios (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title VARCHAR(255) NOT NULL,
    topic VARCHAR(100) NOT NULL,
    difficulty VARCHAR(20) NOT NULL
        CHECK (difficulty IN ('Junior', 'Mid', 'Senior')),
    prompt_context TEXT NOT NULL,
    rubric_schema JSONB NOT NULL,
    source_doc_ids JSONB DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 6. Bảng phiên phỏng vấn giả lập
CREATE TABLE sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    scenario_id UUID NOT NULL REFERENCES scenarios(id) ON DELETE RESTRICT,
    status VARCHAR(20) NOT NULL DEFAULT 'in_progress'
        CHECK (status IN ('in_progress', 'completed')),
    started_at TIMESTAMPTZ DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);

-- 7. Bảng lịch sử hội thoại từng lượt
CREATE TABLE messages (
    id BIGSERIAL PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role VARCHAR(20) NOT NULL CHECK (role IN ('user', 'simulator', 'system')),
    content TEXT NOT NULL,
    turn_index INT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX idx_messages_session ON messages (session_id, turn_index);

-- 8. Bảng kết quả chấm điểm (Evaluator Agent)
CREATE TABLE evaluations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    evaluator_model VARCHAR(100) NOT NULL,
    overall_score NUMERIC(4,2) NOT NULL,
    rubric_scores JSONB NOT NULL,
    weak_topics JSONB DEFAULT '[]'::jsonb,
    feedback_summary TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (session_id, evaluator_model) -- Cho phép benchmark nhiều model trên cùng 1 session
);

-- 9. Bảng bài tập bù lỗ hổng kiến thức
CREATE TABLE adaptive_drills (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    session_id UUID REFERENCES sessions(id) ON DELETE SET NULL,
    weak_topic VARCHAR(150) NOT NULL,
    drill_content JSONB NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'mastered')),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);