"""Markdown cleaning, YAML frontmatter parsing, and base64 safety guards."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any

import yaml

# Matches data:image/...;base64,<payload> inside Markdown image syntax ![alt](...)
_MD_BASE64_IMG_RE = re.compile(
    r"!\[([^\]]*)\]\(\s*(data:(image/[^;]+);base64,([A-Za-z0-9+/=\s]+))\s*(?:\"[^\"]*\"|'[^']*')?\s*\)",
    re.IGNORECASE,
)

# Marker placed temporarily during chunking to track exact chunk -> image mapping
IMG_MARKER_RE = re.compile(r"\[\[IMG:([^\]]+)\]\]")


@dataclass
class ExtractedImage:
    image_key: str
    alt_text: str
    mime_type: str
    data_uri: str
    size_bytes: int
    content_hash: str

# Any stray raw base64 image URI (outside markdown parens)
_RAW_BASE64_URI_RE = re.compile(
    r"data:image/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=]{32,}",
    re.IGNORECASE,
)

# HTML <img> tag (including base64 or remote)
_HTML_IMG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)

# GitHub shields / badge markdown links: [![alt](badge_url)](link_url)
_BADGE_RE = re.compile(
    r"\[!\[[^\]]*\]\(https?://(?:img\.shields\.io|badges\.|travis-ci|circleci)[^)]*\)\]\([^)]*\)",
    re.IGNORECASE,
)

# Generic markdown image with empty alt text
_EMPTY_MD_IMG_RE = re.compile(r"!\[\s*\]\([^)]*\)")

# HTML comments
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)

# Common layout/formatting HTML tags (non-code)
_HTML_TAG_RE = re.compile(
    r"</?(?:div|span|p|br|hr|center|table|thead|tbody|tr|td|th|sub|sup|small|strong|em|b|i|a|figure|figcaption|picture|source|details|summary|section|article|header|footer|nav|aside|ul|ol|li|font|align)[^>]*>",
    re.IGNORECASE,
)

# Navigation boilerplate lines
_BOILERPLATE_LINE_RE = re.compile(
    r"^\s*(?:\*{0,2}\[?\s*(?:back to top|table of contents|return to top|↑\s*back to top)\s*\]?(?:\([^)]*\))?\*{0,2})\s*$",
    re.IGNORECASE,
)

# PDF-like repeated footer/header lines (e.g. "AWS Well-Architected Framework - Page 12")
_PDF_PAGE_LINE_RE = re.compile(
    r"^\s*(?:AWS Well-Architected Framework\s*[-–|]?\s*(?:Page\s*)?\d+|Page\s+\d+\s+of\s+\d+|©\s*\d{4}[^\n]*)\s*$",
    re.IGNORECASE,
)

# Generic alt text that adds no semantic value
_GENERIC_ALT_TEXTS = {
    "", "image", "img", "picture", "photo", "screenshot", "diagram",
    "figure", "chart", "graph", "logo", "icon", "avatar", "banner",
}


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Extract optional YAML frontmatter and return (metadata, body)."""
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 4)
    if end == -1:
        return {}, text
    raw_meta = text[4:end]
    body = text[end + 4:].lstrip("\n")
    try:
        meta = yaml.safe_load(raw_meta) or {}
        if not isinstance(meta, dict):
            meta = {}
    except yaml.YAMLError:
        meta = {}
    return meta, body


def _replace_md_base64_img(match: re.Match) -> str:
    alt = re.sub(r"\s+", " ", match.group(1)).strip()
    if alt.lower() not in _GENERIC_ALT_TEXTS and len(alt) > 3:
        # Preserve semantic caption without any base64 payload
        return f"\n[Diagram: {alt}]\n"
    return ""


def _replace_html_img(match: re.Match) -> str:
    tag = match.group(0)
    alt_m = re.search(r'alt=["\']([^"\']*)["\']', tag, re.IGNORECASE)
    if alt_m:
        alt = re.sub(r"\s+", " ", alt_m.group(1)).strip()
        if alt.lower() not in _GENERIC_ALT_TEXTS and len(alt) > 3:
            return f"\n[Diagram: {alt}]\n"
    return ""


def strip_image_markers(text: str) -> str:
    """Remove temporary [[IMG:...]] markers and tidy surrounding blank lines."""
    cleaned = IMG_MARKER_RE.sub("", text)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def extract_image_keys(text: str) -> list[str]:
    """Return ordered unique image keys from [[IMG:...]] markers in text."""
    seen: set[str] = set()
    keys: list[str] = []
    for k in IMG_MARKER_RE.findall(text):
        if k not in seen:
            seen.add(k)
            keys.append(k)
    return keys


def _clean_non_code_segment(
    segment: str,
    doc_slug: str,
    extracted_images: list[ExtractedImage],
    keep_markers: bool,
) -> tuple[str, int]:
    """Clean markdown prose outside fenced code blocks and optionally emit image markers."""
    base64_removed = 0

    def _replace_and_record(match: re.Match) -> str:
        nonlocal base64_removed
        base64_removed += 1
        alt_raw = re.sub(r"\s+", " ", match.group(1)).strip()
        mime_type = match.group(3).strip().lower()
        b64_payload = re.sub(r"\s+", "", match.group(4))
        data_uri = f"data:{mime_type};base64,{b64_payload}"
        img_key = f"{doc_slug}_img_{len(extracted_images):03d}"
        content_hash = hashlib.sha256(b64_payload.encode("ascii")).hexdigest()
        extracted_images.append(
            ExtractedImage(
                image_key=img_key,
                alt_text=alt_raw,
                mime_type=mime_type,
                data_uri=data_uri,
                size_bytes=len(data_uri.encode("utf-8")),
                content_hash=content_hash,
            )
        )
        caption = ""
        if alt_raw.lower() not in _GENERIC_ALT_TEXTS and len(alt_raw) > 3:
            caption = f"\n[Diagram: {alt_raw}]\n"
        if keep_markers:
            return f"\n[[IMG:{img_key}]]{caption}"
        return caption

    segment = _MD_BASE64_IMG_RE.sub(_replace_and_record, segment)

    extra_raw = len(_RAW_BASE64_URI_RE.findall(segment))
    if extra_raw:
        base64_removed += extra_raw
        segment = _RAW_BASE64_URI_RE.sub("", segment)

    segment = _HTML_IMG_RE.sub(_replace_html_img, segment)
    segment = _BADGE_RE.sub("", segment)
    segment = _EMPTY_MD_IMG_RE.sub("", segment)
    segment = _HTML_COMMENT_RE.sub("", segment)
    segment = _HTML_TAG_RE.sub("", segment)

    # Remove markdown image links whose alt text is meaningless but keep clean captions
    def _clean_remaining_img(m: re.Match) -> str:
        alt = re.sub(r"\s+", " ", m.group(1)).strip()
        if alt.lower() not in _GENERIC_ALT_TEXTS and len(alt) > 3:
            return f"[Diagram: {alt}]"
        return ""

    segment = re.sub(r"!\[([^\]]*)\]\([^)]*\)", _clean_remaining_img, segment)

    # Clean navigation/page boilerplate line-by-line
    cleaned_lines = []
    for line in segment.splitlines():
        if _BOILERPLATE_LINE_RE.match(line):
            continue
        if _PDF_PAGE_LINE_RE.match(line):
            continue
        cleaned_lines.append(line.rstrip())
    segment = "\n".join(cleaned_lines)
    return segment, base64_removed


def clean_markdown_with_images(
    text: str,
    doc_slug: str = "doc",
    keep_markers: bool = True,
) -> tuple[str, list[ExtractedImage]]:
    """
    Clean markdown while preserving fenced code blocks and extracting base64 images.
    Returns (cleaned_text_with_optional_markers, list[ExtractedImage]).
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    lines = text.splitlines(keepends=True)
    out_parts: list[str] = []
    prose_buf: list[str] = []
    extracted_images: list[ExtractedImage] = []
    in_code = False

    for line in lines:
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            if not in_code:
                if prose_buf:
                    cleaned, _ = _clean_non_code_segment(
                        "".join(prose_buf), doc_slug, extracted_images, keep_markers
                    )
                    out_parts.append(cleaned)
                    prose_buf = []
                in_code = True
                out_parts.append(line)
            else:
                out_parts.append(line)
                in_code = False
            continue

        if in_code:
            out_parts.append(line)
        else:
            prose_buf.append(line)

    if prose_buf:
        cleaned, _ = _clean_non_code_segment(
            "".join(prose_buf), doc_slug, extracted_images, keep_markers
        )
        out_parts.append(cleaned)

    result = "\n".join(out_parts) if out_parts else ""
    # Normalize blank lines: 3+ newlines -> 2 newlines
    result = re.sub(r"\n{3,}", "\n\n", result).strip()
    return result, extracted_images


def clean_markdown(text: str) -> tuple[str, int]:
    """Backwards-compatible wrapper returning (cleaned_text_no_markers, base64_count)."""
    cleaned, images = clean_markdown_with_images(text, doc_slug="doc", keep_markers=False)
    return cleaned, len(images)


def assert_no_base64(text: str, context: str = "") -> None:
    """Safety guard: raise ValueError if any base64 image payload remains."""
    if "data:image/" in text.lower() and "base64," in text.lower():
        raise ValueError(f"Detected unstripped base64 image payload in text ({context}).")


def sha256_text(text: str) -> str:
    """Compute SHA-256 hex digest of whitespace-normalized text."""
    normalized = re.sub(r"\s+", " ", text).strip().lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
