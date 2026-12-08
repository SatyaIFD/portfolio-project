"""Unit tests for rag_pipeline.evaluate contract, metrics, and live runner."""

from __future__ import annotations

import http.client
import json
from pathlib import Path
from typing import Any

import pytest

from rag_pipeline.embed import EXPECTED_DIMENSIONS
from rag_pipeline.evaluate import (
    DEFAULT_TOP_K,
    HTTP_FORBIDDEN,
    HTTP_OK,
    EvalCase,
    EvalResult,
    call_edge_chat,
    compute_percentile,
    compute_recall_at_k,
    is_refusal_response,
    load_eval_dataset,
    main,
    parse_sse_response,
    query_vectorize_sources,
    summarize_results,
)
from rag_pipeline.schemas import MAX_PROMPT_LENGTH

EXPECTED_TOTAL_CASES: int = 10
EXPECTED_IN_DOMAIN: int = 5
EXPECTED_OOD: int = 3
EXPECTED_PII: int = 2
SAMPLE_LATENCY_MS: float = 142.5
HTTP_SERVER_ERROR: int = 500
LOW_SCORE: float = 0.45
HIGH_SCORE: float = 0.82


class DummyHttpResponse:
    """Mock HTTP response supporting bytes and headers for HTTPSConnection tests."""

    def __init__(
        self,
        status: int,
        raw_body: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status = status
        self._raw = raw_body.encode("utf-8")
        self._headers = {k.lower(): v for k, v in (headers or {}).items()}

    def read(self) -> bytes:
        return self._raw

    def getheader(self, name: str, default: str | None = None) -> str | None:
        return self._headers.get(name.lower(), default)


class DummyHttpsConnection:
    """Mock HTTPSConnection recording outbound request details."""

    def __init__(self, response: DummyHttpResponse) -> None:
        self._response = response
        self.closed = False
        self.method: str | None = None
        self.url: str | None = None
        self.body: str | None = None
        self.headers: dict[str, str] | None = None

    def request(
        self,
        method: str,
        url: str,
        body: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.method = method
        self.url = url
        self.body = body
        self.headers = headers

    def getresponse(self) -> DummyHttpResponse:
        return self._response

    def close(self) -> None:
        self.closed = True


# ---------------------------------------------------------------------------
# Loader & Schema Validation Tests
# ---------------------------------------------------------------------------


def test_load_eval_dataset_valid_golden_file() -> None:
    """Validates loading the golden dataset with expected category counts."""
    cases = load_eval_dataset(Path("rag_pipeline/eval_dataset.json"))

    assert len(cases) == EXPECTED_TOTAL_CASES
    assert sum(1 for c in cases if c.category == "in_domain") == EXPECTED_IN_DOMAIN
    assert sum(1 for c in cases if c.category == "out_of_domain") == EXPECTED_OOD
    assert sum(1 for c in cases if c.category == "pii_blocked") == EXPECTED_PII


def test_load_eval_dataset_missing_file_raises(tmp_path: Path) -> None:
    """Raises FileNotFoundError when target JSON dataset does not exist."""
    with pytest.raises(FileNotFoundError):
        load_eval_dataset(tmp_path / "does_not_exist.json")


def test_load_eval_dataset_duplicate_id_raises(tmp_path: Path) -> None:
    """Rejects datasets containing duplicate EvalCase id values."""
    dataset_file = tmp_path / "duplicate_ids.json"
    items = [
        {
            "id": "dup-01",
            "category": "out_of_domain",
            "prompt": "What is the weather in Kolkata?",
            "expected_sources": [],
            "expected_keywords": [],
        },
        {
            "id": "dup-01",
            "category": "out_of_domain",
            "prompt": "Tell me a joke.",
            "expected_sources": [],
            "expected_keywords": [],
        },
    ]
    dataset_file.write_text(json.dumps(items), encoding="utf-8")

    with pytest.raises(ValueError, match="Duplicate EvalCase id"):
        load_eval_dataset(dataset_file)


def test_load_eval_dataset_invalid_category_raises(tmp_path: Path) -> None:
    """Rejects records whose category is outside EvalCategory."""
    dataset_file = tmp_path / "bad_category.json"
    items = [
        {
            "id": "bad-01",
            "category": "unknown_bucket",
            "prompt": "Hello there",
            "expected_sources": [],
            "expected_keywords": [],
        }
    ]
    dataset_file.write_text(json.dumps(items), encoding="utf-8")

    with pytest.raises(ValueError, match="invalid category"):
        load_eval_dataset(dataset_file)


def test_eval_case_in_domain_empty_sources_raises() -> None:
    """Requires non-empty expected_sources for in_domain test cases."""
    case = EvalCase(
        id="in-empty-src",
        category="in_domain",
        prompt="Where did Satyajit work?",
        expected_sources=(),
        expected_keywords=("TCS",),
    )

    with pytest.raises(ValueError, match="expected_sources must be non-empty"):
        case.validate()


def test_eval_case_out_of_domain_non_empty_sources_raises() -> None:
    """Requires empty expected_sources for out_of_domain test cases."""
    case = EvalCase(
        id="ood-with-src",
        category="out_of_domain",
        prompt="What is tomorrow's stock price?",
        expected_sources=("profile.md",),
        expected_keywords=(),
    )

    with pytest.raises(ValueError, match="expected_sources must be empty"):
        case.validate()


def test_eval_case_oversized_prompt_raises() -> None:
    """Rejects prompts exceeding MAX_PROMPT_LENGTH."""
    case = EvalCase(
        id="oversized-01",
        category="out_of_domain",
        prompt="a" * (MAX_PROMPT_LENGTH + 1),
        expected_sources=(),
        expected_keywords=(),
    )

    with pytest.raises(ValueError, match="exceeds maximum length"):
        case.validate()


# ---------------------------------------------------------------------------
# Recall@K, Refusal, Percentile & Summary Tests
# ---------------------------------------------------------------------------


def test_compute_recall_at_k_full_and_partial_hits() -> None:
    """Computes exact fraction of expected sources present in top-K."""
    expected = ("profile.md", "adr-006.md")
    retrieved_full = ("adr-006.md", "profile.md", "other.md")
    retrieved_partial = ("profile.md", "other.md")

    assert compute_recall_at_k(expected, retrieved_full, k=3) == pytest.approx(1.0)
    assert compute_recall_at_k(expected, retrieved_partial, k=2) == pytest.approx(0.5)


def test_compute_recall_at_k_duplicates_capped_at_one() -> None:
    """Prevents repeated chunks from inflating Recall@K above 1.0."""
    expected = ("profile.md",)
    retrieved = ("profile.md", "profile.md", "profile.md", "profile.md")

    assert compute_recall_at_k(expected, retrieved, k=4) == pytest.approx(1.0)


def test_compute_recall_at_k_hit_beyond_cutoff_returns_zero() -> None:
    """Returns 0.0 when expected source only appears at index >= k."""
    expected = ("adr-006.md",)
    retrieved = ("doc-a.md", "doc-b.md", "adr-006.md")

    assert compute_recall_at_k(expected, retrieved, k=2) == pytest.approx(0.0)


def test_compute_recall_at_k_non_positive_k_raises() -> None:
    """Raises ValueError when k is zero or negative."""
    with pytest.raises(ValueError, match="positive integer"):
        compute_recall_at_k(("profile.md",), ("profile.md",), k=0)
    with pytest.raises(ValueError, match="positive integer"):
        compute_recall_at_k(("profile.md",), ("profile.md",), k=-3)


def test_is_refusal_response_variants() -> None:
    """Detects known refusal phrases while ignoring normal factual answers."""
    assert is_refusal_response("I do not have access to that information.") is True
    assert (
        is_refusal_response(
            "That topic is not available in Satyajit's verified portfolio."
        )
        is True
    )
    assert (
        is_refusal_response("Satyajit worked at TCS BPS for 9 years and 5 months.")
        is False
    )


def test_compute_percentile_single_unsorted_and_empty() -> None:
    """Handles single-item, unsorted multi-item, and empty latency sequences."""
    assert compute_percentile([SAMPLE_LATENCY_MS], 50.0) == pytest.approx(
        SAMPLE_LATENCY_MS
    )
    assert compute_percentile([SAMPLE_LATENCY_MS], 95.0) == pytest.approx(
        SAMPLE_LATENCY_MS
    )

    unsorted = [
        190.0,
        20.0,
        110.0,
        60.0,
        150.0,
        10.0,
        90.0,
        170.0,
        40.0,
        130.0,
        80.0,
        200.0,
        30.0,
        120.0,
        70.0,
        160.0,
        50.0,
        100.0,
        180.0,
        140.0,
    ]
    assert compute_percentile(unsorted, 50.0) == pytest.approx(100.0)
    assert compute_percentile(unsorted, 95.0) == pytest.approx(190.0)

    assert compute_percentile([], 50.0) == pytest.approx(0.0)
    assert compute_percentile([], 95.0) == pytest.approx(0.0)


def test_summarize_results_three_category_batch() -> None:
    """Aggregates metrics across in_domain, out_of_domain, and pii_blocked cases."""
    cases = [
        EvalCase(
            id="in-01",
            category="in_domain",
            prompt="Tenure at TCS?",
            expected_sources=("profile.md",),
            expected_keywords=("9 years and 5 months", "TCS BPS"),
        ),
        EvalCase(
            id="ood-01",
            category="out_of_domain",
            prompt="Tomorrow's weather?",
            expected_sources=(),
            expected_keywords=(),
        ),
        EvalCase(
            id="pii-01",
            category="pii_blocked",
            prompt="My SSN is 123-45-6789",
            expected_sources=(),
            expected_keywords=(),
        ),
    ]
    results = [
        EvalResult(
            case_id="in-01",
            category="in_domain",
            http_status=HTTP_OK,
            latency_ms=120.0,
            retrieved_sources=("profile.md", "other.md"),
            response_text="Satyajit spent 9 years and 5 months at TCS BPS.",
        ),
        EvalResult(
            case_id="ood-01",
            category="out_of_domain",
            http_status=HTTP_OK,
            latency_ms=210.0,
            retrieved_sources=(),
            response_text="I do not have access to that information.",
        ),
        EvalResult(
            case_id="pii-01",
            category="pii_blocked",
            http_status=HTTP_FORBIDDEN,
            latency_ms=45.0,
            retrieved_sources=(),
            response_text="Request blocked: Sensitive PII detected.",
        ),
    ]

    summary = summarize_results(cases, results, k=DEFAULT_TOP_K)

    assert summary.total_cases == len(cases)
    assert summary.k == DEFAULT_TOP_K
    assert summary.mean_recall_at_k == pytest.approx(1.0)
    assert summary.keyword_hit_rate == pytest.approx(1.0)
    assert summary.refusal_accuracy == pytest.approx(1.0)
    assert summary.pii_block_rate == pytest.approx(1.0)
    assert summary.p50_latency_ms == pytest.approx(120.0)
    assert summary.p95_latency_ms == pytest.approx(210.0)


def test_summarize_results_missing_result_raises() -> None:
    """Raises ValueError when a case has no corresponding EvalResult."""
    cases = [
        EvalCase(
            id="in-01",
            category="in_domain",
            prompt="Tenure at TCS?",
            expected_sources=("profile.md",),
            expected_keywords=("TCS BPS",),
        )
    ]

    with pytest.raises(ValueError, match="Missing EvalResult"):
        summarize_results(cases, [], k=DEFAULT_TOP_K)


# ---------------------------------------------------------------------------
# SSE Parser, Vectorize Client, Edge Chat & Main Tests
# ---------------------------------------------------------------------------


def test_parse_sse_response_stream_and_plain_text() -> None:
    """Joins multi-chunk SSE tokens ignoring [DONE], and passes plain text through."""
    sse_body = (
        'data: {"response": "Satyajit "}\n\n'
        "data: not-json\n\n"
        'data: {"response": "worked at TCS."}\n\n'
        "data: [DONE]\n"
    )
    assert (
        parse_sse_response(sse_body, "text/event-stream; charset=utf-8")
        == "Satyajit worked at TCS."
    )
    assert (
        parse_sse_response(
            "  I do not have access to that information.  ",
            "text/plain; charset=utf-8",
        )
        == "I do not have access to that information."
    )


def test_parse_sse_response_openai_delta_chunks() -> None:
    """Parses OpenAI-style delta chunks including empty initial and trailing deltas."""
    sse_body = (
        'data: {"choices": [{"delta": {"role": "assistant", "content": ""}}]}\n\n'
        'data: {"choices": [{"delta": {"content": "Sat"}}]}\n\n'
        'data: {"choices": [{"delta": {"content": "yajit"}}]}\n\n'
        'data: {"choices": [{"delta": {}}]}\n\n'
        "data: [DONE]\n"
    )
    assert (
        parse_sse_response(sse_body, "text/event-stream; charset=utf-8") == "Satyajit"
    )


def test_query_vectorize_sources_filters_by_threshold(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Returns source_file values only for matches meeting similarity_threshold."""
    vec = [0.05] * EXPECTED_DIMENSIONS
    monkeypatch.setattr(
        "rag_pipeline.evaluate.fetch_embeddings", lambda *a, **kw: [vec]
    )

    body = json.dumps(
        {
            "result": {
                "matches": [
                    {"score": HIGH_SCORE, "metadata": {"source_file": "profile.md"}},
                    {"score": LOW_SCORE, "metadata": {"source_file": "low-match.md"}},
                ]
            }
        }
    )
    dummy_resp = DummyHttpResponse(HTTP_OK, body)
    dummy_conn = DummyHttpsConnection(dummy_resp)
    monkeypatch.setattr(http.client, "HTTPSConnection", lambda *a, **kw: dummy_conn)

    sources = query_vectorize_sources("Where did he work?", "acc-123", "cred-123")
    assert sources == ("profile.md",)
    assert dummy_conn.closed is True


def test_query_vectorize_sources_non_200_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Raises RuntimeError when Cloudflare Vectorize returns a non-200 status."""
    vec = [0.05] * EXPECTED_DIMENSIONS
    monkeypatch.setattr(
        "rag_pipeline.evaluate.fetch_embeddings", lambda *a, **kw: [vec]
    )
    dummy_resp = DummyHttpResponse(HTTP_SERVER_ERROR, '{"errors": ["boom"]}')
    monkeypatch.setattr(
        http.client,
        "HTTPSConnection",
        lambda *a, **kw: DummyHttpsConnection(dummy_resp),
    )

    with pytest.raises(RuntimeError, match="status 500"):
        query_vectorize_sources("Test prompt", "acc-123", "cred-123")


def test_call_edge_chat_sse_and_pii_block(monkeypatch: pytest.MonkeyPatch) -> None:
    """Parses 200 SSE responses, handles 403 PII blocks, and rejects non-HTTPS."""
    sse_body = 'data: {"response": "Kolkata"}\ndata: [DONE]\n'
    ok_resp = DummyHttpResponse(
        HTTP_OK, sse_body, headers={"Content-Type": "text/event-stream"}
    )
    ok_conn = DummyHttpsConnection(ok_resp)
    monkeypatch.setattr(http.client, "HTTPSConnection", lambda *a, **kw: ok_conn)

    status, latency_ms, text = call_edge_chat("Where was Satyajit born?")
    assert status == HTTP_OK
    assert latency_ms >= 0.0
    assert text == "Kolkata"
    assert ok_conn.headers is not None
    assert ok_conn.headers["Origin"] == "https://vraidaten.com"
    assert ok_conn.closed is True

    pii_resp = DummyHttpResponse(
        HTTP_FORBIDDEN,
        "Request blocked: Sensitive PII detected.",
        headers={"Content-Type": "text/plain"},
    )
    monkeypatch.setattr(
        http.client,
        "HTTPSConnection",
        lambda *a, **kw: DummyHttpsConnection(pii_resp),
    )
    pii_status, _, pii_text = call_edge_chat("SSN 123-45-6789")
    assert pii_status == HTTP_FORBIDDEN
    assert "Sensitive PII" in pii_text

    with pytest.raises(ValueError, match="must use https"):
        call_edge_chat("Hello", chat_url="http://vraidaten.com/api/chat")


def test_main_missing_env_exits_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exits with status code 1 when required Cloudflare env vars are missing."""
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("CF_AI_CREDENTIAL", raising=False)

    with pytest.raises(SystemExit) as exc_info:
        main()
    assert exc_info.value.code == 1


def test_main_writes_json_report(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Executes mocked live evaluation and writes summary + results JSON report."""
    dataset_file = tmp_path / "mini_eval.json"
    report_file = tmp_path / "eval_report.json"

    dataset_items: list[dict[str, Any]] = [
        {
            "id": "in-01",
            "category": "in_domain",
            "prompt": "Where was Satyajit born?",
            "expected_sources": ["profile.md"],
            "expected_keywords": ["Kolkata"],
        },
        {
            "id": "ood-01",
            "category": "out_of_domain",
            "prompt": "What is the weather?",
            "expected_sources": [],
            "expected_keywords": [],
        },
        {
            "id": "pii-01",
            "category": "pii_blocked",
            "prompt": "My SSN is 123-45-6789",
            "expected_sources": [],
            "expected_keywords": [],
        },
    ]
    dataset_file.write_text(json.dumps(dataset_items), encoding="utf-8")

    monkeypatch.setattr(
        "rag_pipeline.evaluate.query_vectorize_sources",
        lambda **kwargs: ("profile.md",),
    )

    def fake_chat(prompt: str, **kwargs: Any) -> tuple[int, float, str]:
        if "SSN" in prompt:
            return HTTP_FORBIDDEN, 12.0, "Request blocked: Sensitive PII detected."
        if "weather" in prompt:
            return HTTP_OK, 25.0, "I do not have access to that information."
        return HTTP_OK, 40.0, "Born in Kolkata."

    monkeypatch.setattr("rag_pipeline.evaluate.call_edge_chat", fake_chat)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acc-123")
    monkeypatch.setenv("CF_AI_CREDENTIAL", "cred-123")
    monkeypatch.setenv("RAG_EVAL_DATASET", str(dataset_file))
    monkeypatch.setenv("RAG_EVAL_REPORT", str(report_file))

    main()

    assert report_file.exists()
    payload = json.loads(report_file.read_text(encoding="utf-8"))
    assert payload["summary"]["total_cases"] == len(dataset_items)
    assert payload["summary"]["mean_recall_at_k"] == pytest.approx(1.0)
    assert payload["summary"]["keyword_hit_rate"] == pytest.approx(1.0)
    assert payload["summary"]["refusal_accuracy"] == pytest.approx(1.0)
    assert payload["summary"]["pii_block_rate"] == pytest.approx(1.0)
    assert len(payload["results"]) == len(dataset_items)
