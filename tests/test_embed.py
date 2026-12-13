"""Unit tests for the Cloudflare Workers AI embedding pipeline."""

from __future__ import annotations

import http.client
import json
from pathlib import Path
from typing import Any

import pytest

from rag_pipeline.embed import (
    EXPECTED_DIMENSIONS,
    HTTP_OK,
    build_vectorize_ndjson,
    fetch_embeddings,
    main,
)

HTTP_BAD_REQUEST = 400
EXPECTED_RECORDS = 2
BATCH_SIZE_TWO = 2
INVALID_BATCH_SIZE = 0


class DummyResponse:
    """Mock HTTP response for HTTPSConnection testing."""

    def __init__(self, status: int, body: dict[str, Any]) -> None:
        self.status = status
        self._raw = json.dumps(body).encode("utf-8")

    def read(self) -> bytes:
        return self._raw


class DummyConnection:
    """Mock HTTPSConnection for isolated unit testing."""

    def __init__(self, response: DummyResponse) -> None:
        self._response = response
        self.closed = False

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

    def getresponse(self) -> DummyResponse:
        return self._response

    def close(self) -> None:
        self.closed = True


def test_fetch_embeddings_success(monkeypatch: pytest.MonkeyPatch) -> None:
    vec = [0.1] * EXPECTED_DIMENSIONS
    dummy_resp = DummyResponse(HTTP_OK, {"result": {"data": [vec]}})
    dummy_conn = DummyConnection(dummy_resp)
    monkeypatch.setattr(http.client, "HTTPSConnection", lambda *a, **kw: dummy_conn)

    result = fetch_embeddings(["hello"], "acc-123", "cred-123")
    assert len(result) == 1
    assert len(result[0]) == EXPECTED_DIMENSIONS
    assert dummy_conn.closed is True


def test_fetch_embeddings_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    dummy_resp = DummyResponse(HTTP_BAD_REQUEST, {"errors": ["bad request"]})
    monkeypatch.setattr(
        http.client,
        "HTTPSConnection",
        lambda *a, **kw: DummyConnection(dummy_resp),
    )

    with pytest.raises(RuntimeError, match="status 400"):
        fetch_embeddings(["hello"], "acc-123", "cred-123")


def test_fetch_embeddings_count_mismatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vec = [0.1] * EXPECTED_DIMENSIONS
    dummy_resp = DummyResponse(HTTP_OK, {"result": {"data": [vec]}})
    monkeypatch.setattr(
        http.client,
        "HTTPSConnection",
        lambda *a, **kw: DummyConnection(dummy_resp),
    )

    with pytest.raises(ValueError, match="Vector count mismatch"):
        fetch_embeddings(["one", "two"], "acc-123", "cred-123")


def test_fetch_embeddings_bad_dimension(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dummy_resp = DummyResponse(HTTP_OK, {"result": {"data": [[0.1, 0.2]]}})
    monkeypatch.setattr(
        http.client,
        "HTTPSConnection",
        lambda *a, **kw: DummyConnection(dummy_resp),
    )

    with pytest.raises(ValueError, match="Invalid vector dimension"):
        fetch_embeddings(["hello"], "acc-123", "cred-123")


def test_fetch_embeddings_batches_multiple_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded_batches: list[list[str]] = []
    batch_markers = {
        "t1": 0.11,
        "t2": 0.12,
        "t3": 0.21,
        "t4": 0.22,
        "t5": 0.31,
    }

    class RecordingConnection(DummyConnection):
        def __init__(self) -> None:
            super().__init__(DummyResponse(HTTP_OK, {"result": {"data": []}}))

        def request(
            self,
            method: str,
            url: str,
            body: str | None = None,
            headers: dict[str, str] | None = None,
        ) -> None:
            super().request(method, url, body=body, headers=headers)
            assert body is not None
            batch_texts: list[str] = json.loads(body)["text"]
            recorded_batches.append(batch_texts)
            vectors = [
                [batch_markers[text]] * EXPECTED_DIMENSIONS for text in batch_texts
            ]
            self._response = DummyResponse(HTTP_OK, {"result": {"data": vectors}})

    monkeypatch.setattr(
        http.client,
        "HTTPSConnection",
        lambda *a, **kw: RecordingConnection(),
    )

    texts = ["t1", "t2", "t3", "t4", "t5"]
    expected_batches = [["t1", "t2"], ["t3", "t4"], ["t5"]]
    result = fetch_embeddings(texts, "acc-123", "cred-123", batch_size=BATCH_SIZE_TWO)

    assert recorded_batches == expected_batches
    assert len(result) == len(texts)
    assert [vec[0] for vec in result] == [batch_markers[t] for t in texts]
    assert all(len(vec) == EXPECTED_DIMENSIONS for vec in result)


def test_fetch_embeddings_empty_input_skips_http(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fail_if_called(*args: Any, **kwargs: Any) -> DummyConnection:
        pytest.fail("HTTPSConnection should not be called for empty input")

    monkeypatch.setattr(http.client, "HTTPSConnection", _fail_if_called)

    assert fetch_embeddings([], "acc-123", "cred-123") == []


def test_fetch_embeddings_invalid_batch_size() -> None:
    with pytest.raises(ValueError, match="batch_size"):
        fetch_embeddings(
            ["hello"], "acc-123", "cred-123", batch_size=INVALID_BATCH_SIZE
        )


def test_build_vectorize_ndjson_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        build_vectorize_ndjson(
            tmp_path / "missing.jsonl",
            tmp_path / "out.ndjson",
            "acc-123",
            "cred-123",
        )


def test_main_missing_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("CF_AI_CREDENTIAL", raising=False)
    with pytest.raises(SystemExit):
        main()


def test_main_end_to_end(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    input_file = tmp_path / "payload.jsonl"
    output_file = tmp_path / "vectors.ndjson"

    records = [
        {
            "id": "arch-000",
            "text": "Chunk 1",
            "metadata": {"source_file": "arch.md", "git_commit": "1234567"},
        },
        {
            "id": "arch-001",
            "text": "Chunk 2",
            "metadata": {"source_file": "arch.md", "git_commit": "1234567"},
        },
    ]
    input_file.write_text(
        "\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8"
    )

    vec = [0.25] * EXPECTED_DIMENSIONS
    monkeypatch.setattr(
        "rag_pipeline.embed.fetch_embeddings", lambda **kwargs: [vec, vec]
    )
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acc-123")
    monkeypatch.setenv("CF_AI_CREDENTIAL", "cred-123")
    monkeypatch.setenv("RAG_OUTPUT_FILE", str(input_file))
    monkeypatch.setenv("RAG_VECTORS_FILE", str(output_file))

    main()

    assert output_file.exists()
    out_lines = output_file.read_text(encoding="utf-8").splitlines()
    assert len(out_lines) == EXPECTED_RECORDS

    first = json.loads(out_lines[0])
    assert first["id"] == "arch-000"
    assert len(first["values"]) == EXPECTED_DIMENSIONS
    assert first["metadata"]["text"] == "Chunk 1"
    assert first["metadata"]["git_commit"] == "1234567"
