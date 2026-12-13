"""Unit tests for the Vectorize v2 stale vector pruner."""

from __future__ import annotations

import http.client
import json
import time as stdlib_time
from pathlib import Path
from typing import Any

import pytest

from rag_pipeline.prune import (
    HTTP_OK,
    MAX_RETRIES,
    RETRY_BACKOFF_SECONDS,
    delete_vector_ids,
    list_live_vector_ids,
    load_active_ids,
    main,
    prune_stale_vectors,
)

HTTP_BAD_REQUEST = 400
HTTP_GATEWAY_TIMEOUT = 504
DELETE_BATCH_SIZE_TWO = 2
INVALID_BATCH_SIZE = 0
EXPECTED_ACTIVE_COUNT = 2
EXPECTED_LIVE_COUNT = 3
EXPECTED_DELETED_COUNT = 3
SINGLE_ATTEMPT_COUNT = 1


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


def test_load_active_ids_valid(tmp_path: Path) -> None:
    payload = tmp_path / "payload.jsonl"
    payload.write_text(
        "\n".join(
            [
                json.dumps({"id": "chunk-a", "text": "one"}),
                "",
                json.dumps({"id": "chunk-b", "text": "two"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    ids = load_active_ids(payload)
    assert ids == {"chunk-a", "chunk-b"}
    assert len(ids) == EXPECTED_ACTIVE_COUNT


def test_load_active_ids_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_active_ids(tmp_path / "missing.jsonl")


def test_load_active_ids_empty_file_raises(tmp_path: Path) -> None:
    empty_payload = tmp_path / "empty.jsonl"
    empty_payload.write_text("\n   \n", encoding="utf-8")

    with pytest.raises(ValueError, match="no active vector IDs"):
        load_active_ids(empty_payload)


def test_list_live_vector_ids_pagination(monkeypatch: pytest.MonkeyPatch) -> None:
    requested_urls: list[str] = []

    class PaginatedConnection(DummyConnection):
        def __init__(self) -> None:
            super().__init__(DummyResponse(HTTP_OK, {}))

        def request(
            self,
            method: str,
            url: str,
            body: str | None = None,
            headers: dict[str, str] | None = None,
        ) -> None:
            super().request(method, url, body=body, headers=headers)
            requested_urls.append(url)
            if "cursor=" not in url:
                self._response = DummyResponse(
                    HTTP_OK,
                    {
                        "success": True,
                        "result": {
                            "vectors": [{"id": "vec-1"}, {"id": "vec-2"}],
                            "isTruncated": True,
                            "nextCursor": "cursor-page-2",
                        },
                    },
                )
            else:
                self._response = DummyResponse(
                    HTTP_OK,
                    {
                        "success": True,
                        "result": {
                            "vectors": [{"id": "vec-3"}],
                            "isTruncated": False,
                            "nextCursor": None,
                        },
                    },
                )

    monkeypatch.setattr(
        http.client,
        "HTTPSConnection",
        lambda *a, **kw: PaginatedConnection(),
    )

    live_ids = list_live_vector_ids("acc-123", "vraidaten-index", "cred-123")
    assert live_ids == {"vec-1", "vec-2", "vec-3"}
    assert len(live_ids) == EXPECTED_LIVE_COUNT
    assert "count=1000" in requested_urls[0]
    assert "cursor=cursor-page-2" in requested_urls[1]


def test_list_live_vector_ids_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    dummy_resp = DummyResponse(HTTP_BAD_REQUEST, {"success": False})
    monkeypatch.setattr(
        http.client,
        "HTTPSConnection",
        lambda *a, **kw: DummyConnection(dummy_resp),
    )

    with pytest.raises(RuntimeError, match="status 400"):
        list_live_vector_ids("acc-123", "vraidaten-index", "cred-123")


def test_list_live_vector_ids_retries_transient_504(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    attempts = 0

    class RetryThenOkConnection(DummyConnection):
        def __init__(self) -> None:
            super().__init__(DummyResponse(HTTP_GATEWAY_TIMEOUT, {"success": False}))

        def request(
            self,
            method: str,
            url: str,
            body: str | None = None,
            headers: dict[str, str] | None = None,
        ) -> None:
            nonlocal attempts
            super().request(method, url, body=body, headers=headers)
            attempts += 1
            if attempts == SINGLE_ATTEMPT_COUNT:
                self._response = DummyResponse(HTTP_GATEWAY_TIMEOUT, {"success": False})
            else:
                self._response = DummyResponse(
                    HTTP_OK,
                    {
                        "success": True,
                        "result": {
                            "vectors": [{"id": "vec-recovered"}],
                            "isTruncated": False,
                            "nextCursor": None,
                        },
                    },
                )

    monkeypatch.setattr(
        http.client,
        "HTTPSConnection",
        lambda *a, **kw: RetryThenOkConnection(),
    )
    monkeypatch.setattr(stdlib_time, "sleep", sleeps.append)

    live_ids = list_live_vector_ids("acc-123", "vraidaten-index", "cred-123")
    assert live_ids == {"vec-recovered"}
    assert sleeps == [RETRY_BACKOFF_SECONDS]


def test_list_live_vector_ids_exhausts_retries_on_persistent_504(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    dummy_resp = DummyResponse(HTTP_GATEWAY_TIMEOUT, {"success": False})
    monkeypatch.setattr(
        http.client,
        "HTTPSConnection",
        lambda *a, **kw: DummyConnection(dummy_resp),
    )
    monkeypatch.setattr(stdlib_time, "sleep", sleeps.append)

    with pytest.raises(RuntimeError, match="504"):
        list_live_vector_ids("acc-123", "vraidaten-index", "cred-123")

    assert len(sleeps) == MAX_RETRIES - SINGLE_ATTEMPT_COUNT


def test_list_live_vector_ids_does_not_retry_client_400(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    call_count = 0

    class CountingBadRequestConnection(DummyConnection):
        def __init__(self) -> None:
            super().__init__(DummyResponse(HTTP_BAD_REQUEST, {"success": False}))

        def request(
            self,
            method: str,
            url: str,
            body: str | None = None,
            headers: dict[str, str] | None = None,
        ) -> None:
            nonlocal call_count
            super().request(method, url, body=body, headers=headers)
            call_count += 1

    monkeypatch.setattr(
        http.client,
        "HTTPSConnection",
        lambda *a, **kw: CountingBadRequestConnection(),
    )
    monkeypatch.setattr(stdlib_time, "sleep", sleeps.append)

    with pytest.raises(RuntimeError, match="400"):
        list_live_vector_ids("acc-123", "vraidaten-index", "cred-123")

    assert sleeps == []
    assert call_count == SINGLE_ATTEMPT_COUNT


def test_delete_vector_ids_batches_in_sorted_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    deleted_batches: list[list[str]] = []

    class BatchDeleteConnection(DummyConnection):
        def __init__(self) -> None:
            super().__init__(DummyResponse(HTTP_OK, {"success": True}))

        def request(
            self,
            method: str,
            url: str,
            body: str | None = None,
            headers: dict[str, str] | None = None,
        ) -> None:
            super().request(method, url, body=body, headers=headers)
            assert method == "POST"
            assert url.endswith("/delete_by_ids")
            assert body is not None
            batch_ids: list[str] = json.loads(body)["ids"]
            deleted_batches.append(batch_ids)

    monkeypatch.setattr(
        http.client,
        "HTTPSConnection",
        lambda *a, **kw: BatchDeleteConnection(),
    )

    raw_ids = ["id-c", "id-a", "id-d", "id-b"]
    expected_batches = [["id-a", "id-b"], ["id-c", "id-d"]]
    deleted_count = delete_vector_ids(
        raw_ids,
        "acc-123",
        "vraidaten-index",
        "cred-123",
        batch_size=DELETE_BATCH_SIZE_TWO,
    )

    assert deleted_batches == expected_batches
    assert deleted_count == len(raw_ids)


def test_delete_vector_ids_empty_skips_http(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fail_if_called(*args: Any, **kwargs: Any) -> DummyConnection:
        pytest.fail("HTTPSConnection should not be called when ids list is empty")

    monkeypatch.setattr(http.client, "HTTPSConnection", _fail_if_called)

    assert delete_vector_ids([], "acc-123", "vraidaten-index", "cred-123") == 0


def test_delete_vector_ids_invalid_batch_size() -> None:
    with pytest.raises(ValueError, match="batch_size"):
        delete_vector_ids(
            ["id-1"],
            "acc-123",
            "vraidaten-index",
            "cred-123",
            batch_size=INVALID_BATCH_SIZE,
        )


def test_delete_vector_ids_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    dummy_resp = DummyResponse(HTTP_BAD_REQUEST, {"success": False})
    monkeypatch.setattr(
        http.client,
        "HTTPSConnection",
        lambda *a, **kw: DummyConnection(dummy_resp),
    )

    with pytest.raises(RuntimeError, match="status 400"):
        delete_vector_ids(["id-1"], "acc-123", "vraidaten-index", "cred-123")


def test_prune_stale_vectors_no_orphans(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    payload = tmp_path / "payload.jsonl"
    payload.write_text(
        json.dumps({"id": "active-1"}) + "\n" + json.dumps({"id": "active-2"}) + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "rag_pipeline.prune.list_live_vector_ids",
        lambda **kwargs: {"active-1", "active-2"},
    )

    def _fail_delete(**kwargs: Any) -> int:
        pytest.fail("delete_vector_ids should not be called when there are no orphans")

    monkeypatch.setattr("rag_pipeline.prune.delete_vector_ids", _fail_delete)

    removed = prune_stale_vectors(payload, "acc-123", "vraidaten-index", "cred-123")
    assert removed == 0


def test_prune_stale_vectors_deletes_orphans(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    payload = tmp_path / "payload.jsonl"
    payload.write_text(json.dumps({"id": "keep-1"}) + "\n", encoding="utf-8")

    monkeypatch.setattr(
        "rag_pipeline.prune.list_live_vector_ids",
        lambda **kwargs: {"keep-1", "stale-3", "stale-1", "stale-2"},
    )

    captured: dict[str, Any] = {}

    def _fake_delete(**kwargs: Any) -> int:
        captured["ids"] = kwargs["ids"]
        return len(kwargs["ids"])

    monkeypatch.setattr("rag_pipeline.prune.delete_vector_ids", _fake_delete)

    removed = prune_stale_vectors(payload, "acc-123", "vraidaten-index", "cred-123")
    assert removed == EXPECTED_DELETED_COUNT
    assert captured["ids"] == ["stale-1", "stale-2", "stale-3"]


def test_main_missing_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("CF_AI_CREDENTIAL", raising=False)

    with pytest.raises(SystemExit):
        main()


def test_main_end_to_end(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    payload = tmp_path / "payload.jsonl"
    payload.write_text(json.dumps({"id": "active-1"}) + "\n", encoding="utf-8")

    called_with: dict[str, Any] = {}

    def _fake_prune(**kwargs: Any) -> int:
        called_with.update(kwargs)
        return 1

    monkeypatch.setattr("rag_pipeline.prune.prune_stale_vectors", _fake_prune)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acc-999")
    monkeypatch.setenv("CF_AI_CREDENTIAL", "cred-999")
    monkeypatch.setenv("VECTORIZE_INDEX_NAME", "custom-index")
    monkeypatch.setenv("RAG_OUTPUT_FILE", str(payload))

    main()

    assert called_with == {
        "payload_path": payload,
        "account_id": "acc-999",
        "index_name": "custom-index",
        "cf_credential": "cred-999",
    }
