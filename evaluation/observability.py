"""Optional Langfuse observability helper (safe no-op when keys are not configured)."""
from __future__ import annotations

import os
from typing import Any

from dotenv import load_dotenv

load_dotenv()


def is_langfuse_enabled() -> bool:
    return bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))


def get_langfuse_callbacks(trace_name: str = "edusim-agent") -> list[Any]:
    """Return LangChain callbacks for Langfuse tracing when configured, else []."""
    if not is_langfuse_enabled():
        return []
    try:
        from langfuse.langchain import CallbackHandler  # type: ignore

        return [CallbackHandler()]
    except Exception:
        try:
            from langfuse.callback import CallbackHandler  # type: ignore

            return [CallbackHandler(trace_name=trace_name)]
        except Exception:
            return []
