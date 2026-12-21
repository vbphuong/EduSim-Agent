"""Two-tier structure-aware Markdown chunking using exact tiktoken counts."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import tiktoken

from ingestion.cleaner import extract_image_keys, strip_image_markers

_ENCODING = tiktoken.get_encoding("cl100k_base")
_HEADER_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*#*\s*$")


def count_tokens(text: str) -> int:
    # Ignore temporary [[IMG:...]] markers so token budgets match final clean text
    clean = strip_image_markers(text) if "[[IMG:" in text else text
    return len(_ENCODING.encode(clean, disallowed_special=()))


@dataclass
class Chunk:
    chunk_index: int
    section_title: str
    raw_content: str
    content: str
    token_count: int
    image_keys: list[str] = field(default_factory=list)


def split_markdown_by_headers(text: str, fallback_title: str = "Overview") -> list[tuple[str, str]]:
    """
    Tier 1: Split Markdown by #, ##, ### while ignoring fenced code blocks.
    Returns list of (section_breadcrumb, section_text).
    """
    lines = text.splitlines(keepends=True)
    sections: list[tuple[str, str]] = []
    header_stack: dict[int, str] = {}
    buf: list[str] = []
    current_title = fallback_title
    in_code = False

    def flush():
        body = "".join(buf).strip()
        if body:
            sections.append((current_title, body))
        buf.clear()

    for line in lines:
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_code = not in_code
            buf.append(line)
            continue

        if not in_code:
            m = _HEADER_RE.match(line.rstrip("\n"))
            if m:
                flush()
                level = len(m.group(1))
                title = re.sub(r"[`*_]", "", m.group(2)).strip()
                # Reset deeper header levels
                for k in list(header_stack.keys()):
                    if k >= level:
                        del header_stack[k]
                header_stack[level] = title
                current_title = " > ".join(header_stack[k] for k in sorted(header_stack))
                buf.append(line)
                continue

        buf.append(line)

    flush()
    return sections


def _split_recursive_by_separator(
    text: str,
    max_tokens: int,
    separators: list[str],
) -> list[str]:
    if count_tokens(text) <= max_tokens:
        return [text.strip()] if text.strip() else []

    if not separators:
        # Hard token slice fallback
        tokens = _ENCODING.encode(text, disallowed_special=())
        parts = []
        for i in range(0, len(tokens), max_tokens):
            chunk_str = _ENCODING.decode(tokens[i:i + max_tokens]).strip()
            if chunk_str:
                parts.append(chunk_str)
        return parts

    sep = separators[0]
    rest = separators[1:]
    if sep == "":
        return _split_recursive_by_separator(text, max_tokens, [])

    splits = text.split(sep)
    if len(splits) == 1:
        return _split_recursive_by_separator(text, max_tokens, rest)

    pieces: list[str] = []
    cur = ""
    for i, part in enumerate(splits):
        candidate = part if not cur else f"{cur}{sep}{part}"
        if count_tokens(candidate) <= max_tokens:
            cur = candidate
        else:
            if cur.strip():
                pieces.append(cur.strip())
            if count_tokens(part) > max_tokens:
                pieces.extend(_split_recursive_by_separator(part, max_tokens, rest))
                cur = ""
            else:
                cur = part
    if cur.strip():
        pieces.append(cur.strip())
    return pieces


def _apply_overlap(pieces: list[str], overlap_tokens: int, max_tokens: int) -> list[str]:
    if overlap_tokens <= 0 or len(pieces) <= 1:
        return pieces
    result: list[str] = [pieces[0]]
    for prev, curr in zip(pieces, pieces[1:]):
        prev_tokens = _ENCODING.encode(prev, disallowed_special=())
        tail_tokens = prev_tokens[-overlap_tokens:]
        tail_text = _ENCODING.decode(tail_tokens).strip()
        # Start overlap cleanly at whitespace if possible
        if " " in tail_text and len(tail_text) > 10:
            tail_text = tail_text[tail_text.find(" ") + 1:].strip()
        combined = f"{tail_text}\n{curr}".strip() if tail_text else curr
        if count_tokens(combined) <= max_tokens + overlap_tokens:
            result.append(combined)
        else:
            result.append(curr)
    return result


def chunk_document(
    text: str,
    topic: str,
    doc_title: str,
    chunk_size: int = 600,
    chunk_overlap: int = 100,
    min_chunk_tokens: int = 20,
) -> list[Chunk]:
    """
    Chunk a cleaned markdown document using two tiers + contextual prefix.
    """
    sections = split_markdown_by_headers(text, fallback_title=doc_title)
    separators = ["\n\n", "\n", ". ", " ", ""]

    chunks: list[Chunk] = []
    idx = 0
    for section_title, section_body in sections:
        prefix = f"[Topic: {topic} | Section: {section_title}] "
        prefix_tokens = count_tokens(prefix)
        budget = max(100, chunk_size - prefix_tokens)

        pieces = _split_recursive_by_separator(section_body, budget, separators)
        pieces = _apply_overlap(pieces, min(chunk_overlap, budget // 3), budget)

        for piece in pieces:
            img_keys = extract_image_keys(piece)
            raw = strip_image_markers(piece)
            if not raw:
                continue
            raw_tokens = count_tokens(raw)
            # Skip tiny header-only fragments
            if raw_tokens < min_chunk_tokens and len(pieces) == 1 and re.match(r"^#{1,6}\s+[^\n]+$", raw):
                continue
            full_content = f"{prefix}{raw}"
            chunks.append(
                Chunk(
                    chunk_index=idx,
                    section_title=section_title,
                    raw_content=raw,
                    content=full_content,
                    token_count=count_tokens(full_content),
                    image_keys=img_keys,
                )
            )
            idx += 1

    return chunks
