"""Markdown ingestion and chunking module for the RAG pipeline."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
from pathlib import Path

from rag_pipeline.schemas import KnowledgeChunk

DEFAULT_DOCS_DIR = "docs"
DEFAULT_OUTPUT_FILE = "rag_pipeline/vectorize_payload.jsonl"
GIT_DIR_PATH = ".git"
GIT_HEAD_PATH = ".git/HEAD"
GIT_PACKED_REFS_PATH = ".git/packed-refs"
PACKED_REF_MIN_PARTS = 2
GIT_REF_PREFIX = "ref: "
SHORT_SHA_LENGTH = 7

# Configure structured JSON logging
logging.basicConfig(
    level=logging.INFO,
    format=(
        '{"timestamp": "%(asctime)s", "level": "%(levelname)s", '
        '"message": "%(message)s"}'
    ),
    datefmt="%Y-%m-%dT%H:%M:%S",
)
logger = logging.getLogger(__name__)


def _resolve_packed_ref(ref_rel_path: str) -> str | None:
    """Resolves a Git ref path from .git/packed-refs if present."""
    packed_refs_file = Path(GIT_PACKED_REFS_PATH)
    if not packed_refs_file.exists():
        return None

    for raw_line in packed_refs_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", "^")):
            continue
        parts = line.split()
        if len(parts) >= PACKED_REF_MIN_PARTS and parts[1] == ref_rel_path:
            return parts[0][:SHORT_SHA_LENGTH]

    return None


def get_current_git_commit() -> str:
    """Retrieves the current short Git commit SHA directly from .git/HEAD."""
    head_file = Path(GIT_HEAD_PATH)
    if not head_file.exists():
        logger.error("Git HEAD file not found.")
        sys.exit(1)

    head_content = head_file.read_text(encoding="utf-8").strip()
    if head_content.startswith(GIT_REF_PREFIX):
        ref_rel_path = head_content.removeprefix(GIT_REF_PREFIX)
        ref_path = Path(GIT_DIR_PATH) / ref_rel_path
        if ref_path.exists():
            return ref_path.read_text(encoding="utf-8").strip()[:SHORT_SHA_LENGTH]

        packed_sha = _resolve_packed_ref(ref_rel_path)
        if packed_sha is not None:
            return packed_sha

        logger.error(f"Git ref file not found: {ref_path}")
        sys.exit(1)

    return head_content[:SHORT_SHA_LENGTH]


def merge_heading_blocks(raw_blocks: list[str]) -> list[str]:
    """Merges standalone single-line Markdown headings into the following paragraph."""
    merged_chunks: list[str] = []
    pending_header = ""

    for block in raw_blocks:
        if block.startswith("#") and "\n" not in block:
            pending_header = f"{pending_header}\n\n{block}" if pending_header else block
        elif pending_header:
            merged_chunks.append(f"{pending_header}\n\n{block}")
            pending_header = ""
        else:
            merged_chunks.append(block)

    if pending_header:
        merged_chunks.append(pending_header)

    return merged_chunks


def split_markdown_sections(content: str) -> list[str]:
    """Splits Markdown content into context-enriched sections by ## and ### headings."""
    doc_title: str | None = None
    current_h2: str | None = None
    section_lines: list[str] = []
    sections: list[str] = []

    def flush() -> None:
        if any(ln.strip() and not ln.lstrip().startswith("#") for ln in section_lines):
            joined = "\n".join(section_lines).strip()
            if joined:
                sections.append(joined)

    for line in content.splitlines():
        if line.startswith("### "):
            flush()
            section_lines = [p for p in (doc_title, current_h2, line) if p]
        elif line.startswith("## "):
            flush()
            current_h2 = line
            section_lines = [p for p in (doc_title, line) if p]
        elif line.startswith("# "):
            if doc_title is None:
                doc_title = line
            section_lines.append(line)
        else:
            section_lines.append(line)

    flush()
    return sections


MAX_CHUNK_ID_BYTES = 64
MAX_STEM_CHARS = 45
PATH_HASH_CHARS = 10


def build_chunk_id(rel_path: str, idx: int) -> str:
    """Builds a deterministic, Vectorize-safe chunk ID from a relative doc path."""
    stem = Path(rel_path).stem.strip("-")[:MAX_STEM_CHARS].rstrip("-")
    prefix = stem or "doc"
    path_hash = hashlib.sha256(rel_path.encode("utf-8")).hexdigest()[:PATH_HASH_CHARS]
    chunk_id = f"{prefix}-{path_hash}-{idx:03d}"

    # Guard against multi-byte UTF-8 characters pushing byte length past 64 bytes
    while len(chunk_id.encode("utf-8")) > MAX_CHUNK_ID_BYTES and len(prefix) > 1:
        prefix = prefix[:-1].rstrip("-") or "doc"
        chunk_id = f"{prefix}-{path_hash}-{idx:03d}"

    return chunk_id


def chunk_markdown_file(
    file_path: Path,
    commit_sha: str,
    docs_dir: Path | None = None,
) -> list[KnowledgeChunk]:
    """Reads a Markdown file and splits it into validated KnowledgeChunks."""
    if not file_path.exists():
        logger.error(f"File not found: {file_path}")
        raise FileNotFoundError(f"{file_path} does not exist.")

    rel_path = (
        file_path.relative_to(docs_dir).as_posix()
        if docs_dir is not None
        else file_path.name
    )

    content = file_path.read_text(encoding="utf-8")
    raw_chunks = split_markdown_sections(content)

    validated_chunks: list[KnowledgeChunk] = []
    for idx, text in enumerate(raw_chunks):
        chunk_id = build_chunk_id(rel_path, idx)
        chunk = KnowledgeChunk(
            chunk_id=chunk_id,
            source_file=rel_path,
            content=text,
            git_commit=commit_sha,
        )
        chunk.validate()
        validated_chunks.append(chunk)

    logger.info(f"Processed {rel_path}: {len(validated_chunks)} chunks generated.")
    return validated_chunks


def main() -> None:
    """Main execution entrypoint for local ingestion."""
    docs_dir = Path(os.getenv("RAG_DOCS_DIR", DEFAULT_DOCS_DIR))
    output_file = Path(os.getenv("RAG_OUTPUT_FILE", DEFAULT_OUTPUT_FILE))

    commit_sha = get_current_git_commit()
    all_chunks: list[KnowledgeChunk] = []

    # Dynamically discover all Markdown files across docs/ and subdirectories
    for filepath in sorted(docs_dir.rglob("*.md")):
        all_chunks.extend(chunk_markdown_file(filepath, commit_sha, docs_dir))

    output_file.parent.mkdir(parents=True, exist_ok=True)
    with output_file.open("w", encoding="utf-8") as f:
        for chunk in all_chunks:
            record = {
                "id": chunk.chunk_id,
                "text": chunk.content,
                "metadata": {
                    "source_file": chunk.source_file,
                    "git_commit": chunk.git_commit,
                },
            }
            f.write(json.dumps(record) + "\n")

    logger.info(f"Exported {len(all_chunks)} total chunks to {output_file.name}")


if __name__ == "__main__":
    main()
