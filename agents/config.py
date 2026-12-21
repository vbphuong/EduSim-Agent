"""Shared configuration for EduSim-Agent LangGraph Multi-Agent system."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LLM_MODEL = os.getenv("AGENT_LLM_MODEL", "gpt-4o-mini")
DEFAULT_EVALUATOR_MODEL = os.getenv("EVALUATOR_LLM_MODEL", DEFAULT_LLM_MODEL)


def get_llm(model: str | None = None, temperature: float = 0.3) -> ChatOpenAI:
    """Create a configured ChatOpenAI client."""
    return ChatOpenAI(
        model=model or DEFAULT_LLM_MODEL,
        temperature=temperature,
    )


def get_mcp_connection_config() -> dict:
    """Return stdio connection config for langchain-mcp-adapters MultiServerMCPClient."""
    return {
        "edusim": {
            "transport": "stdio",
            "command": sys.executable,
            "args": ["-m", "mcp_server.server"],
            "cwd": str(REPO_ROOT),
        }
    }
