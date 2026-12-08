# Hurdle 022: Workers AI OpenAI-Compatible SSE Chunk Schema Parity in RAG Evaluation

- **Date:** 2026-12-08
- **Scope:** `rag_pipeline/evaluate.py` live SSE parsing and golden dataset label alignment
- **Severity:** Medium (Produced false `0.0000` keyword hit rate on initial live benchmark despite valid `HTTP 200` answers)

## Symptoms

- The first live `make evaluate` run against `https://vraidaten.com/api/chat` achieved `Recall@6 = 1.0000`, `refusal_accuracy = 1.0000`, and `pii_block_rate = 1.0000`, yet reported `keyword_hit_rate = 0.0000` with empty `response_text` across all 5 `in_domain` queries despite `1.9s` to `5.8s` streaming latencies.
- After fixing SSE parsing, two initial golden dataset assertions flagged misses even though the assistant answered accurately (`in-03` expected an unasked issuing organization, and `in-05` contained a false-premise prompt referencing Hurdle 021 instead of ADR 006).

## Root Cause

- Newer Cloudflare Workers AI chat models (`@cf/ibm-granite/granite-4.0-h-micro`) stream OpenAI-compatible `chat.completion.chunk` objects (`choices[0].delta.content`) rather than legacy Workers AI `{"response": "..."}` frames. The initial evaluator parser only checked the legacy `response` key, silently discarding every streamed token.
- In `rag_pipeline/eval_dataset.json`, two `expected_keywords` entries drifted from what their prompts asked, proving that strict substring evaluators fail loudly on ground-truth misalignment.

## Resolution

- **Dual-Schema SSE Token Extractor:** Updated `parse_sse_response` in `rag_pipeline/evaluate.py` to support both legacy Workers AI `chunk["response"]` frames and OpenAI-compatible `choices[0].delta.content` / `message.content` frames, matching `site/src/scripts/chat-client.ts` across both primary (`granite-4.0-h-micro`) and fallback (`gemma-4-26b-a4b-it`) models.
- **Regression Coverage:** Added `test_parse_sse_response_openai_delta_chunks` in `tests/test_evaluate.py` (bringing total suite coverage to `47` passing tests at `91.92%`).
- **Dataset Alignment:** Aligned `in-03` and `in-05` prompts and `expected_keywords` with verified document facts (`17 November 2026`, `0.9159`, `2026-12-02`) without softening scoring rules, raising verified live `keyword_hit_rate` to `1.0000`.

## Prevention

- Keep Python evaluation stream parsers in schema parity with frontend SSE parsers whenever upgrading or failing over across Workers AI model families.
- Audit any deterministic keyword miss by inspecting raw `response_text` alongside the prompt before assuming model hallucination.
