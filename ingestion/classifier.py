"""Document-level difficulty classifier (Junior / Mid / Senior) with JSON cache."""
from __future__ import annotations

import json
import os
from typing import Optional

from openai import OpenAI

VALID_LEVELS = {"Junior", "Mid", "Senior"}


def heuristic_difficulty(title: str, topic: str, preview: str) -> str:
    """Fast rule-based fallback difficulty classifier."""
    blob = f"{title} {topic} {preview[:800]}".lower()
    if any(k in blob for k in [
        "distributed transaction", "saga", "two-phase commit", "pacelc", "cap theorem",
        "consistent hashing", "multi-account", "ontology", "failover resilience",
        "1.5 million cores", "750 petabytes", "titus", "model serving", "cost attribution",
        "event sourcing", "cqrs", "geohashing", "quadtree", "sharding", "federation",
    ]):
        return "Senior"
    if any(k in blob for k in [
        "what is system design", "osi model", "ip", "tcp and udp", "dns",
        "indexes", "normalization", "sql databases", "http", "oop", "ood",
        "deck of cards", "parking lot", "hash table", "lru cache",
    ]):
        return "Junior"
    return "Mid"


class DifficultyClassifier:
    def __init__(
        self,
        cache_path: str = "data/processed/difficulty_cache.json",
        model: str = "gpt-4o-mini",
        use_llm: bool = True,
    ):
        self.cache_path = cache_path
        self.model = model
        self.use_llm = use_llm
        self.cache: dict[str, str] = {}
        self._client: Optional[OpenAI] = None
        if os.path.exists(cache_path):
            try:
                with open(cache_path, encoding="utf-8") as f:
                    self.cache = json.load(f)
            except Exception:
                self.cache = {}

    def _get_client(self) -> OpenAI:
        if self._client is None:
            self._client = OpenAI()
        return self._client

    def save_cache(self) -> None:
        os.makedirs(os.path.dirname(self.cache_path), exist_ok=True)
        with open(self.cache_path, "w", encoding="utf-8") as f:
            json.dump(self.cache, f, indent=2, sort_keys=True)

    def classify(self, doc_key: str, title: str, topic: str, text: str) -> str:
        cached = self.cache.get(doc_key)
        if cached in VALID_LEVELS:
            return cached

        words = text.split()[:500]
        preview = " ".join(words)

        if not self.use_llm:
            level = heuristic_difficulty(title, topic, preview)
            self.cache[doc_key] = level
            return level

        try:
            client = self._get_client()
            resp = client.chat.completions.create(
                model=self.model,
                temperature=0,
                max_tokens=10,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Classify the System Design document difficulty into exactly one word: "
                            "Junior, Mid, or Senior. Reply with only that single word."
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"Topic: {topic}\nTitle: {title}\n\nExcerpt:\n{preview}",
                    },
                ],
            )
            raw = (resp.choices[0].message.content or "").strip().capitalize()
            level = raw if raw in VALID_LEVELS else heuristic_difficulty(title, topic, preview)
        except Exception:
            level = heuristic_difficulty(title, topic, preview)

        self.cache[doc_key] = level
        return level
