"""OpenAI batched embedding wrapper with base64 safety check and retry."""
from __future__ import annotations

import time
from typing import Sequence

from openai import OpenAI

from ingestion.cleaner import assert_no_base64


class OpenAIEmbedder:
    def __init__(
        self,
        model: str = "text-embedding-3-small",
        batch_size: int = 100,
        max_retries: int = 5,
    ):
        self.model = model
        self.batch_size = batch_size
        self.max_retries = max_retries
        self.client = OpenAI()

    def embed_texts(self, texts: Sequence[str], label: str = "") -> list[list[float]]:
        """Embed a sequence of clean texts in batches. Guaranteed free of base64 images."""
        if not texts:
            return []

        # Hard safety check BEFORE calling OpenAI API
        for idx, t in enumerate(texts):
            assert_no_base64(t, context=f"{label}#chunk_{idx}")

        vectors: list[list[float]] = []
        total = len(texts)
        for start in range(0, total, self.batch_size):
            batch = list(texts[start:start + self.batch_size])
            for attempt in range(1, self.max_retries + 1):
                try:
                    resp = self.client.embeddings.create(
                        model=self.model,
                        input=batch,
                    )
                    # Preserve input order
                    data_sorted = sorted(resp.data, key=lambda d: d.index)
                    vectors.extend(d.embedding for d in data_sorted)
                    break
                except Exception as exc:
                    if attempt == self.max_retries:
                        raise RuntimeError(
                            f"OpenAI embedding failed after {self.max_retries} attempts: {exc}"
                        ) from exc
                    wait_s = min(30.0, 2.0 ** attempt)
                    print(f"  [embed retry {attempt}/{self.max_retries}] {exc} -> sleep {wait_s:.1f}s")
                    time.sleep(wait_s)

        if len(vectors) != total:
            raise RuntimeError(f"Expected {total} embeddings, got {len(vectors)}")
        return vectors
