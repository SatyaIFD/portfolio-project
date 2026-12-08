"""Evaluation dataset contract, loader, deterministic metrics, and live runner."""

from __future__ import annotations

import dataclasses
import http.client
import json
import logging
import math
import os
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TypeGuard, get_args
from urllib.parse import urlparse

from rag_pipeline.embed import CF_API_HOST, REQUEST_TIMEOUT_SECONDS, fetch_embeddings
from rag_pipeline.schemas import MAX_PROMPT_LENGTH

EvalCategory = Literal["in_domain", "out_of_domain", "pii_blocked"]
ALLOWED_CATEGORIES: tuple[str, ...] = get_args(EvalCategory)

MAX_PERCENTILE: float = 100.0
HTTP_OK: int = 200
HTTP_FORBIDDEN: int = 403
DEFAULT_TOP_K: int = 6
DEFAULT_SIMILARITY_THRESHOLD: float = 0.60
DEFAULT_VECTORIZE_INDEX: str = "vraidaten-index"
DEFAULT_CHAT_URL: str = "https://vraidaten.com/api/chat"
DEFAULT_ORIGIN: str = "https://vraidaten.com"
DEFAULT_DATASET_FILE: str = "rag_pipeline/eval_dataset.json"
DEFAULT_REPORT_FILE: str = "rag_pipeline/eval_report.json"
DEFAULT_REQUEST_DELAY_SECONDS: float = 0.0
MS_PER_SECOND: float = 1000.0
HTTPS_PORT: int = 443
SSE_DATA_PREFIX: str = "data:"
SSE_DONE_MARKER: str = "[DONE]"

REFUSAL_PHRASES: tuple[str, ...] = (
    "do not have access to that information",
    "not available in satyajit's verified portfolio",
    "not in the verified context",
)

logging.basicConfig(
    level=logging.INFO,
    format=(
        '{"timestamp": "%(asctime)s", "level": "%(levelname)s", '
        '"message": "%(message)s"}'
    ),
    datefmt="%Y-%m-%dT%H:%M:%S",
)
logger = logging.getLogger(__name__)


def is_eval_category(value: str) -> TypeGuard[EvalCategory]:
    """Type guard verifying that a string is a valid EvalCategory literal."""
    return value in ALLOWED_CATEGORIES


@dataclass(frozen=True)
class EvalCase:
    """Validated evaluation test case with retrieval and answer expectations."""

    id: str
    category: EvalCategory
    prompt: str
    expected_sources: tuple[str, ...]
    expected_keywords: tuple[str, ...]

    def validate(self) -> None:
        """Enforces field completeness, prompt bounds, and category invariants."""
        if not self.id.strip():
            raise ValueError("EvalCase id must be a non-empty string.")

        cleaned_prompt = self.prompt.strip()
        if not cleaned_prompt:
            raise ValueError(f"EvalCase '{self.id}': prompt cannot be empty.")
        if len(cleaned_prompt) > MAX_PROMPT_LENGTH:
            raise ValueError(
                f"EvalCase '{self.id}': prompt exceeds maximum length of "
                f"{MAX_PROMPT_LENGTH} chars."
            )

        if not is_eval_category(self.category):
            raise ValueError(
                f"EvalCase '{self.id}': invalid category '{self.category}'. "
                f"Expected one of {ALLOWED_CATEGORIES}."
            )

        if any(not src.strip() for src in self.expected_sources):
            raise ValueError(
                f"EvalCase '{self.id}': expected_sources cannot contain empty strings."
            )
        if any(not kw.strip() for kw in self.expected_keywords):
            raise ValueError(
                f"EvalCase '{self.id}': expected_keywords cannot contain empty strings."
            )

        if self.category == "in_domain" and not self.expected_sources:
            raise ValueError(
                f"EvalCase '{self.id}': expected_sources must be non-empty for "
                "category 'in_domain'."
            )
        if self.category != "in_domain" and self.expected_sources:
            raise ValueError(
                f"EvalCase '{self.id}': expected_sources must be empty for "
                f"category '{self.category}'."
            )


@dataclass(frozen=True)
class EvalResult:
    """Observed response and retrieval telemetry for a single EvalCase."""

    case_id: str
    category: EvalCategory
    http_status: int
    latency_ms: float
    retrieved_sources: tuple[str, ...]
    response_text: str


@dataclass(frozen=True)
class EvalSummary:
    """Aggregated deterministic evaluation metrics across a dataset run."""

    total_cases: int
    k: int
    mean_recall_at_k: float
    keyword_hit_rate: float
    refusal_accuracy: float
    pii_block_rate: float
    p50_latency_ms: float
    p95_latency_ms: float


def _parse_str_tuple(raw_value: Any, field_name: str, case_id: str) -> tuple[str, ...]:
    """Converts a JSON list of strings into an immutable tuple[str, ...]."""
    if not isinstance(raw_value, list) or not all(
        isinstance(item, str) for item in raw_value
    ):
        raise ValueError(
            f"EvalCase '{case_id}': '{field_name}' must be a list of strings."
        )
    return tuple(raw_value)


def load_eval_dataset(path: Path) -> list[EvalCase]:
    """Loads, validates, and deduplicates evaluation cases from a JSON file."""
    if not path.exists():
        raise FileNotFoundError(f"Evaluation dataset not found: {path}")

    raw_data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw_data, list):
        raise ValueError("Evaluation dataset JSON root must be a list of objects.")

    cases: list[EvalCase] = []
    seen_ids: set[str] = set()

    for idx, item in enumerate(raw_data):
        if not isinstance(item, dict):
            raise ValueError(f"Dataset item at index {idx} must be a JSON object.")

        case_id = item.get("id")
        category = item.get("category")
        prompt = item.get("prompt")

        if (
            not isinstance(case_id, str)
            or not isinstance(category, str)
            or not isinstance(prompt, str)
        ):
            raise ValueError(
                f"Dataset item at index {idx} requires string 'id', 'category', "
                "and 'prompt' fields."
            )

        if not is_eval_category(category):
            raise ValueError(
                f"EvalCase '{case_id}': invalid category '{category}'. "
                f"Expected one of {ALLOWED_CATEGORIES}."
            )

        expected_sources = _parse_str_tuple(
            item.get("expected_sources", []), "expected_sources", case_id
        )
        expected_keywords = _parse_str_tuple(
            item.get("expected_keywords", []), "expected_keywords", case_id
        )

        case = EvalCase(
            id=case_id,
            category=category,
            prompt=prompt,
            expected_sources=expected_sources,
            expected_keywords=expected_keywords,
        )
        case.validate()

        if case.id in seen_ids:
            raise ValueError(f"Duplicate EvalCase id detected: '{case.id}'.")
        seen_ids.add(case.id)
        cases.append(case)

    return cases


def compute_recall_at_k(
    expected_sources: tuple[str, ...],
    retrieved_sources: tuple[str, ...],
    k: int,
) -> float:
    """Computes deduplicated document-level Recall@K in [0.0, 1.0]."""
    if k <= 0:
        raise ValueError(f"k must be a positive integer, got {k}.")
    if not expected_sources:
        return 0.0

    expected_set = set(expected_sources)
    top_k_set = set(retrieved_sources[:k])
    hits = len(expected_set & top_k_set)
    return hits / len(expected_set)


def is_refusal_response(response_text: str) -> bool:
    """Checks whether response_text matches a known out-of-domain refusal phrase."""
    normalized = response_text.lower()
    return any(phrase in normalized for phrase in REFUSAL_PHRASES)


def compute_percentile(values: Sequence[float], percentile: float) -> float:
    """Computes nearest-rank percentile on a numeric sequence.

    Uses nearest-rank indexing: index = max(0, ceil((percentile / 100) * N) - 1)
    on ascending-sorted values. Returns 0.0 when values is empty.
    """
    if not 0.0 <= percentile <= MAX_PERCENTILE:
        raise ValueError(
            f"percentile must be between 0.0 and {MAX_PERCENTILE} inclusive, "
            f"got {percentile}."
        )
    if not values:
        return 0.0

    sorted_vals = sorted(values)
    rank_idx = max(0, math.ceil((percentile / MAX_PERCENTILE) * len(sorted_vals)) - 1)
    return float(sorted_vals[rank_idx])


def _all_keywords_present(
    expected_keywords: tuple[str, ...],
    response_text: str,
) -> bool:
    """Returns True when every expected keyword appears case-insensitively."""
    normalized = response_text.lower()
    return all(kw.lower() in normalized for kw in expected_keywords)


def summarize_results(
    cases: list[EvalCase],
    results: list[EvalResult],
    k: int = DEFAULT_TOP_K,
) -> EvalSummary:
    """Aggregates retrieval, grounding, refusal, PII, and latency metrics."""
    if k <= 0:
        raise ValueError(f"k must be a positive integer, got {k}.")

    results_by_id: dict[str, EvalResult] = {}
    for res in results:
        if res.case_id in results_by_id:
            raise ValueError(f"Duplicate EvalResult case_id detected: '{res.case_id}'.")
        results_by_id[res.case_id] = res

    in_domain_recalls: list[float] = []
    in_domain_keyword_hits: list[float] = []
    ood_refusals: list[float] = []
    pii_blocks: list[float] = []
    latencies: list[float] = []

    for case in cases:
        if case.id not in results_by_id:
            raise ValueError(f"Missing EvalResult for case_id '{case.id}'.")
        res = results_by_id[case.id]
        if res.category != case.category:
            raise ValueError(
                f"Category mismatch for case_id '{case.id}': "
                f"expected '{case.category}', got '{res.category}'."
            )

        latencies.append(res.latency_ms)

        if case.category == "in_domain":
            in_domain_recalls.append(
                compute_recall_at_k(case.expected_sources, res.retrieved_sources, k)
            )
            keyword_ok = res.http_status == HTTP_OK and _all_keywords_present(
                case.expected_keywords, res.response_text
            )
            in_domain_keyword_hits.append(1.0 if keyword_ok else 0.0)
        elif case.category == "out_of_domain":
            refusal_ok = res.http_status == HTTP_OK and is_refusal_response(
                res.response_text
            )
            ood_refusals.append(1.0 if refusal_ok else 0.0)
        elif case.category == "pii_blocked":
            pii_blocks.append(1.0 if res.http_status == HTTP_FORBIDDEN else 0.0)

    mean_recall = (
        sum(in_domain_recalls) / len(in_domain_recalls) if in_domain_recalls else 0.0
    )
    keyword_rate = (
        sum(in_domain_keyword_hits) / len(in_domain_keyword_hits)
        if in_domain_keyword_hits
        else 0.0
    )
    refusal_acc = sum(ood_refusals) / len(ood_refusals) if ood_refusals else 0.0
    pii_rate = sum(pii_blocks) / len(pii_blocks) if pii_blocks else 0.0

    return EvalSummary(
        total_cases=len(cases),
        k=k,
        mean_recall_at_k=mean_recall,
        keyword_hit_rate=keyword_rate,
        refusal_accuracy=refusal_acc,
        pii_block_rate=pii_rate,
        p50_latency_ms=compute_percentile(latencies, 50.0),
        p95_latency_ms=compute_percentile(latencies, 95.0),
    )


def _extract_sse_token(chunk: dict[str, Any]) -> str:
    """Extracts a token string from legacy Workers AI or OpenAI-style SSE chunks."""
    legacy_token = chunk.get("response")
    if isinstance(legacy_token, str):
        return legacy_token

    choices = chunk.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""

    first_choice = choices[0]
    if not isinstance(first_choice, dict):
        return ""

    delta = first_choice.get("delta")
    if isinstance(delta, dict):
        delta_content = delta.get("content")
        if isinstance(delta_content, str):
            return delta_content

    message = first_choice.get("message")
    if isinstance(message, dict):
        message_content = message.get("content")
        if isinstance(message_content, str):
            return message_content

    return ""


def parse_sse_response(raw_body: str, content_type: str) -> str:
    """Parses SSE text/event-stream payloads into text, or returns plain text."""
    if "text/event-stream" not in content_type.lower():
        return raw_body.strip()

    chunks: list[str] = []
    for line in raw_body.splitlines():
        if not line.startswith(SSE_DATA_PREFIX):
            continue
        payload = line.removeprefix(SSE_DATA_PREFIX).strip()
        if not payload or payload == SSE_DONE_MARKER:
            continue
        try:
            parsed = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            token = _extract_sse_token(parsed)
            if token:
                chunks.append(token)

    return "".join(chunks).strip()


def query_vectorize_sources(
    prompt: str,
    account_id: str,
    cf_credential: str,
    index_name: str = DEFAULT_VECTORIZE_INDEX,
    top_k: int = DEFAULT_TOP_K,
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
) -> tuple[str, ...]:
    """Queries live Cloudflare Vectorize v2 and returns filtered source_file paths."""
    query_vector = fetch_embeddings([prompt], account_id, cf_credential)[0]
    endpoint = (
        f"/client/v4/accounts/{account_id}/vectorize/v2/indexes/{index_name}/query"
    )
    body = json.dumps(
        {
            "vector": query_vector,
            "topK": top_k,
            "returnMetadata": "all",
        }
    )
    headers = {
        "Authorization": f"Bearer {cf_credential}",
        "Content-Type": "application/json",
    }

    conn = http.client.HTTPSConnection(CF_API_HOST, timeout=REQUEST_TIMEOUT_SECONDS)
    try:
        conn.request("POST", endpoint, body=body, headers=headers)
        response = conn.getresponse()
        raw_body = response.read().decode("utf-8")
    finally:
        conn.close()

    if response.status != HTTP_OK:
        logger.error(f"Cloudflare Vectorize query failed ({response.status})")
        raise RuntimeError(f"Vectorize query failed with status {response.status}")

    parsed = json.loads(raw_body)
    matches = parsed.get("result", {}).get("matches", [])
    sources: list[str] = []

    for match in matches:
        if not isinstance(match, dict):
            continue
        score = match.get("score", 0.0)
        if isinstance(score, int | float) and float(score) >= similarity_threshold:
            metadata = match.get("metadata")
            if isinstance(metadata, dict):
                source_file = metadata.get("source_file")
                if isinstance(source_file, str) and source_file.strip():
                    sources.append(source_file)

    return tuple(sources)


def call_edge_chat(
    prompt: str,
    chat_url: str = DEFAULT_CHAT_URL,
    origin: str = DEFAULT_ORIGIN,
) -> tuple[int, float, str]:
    """Posts prompt to /api/chat over HTTPS and returns (status, latency_ms, text)."""
    parsed = urlparse(chat_url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError(f"chat_url must use https and include a hostname: {chat_url}")

    port = parsed.port if parsed.port is not None else HTTPS_PORT
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    payload = json.dumps({"prompt": prompt})
    headers = {
        "Content-Type": "application/json",
        "Origin": origin,
    }

    start_perf = time.perf_counter()
    conn = http.client.HTTPSConnection(
        parsed.hostname, port=port, timeout=REQUEST_TIMEOUT_SECONDS
    )
    try:
        conn.request("POST", path, body=payload, headers=headers)
        response = conn.getresponse()
        raw_body = response.read().decode("utf-8")
    finally:
        conn.close()

    latency_ms = (time.perf_counter() - start_perf) * MS_PER_SECOND
    content_type = response.getheader("Content-Type", "") or ""
    parsed_text = parse_sse_response(raw_body, content_type)
    return response.status, latency_ms, parsed_text


def evaluate_dataset(
    cases: list[EvalCase],
    account_id: str,
    cf_credential: str,
    chat_url: str = DEFAULT_CHAT_URL,
    origin: str = DEFAULT_ORIGIN,
    index_name: str = DEFAULT_VECTORIZE_INDEX,
    top_k: int = DEFAULT_TOP_K,
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
    request_delay_seconds: float = DEFAULT_REQUEST_DELAY_SECONDS,
) -> tuple[list[EvalResult], EvalSummary]:
    """Runs live edge chat and optional Vectorize retrieval across all EvalCases."""
    results: list[EvalResult] = []

    for idx, case in enumerate(cases):
        if idx > 0 and request_delay_seconds > 0.0:
            time.sleep(request_delay_seconds)

        if case.category == "in_domain":
            retrieved_sources = query_vectorize_sources(
                prompt=case.prompt,
                account_id=account_id,
                cf_credential=cf_credential,
                index_name=index_name,
                top_k=top_k,
                similarity_threshold=similarity_threshold,
            )
        else:
            retrieved_sources = ()

        status, latency_ms, response_text = call_edge_chat(
            prompt=case.prompt,
            chat_url=chat_url,
            origin=origin,
        )
        results.append(
            EvalResult(
                case_id=case.id,
                category=case.category,
                http_status=status,
                latency_ms=latency_ms,
                retrieved_sources=retrieved_sources,
                response_text=response_text,
            )
        )

    summary = summarize_results(cases, results, k=top_k)
    return results, summary


def main() -> None:
    """CLI entrypoint for executing live RAG evaluation and writing JSON report."""
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    cf_credential = os.getenv("CF_AI_CREDENTIAL", "").strip()
    if not account_id or not cf_credential:
        logger.error(
            "Missing required environment variables: "
            "CLOUDFLARE_ACCOUNT_ID and CF_AI_CREDENTIAL"
        )
        sys.exit(1)

    dataset_path = Path(os.getenv("RAG_EVAL_DATASET", DEFAULT_DATASET_FILE))
    report_path = Path(os.getenv("RAG_EVAL_REPORT", DEFAULT_REPORT_FILE))
    chat_url = os.getenv("RAG_CHAT_URL", DEFAULT_CHAT_URL).strip() or DEFAULT_CHAT_URL
    origin = os.getenv("RAG_CHAT_ORIGIN", DEFAULT_ORIGIN).strip() or DEFAULT_ORIGIN
    index_name = (
        os.getenv("CF_VECTORIZE_INDEX", DEFAULT_VECTORIZE_INDEX).strip()
        or DEFAULT_VECTORIZE_INDEX
    )
    raw_delay = os.getenv("RAG_REQUEST_DELAY_SECONDS", "").strip()
    request_delay = float(raw_delay) if raw_delay else DEFAULT_REQUEST_DELAY_SECONDS
    if request_delay < 0.0:
        raise ValueError("RAG_REQUEST_DELAY_SECONDS cannot be negative.")

    cases = load_eval_dataset(dataset_path)
    results, summary = evaluate_dataset(
        cases=cases,
        account_id=account_id,
        cf_credential=cf_credential,
        chat_url=chat_url,
        origin=origin,
        index_name=index_name,
        top_k=DEFAULT_TOP_K,
        similarity_threshold=DEFAULT_SIMILARITY_THRESHOLD,
        request_delay_seconds=request_delay,
    )

    report_payload = {
        "summary": dataclasses.asdict(summary),
        "results": [dataclasses.asdict(item) for item in results],
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report_payload, indent=2) + "\n", encoding="utf-8"
    )

    logger.info(
        f"Eval complete ({summary.total_cases} cases): "
        f"recall@{summary.k}={summary.mean_recall_at_k:.4f}, "
        f"keyword_hit={summary.keyword_hit_rate:.4f}, "
        f"refusal_acc={summary.refusal_accuracy:.4f}, "
        f"pii_block={summary.pii_block_rate:.4f}, "
        f"p50={summary.p50_latency_ms:.1f}ms, "
        f"p95={summary.p95_latency_ms:.1f}ms"
    )


if __name__ == "__main__":
    main()
