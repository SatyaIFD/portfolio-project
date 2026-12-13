"""Stale vector pruner for Cloudflare Vectorize v2 indexes."""

from __future__ import annotations

import http.client
import json
import logging
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

DEFAULT_INPUT_FILE = "rag_pipeline/vectorize_payload.jsonl"
DEFAULT_INDEX_NAME = "vraidaten-index"
CF_API_HOST = "api.cloudflare.com"
HTTP_OK = 200
REQUEST_TIMEOUT_SECONDS = 30
RETRYABLE_HTTP_STATUSES = frozenset({429, 502, 503, 504})
MAX_RETRIES = 3
RETRY_BACKOFF_SECONDS = 2.0
BACKOFF_BASE = 2
DEFAULT_LIST_PAGE_SIZE = 1000
DEFAULT_DELETE_BATCH_SIZE = 100

logging.basicConfig(
    level=logging.INFO,
    format=(
        '{"timestamp": "%(asctime)s", "level": "%(levelname)s", '
        '"message": "%(message)s"}'
    ),
    datefmt="%Y-%m-%dT%H:%M:%S",
)
logger = logging.getLogger(__name__)


def _request_json(
    method: str,
    endpoint: str,
    cf_credential: str,
    body: str | None = None,
) -> dict[str, object]:
    """Executes a JSON request against the Cloudflare REST API with retries."""
    headers = {
        "Authorization": f"Bearer {cf_credential}",
        "Content-Type": "application/json",
    }

    for attempt in range(1, MAX_RETRIES + 1):
        conn = http.client.HTTPSConnection(CF_API_HOST, timeout=REQUEST_TIMEOUT_SECONDS)
        try:
            conn.request(method, endpoint, body=body, headers=headers)
            response = conn.getresponse()
            raw_body = response.read().decode("utf-8")
        finally:
            conn.close()

        if response.status == HTTP_OK:
            parsed: dict[str, object] = json.loads(raw_body)
            if parsed.get("success") is False:
                logger.error(f"Cloudflare API unsuccessful response: {raw_body}")
                raise RuntimeError("Cloudflare API returned success=false")
            return parsed

        if response.status in RETRYABLE_HTTP_STATUSES and attempt < MAX_RETRIES:
            delay = RETRY_BACKOFF_SECONDS * (BACKOFF_BASE ** (attempt - 1))
            logger.warning(
                f"Retryable Cloudflare status {response.status} on attempt "
                f"{attempt}/{MAX_RETRIES}; sleeping {delay}s before retry."
            )
            time.sleep(delay)
            continue

        logger.error(f"Cloudflare API error ({response.status}): {raw_body}")
        raise RuntimeError(f"Cloudflare request failed with status {response.status}")

    raise RuntimeError("Cloudflare request failed after exhausting retries")


def load_active_ids(payload_path: Path) -> set[str]:
    """Loads active chunk IDs from a JSONL payload file."""
    if not payload_path.exists():
        logger.error(f"Payload file not found: {payload_path}")
        raise FileNotFoundError(f"{payload_path} does not exist.")

    active_ids: set[str] = set()
    for raw_line in payload_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        record = json.loads(line)
        active_ids.add(str(record["id"]))

    if not active_ids:
        raise ValueError(
            f"Refusing to prune: no active vector IDs found in {payload_path}"
        )

    return active_ids


def list_live_vector_ids(
    account_id: str,
    index_name: str,
    cf_credential: str,
) -> set[str]:
    """Lists all vector IDs currently stored in a Vectorize v2 index."""
    live_ids: set[str] = set()
    cursor: str | None = None
    base_endpoint = (
        f"/client/v4/accounts/{account_id}/vectorize/v2/indexes/{index_name}/list"
    )

    while True:
        params: dict[str, str | int] = {"count": DEFAULT_LIST_PAGE_SIZE}
        if cursor:
            params["cursor"] = cursor
        endpoint = f"{base_endpoint}?{urlencode(params)}"

        parsed = _request_json("GET", endpoint, cf_credential=cf_credential)
        raw_result = parsed.get("result")
        result: dict[str, object] = raw_result if isinstance(raw_result, dict) else {}

        raw_vectors = result.get("vectors")
        if isinstance(raw_vectors, list):
            for item in raw_vectors:
                if isinstance(item, dict) and "id" in item:
                    live_ids.add(str(item["id"]))

        is_truncated = bool(result.get("isTruncated"))
        next_cursor_raw = result.get("nextCursor")
        next_cursor = str(next_cursor_raw) if next_cursor_raw else None

        if not is_truncated or not next_cursor:
            break
        cursor = next_cursor

    return live_ids


def delete_vector_ids(
    ids: list[str],
    account_id: str,
    index_name: str,
    cf_credential: str,
    batch_size: int = DEFAULT_DELETE_BATCH_SIZE,
) -> int:
    """Deletes vector IDs from a Vectorize v2 index in bounded batches."""
    if batch_size <= 0:
        raise ValueError(f"batch_size must be positive, got {batch_size}")

    if not ids:
        return 0

    sorted_ids = sorted(ids)
    endpoint = (
        f"/client/v4/accounts/{account_id}/vectorize/v2/indexes/"
        f"{index_name}/delete_by_ids"
    )
    deleted_total = 0

    for idx in range(0, len(sorted_ids), batch_size):
        batch = sorted_ids[idx : idx + batch_size]
        payload = json.dumps({"ids": batch})
        _request_json("POST", endpoint, cf_credential=cf_credential, body=payload)
        deleted_total += len(batch)

    return deleted_total


def prune_stale_vectors(
    payload_path: Path,
    account_id: str,
    index_name: str,
    cf_credential: str,
) -> int:
    """Deletes live vector IDs that are no longer present in the active payload."""
    active_ids = load_active_ids(payload_path)
    live_ids = list_live_vector_ids(
        account_id=account_id,
        index_name=index_name,
        cf_credential=cf_credential,
    )
    stale_ids = sorted(live_ids - active_ids)

    if not stale_ids:
        logger.info(f"No stale vectors found in index '{index_name}'.")
        return 0

    deleted_count = delete_vector_ids(
        ids=stale_ids,
        account_id=account_id,
        index_name=index_name,
        cf_credential=cf_credential,
    )
    logger.info(f"Pruned {deleted_count} stale vectors from index '{index_name}'.")
    return deleted_count


def main() -> None:
    """Main CLI entrypoint for pruning stale Vectorize vectors."""
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    cf_credential = os.getenv("CF_AI_CREDENTIAL", "").strip()
    if not account_id or not cf_credential:
        logger.error(
            "Missing required environment variables: "
            "CLOUDFLARE_ACCOUNT_ID and CF_AI_CREDENTIAL"
        )
        sys.exit(1)

    index_name = os.getenv("VECTORIZE_INDEX_NAME", DEFAULT_INDEX_NAME).strip()
    payload_path = Path(os.getenv("RAG_OUTPUT_FILE", DEFAULT_INPUT_FILE))

    prune_stale_vectors(
        payload_path=payload_path,
        account_id=account_id,
        index_name=index_name,
        cf_credential=cf_credential,
    )


if __name__ == "__main__":
    main()
