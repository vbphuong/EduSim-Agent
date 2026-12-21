#!/usr/bin/env python3
"""
EduSim-Agent 5-Step ETL Pipeline:
  1. Discover clean topic Markdown files under data/raw/<topic>/*.md
  2. Clean text & strip all base64 image payloads (keeping alt-text captions)
  3. Deduplicate at file level and chunk level (SHA-256)
  4. Two-tier structure-aware chunking (headers -> 600 tokens, overlap 100) + contextual prefix
  5. Enrich metadata, write data/processed/{documents,chunks}.jsonl, embed with OpenAI
     text-embedding-3-small, and store in PostgreSQL (documents + document_chunks)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from ingestion.chunker import chunk_document
from ingestion.classifier import DifficultyClassifier
from ingestion.cleaner import (
    ExtractedImage,
    assert_no_base64,
    clean_markdown_with_images,
    parse_frontmatter,
    sha256_text,
    strip_image_markers,
)
from ingestion.db_loader import (
    ensure_images_table,
    ensure_vector_dimension,
    get_engine,
    reset_public_documents,
    sync_images_for_existing_document,
    upsert_document_with_chunks,
)
from ingestion.embedder import OpenAIEmbedder

# Directories in data/raw that hold raw unsplit backups (excluded from ingestion)
EXCLUDED_TOP_DIRS = {"system-design", "system-design-primer", "__pycache__"}

# Boilerplate filenames to skip if present
EXCLUDED_FILENAMES = {
    "LICENSE", "LICENSE.md", "LICENSE.txt",
    "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "TRANSLATIONS.md",
}

MODEL_DIMENSIONS = {
    "text-embedding-3-small": 1536,
    "text-embedding-3-large": 3072,
    "text-embedding-ada-002": 1536,
}


def discover_markdown_files(raw_dir: Path) -> list[tuple[str, Path]]:
    """Return sorted (topic, path) pairs for .md files inside each topic folder data/raw/<topic>/."""
    files: list[tuple[str, Path]] = []
    for entry in sorted(raw_dir.iterdir()):
        if not entry.is_dir():
            continue
        if entry.name.startswith(".") or entry.name in EXCLUDED_TOP_DIRS:
            continue
        topic = entry.name
        for md in sorted(entry.rglob("*.md")):
            if not md.is_file():
                continue
            if any(part.startswith(".") for part in md.relative_to(entry).parts):
                continue
            if md.name in EXCLUDED_FILENAMES:
                continue
            files.append((topic, md))
    return files


def run_pipeline(args: argparse.Namespace) -> None:
    load_dotenv()

    raw_dir = Path(args.raw_dir)
    processed_dir = Path(args.processed_dir)
    processed_dir.mkdir(parents=True, exist_ok=True)

    md_files = discover_markdown_files(raw_dir)
    print(f"[Step 1] Discovered {len(md_files)} topic Markdown files in {raw_dir}/")

    classifier = DifficultyClassifier(
        cache_path=str(processed_dir / "difficulty_cache.json"),
        use_llm=not args.skip_llm_classify,
    )

    seen_doc_hashes: set[str] = set()
    seen_chunk_hashes: set[str] = set()

    documents_out: list[dict[str, Any]] = []
    chunks_out: list[dict[str, Any]] = []
    doc_chunks_map: dict[str, list[dict[str, Any]]] = {}
    doc_images_map: dict[str, list[ExtractedImage]] = {}

    total_b64_removed = 0
    skipped_dup_docs = 0
    skipped_dup_chunks = 0

    for topic, md_path in md_files:
        rel_path = md_path.relative_to(raw_dir).as_posix()
        raw_text = md_path.read_text(encoding="utf-8")

        meta, body = parse_frontmatter(raw_text)
        title = str(meta.get("title") or md_path.stem.replace("_", " ").title())
        source = str(meta.get("source") or rel_path)
        company = meta.get("company")

        # Step 2: Clean & extract base64 images (keeping temporary markers for chunk mapping)
        cleaned_with_markers, extracted_images = clean_markdown_with_images(
            body, doc_slug=md_path.stem, keep_markers=True
        )
        cleaned = strip_image_markers(cleaned_with_markers)
        total_b64_removed += len(extracted_images)
        assert_no_base64(cleaned_with_markers, context=rel_path)

        if not cleaned.strip():
            print(f"  [skip empty] {rel_path}")
            continue

        # Step 3a: File-level deduplication
        doc_hash = sha256_text(cleaned)
        if doc_hash in seen_doc_hashes:
            skipped_dup_docs += 1
            print(f"  [skip dup doc] {rel_path}")
            continue
        seen_doc_hashes.add(doc_hash)

        # Step 5a: Document-level difficulty classification
        difficulty = classifier.classify(rel_path, title, topic, cleaned)
        doc_key = f"doc_{md_path.stem}"

        # Step 4: Structure-aware chunking + contextual prefix (markers stripped inside chunker)
        raw_chunks = chunk_document(
            text=cleaned_with_markers,
            topic=topic,
            doc_title=title,
            chunk_size=args.chunk_size,
            chunk_overlap=args.chunk_overlap,
        )

        kept_chunks: list[dict[str, Any]] = []
        for ch in raw_chunks:
            assert_no_base64(ch.content, context=f"{rel_path}#{ch.chunk_index}")
            chunk_hash = sha256_text(ch.raw_content)
            # Step 3b: Chunk-level deduplication
            if chunk_hash in seen_chunk_hashes:
                skipped_dup_chunks += 1
                continue
            seen_chunk_hashes.add(chunk_hash)

            chunk_metadata: dict[str, Any] = {
                "chunk_id": f"{topic}_{md_path.stem}_{len(kept_chunks):03d}",
                "doc_id": doc_key,
                "filename": rel_path,
                "source": source,
                "topic": topic,
                "title": title,
                "difficulty": difficulty,
                "section_title": ch.section_title,
                "token_count": ch.token_count,
                "content_hash": chunk_hash,
            }
            if ch.image_keys:
                chunk_metadata["image_keys"] = ch.image_keys
            if company:
                chunk_metadata["company"] = str(company)

            record = {
                "chunk_id": chunk_metadata["chunk_id"],
                "doc_id": doc_key,
                "filename": rel_path,
                "chunk_index": len(kept_chunks),
                "source": source,
                "topic": topic,
                "difficulty": difficulty,
                "section_title": ch.section_title,
                "token_count": ch.token_count,
                "content": ch.content,
                "metadata": chunk_metadata,
            }
            kept_chunks.append(record)
            chunks_out.append(record)

        doc_record = {
            "doc_id": doc_key,
            "filename": rel_path,
            "source": source,
            "topic": topic,
            "title": title,
            "difficulty": difficulty,
            "content_hash": doc_hash,
            "base64_images_removed": len(extracted_images),
            "chunk_count": len(kept_chunks),
            "char_count": len(cleaned),
        }
        if company:
            doc_record["company"] = str(company)

        documents_out.append(doc_record)
        doc_chunks_map[rel_path] = kept_chunks
        doc_images_map[rel_path] = extracted_images

    classifier.save_cache()

    # Export intermediate JSONL files
    docs_jsonl = processed_dir / "documents.jsonl"
    chunks_jsonl = processed_dir / "chunks.jsonl"
    with docs_jsonl.open("w", encoding="utf-8") as f:
        for d in documents_out:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    with chunks_jsonl.open("w", encoding="utf-8") as f:
        for c in chunks_out:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    print(
        f"[Steps 2-5] Cleaned {len(documents_out)} docs | "
        f"Stripped {total_b64_removed} base64 images | "
        f"Skipped dup docs: {skipped_dup_docs}, dup chunks: {skipped_dup_chunks} | "
        f"Total chunks: {len(chunks_out)}"
    )
    print(f"  Exported: {docs_jsonl} ({len(documents_out)} rows)")
    print(f"  Exported: {chunks_jsonl} ({len(chunks_out)} rows)")

    if args.skip_db:
        print("[Step 6] Skipped DB embedding & upload (--skip-db).")
        return

    # Step 6: Embed with OpenAI and store in PostgreSQL + pgvector
    expected_dim = MODEL_DIMENSIONS.get(args.embedding_model, 1536)
    engine = get_engine()
    ensure_vector_dimension(engine, expected_dim=expected_dim)
    ensure_images_table(engine)

    if args.sync_images_only:
        total_imgs = 0
        total_updated_chunks = 0
        for doc in documents_out:
            fname = doc["filename"]
            imgs = doc_images_map.get(fname, [])
            if not imgs:
                continue
            n_img, n_upd = sync_images_for_existing_document(
                engine, fname, doc_chunks_map[fname], imgs
            )
            total_imgs += n_img
            total_updated_chunks += n_upd
        print(
            f"[Done] Synced {total_imgs} images into document_images "
            f"and linked {total_updated_chunks} chunks (no re-embedding needed)."
        )
        return

    if args.reset_db:
        reset_public_documents(engine)

    embedder = OpenAIEmbedder(model=args.embedding_model, batch_size=args.batch_size)
    print(f"[Step 6] Embedding {len(chunks_out)} chunks with {args.embedding_model} ({expected_dim}d)...")

    total_docs = len(documents_out)
    total_inserted_chunks = 0
    total_inserted_images = 0
    for idx, doc in enumerate(documents_out, 1):
        fname = doc["filename"]
        doc_chunks = doc_chunks_map[fname]
        doc_images = doc_images_map.get(fname, [])
        texts = [c["content"] for c in doc_chunks]
        embeddings = embedder.embed_texts(texts, label=fname) if texts else []
        upsert_document_with_chunks(engine, fname, doc_chunks, embeddings, images=doc_images)
        total_inserted_chunks += len(doc_chunks)
        total_inserted_images += len(doc_images)
        if idx % 10 == 0 or idx == total_docs:
            print(
                f"  Progress: {idx}/{total_docs} docs | "
                f"{total_inserted_chunks} chunks | {total_inserted_images} images stored"
            )

    print(
        f"[Done] Stored {total_docs} documents, {total_inserted_chunks} chunks, "
        f"and {total_inserted_images} images into PostgreSQL."
    )


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="EduSim-Agent ETL Pipeline -> JSONL + PostgreSQL/pgvector")
    p.add_argument("--raw-dir", default="data/raw")
    p.add_argument("--processed-dir", default="data/processed")
    p.add_argument("--embedding-model", default="text-embedding-3-small")
    p.add_argument("--chunk-size", type=int, default=600)
    p.add_argument("--chunk-overlap", type=int, default=100)
    p.add_argument("--batch-size", type=int, default=100)
    p.add_argument("--skip-llm-classify", action="store_true")
    p.add_argument("--skip-db", action="store_true")
    p.add_argument("--sync-images-only", action="store_true")
    p.add_argument("--reset-db", action="store_true")
    return p.parse_args()


if __name__ == "__main__":
    run_pipeline(parse_args())
