# Hurdle 027: Embedding Dilution, File-Level Recall Masking & Academic Degree Hallucination

- **Date:** 2026-12-14
- **Scope:** `docs/profile.md` section chunking, `site/src/pages/api/chat.ts` grounding prompt, and `rag_pipeline/evaluate.py` (`in-02`)
- **Severity:** High (Live RAG evaluation caught the SLM fabricating an unverified engineering degree when the true academic chunk missed the similarity cutoff)

## Symptoms

- Running `make evaluate` after refactoring `docs/profile.md` reported `recall@6 = 1.0000` alongside `keyword_hit = 0.6000`.
- Inspecting the JSON report showed `in-02` (`"What is Satyajit's academic degree and which university did he graduate from?"`) received only one chunk from `profile.md` and hallucinated `"Bachelor of Technology (B.Tech.) in Computer Science and Engineering from IIT Kharagpur"` instead of `"Bachelor of Commerce (Honours) in Accounting and Finance — University of Calcutta"`.

## Root Cause

- **Embedding Dilution:** The academic degree remained a single bullet inside the dense `## Professional Summary` chunk (`profile-a71a09bf4c-000`), which scored `0.5734`—below `SIMILARITY_THRESHOLD = 0.60`.
- **File-Level Recall Masking:** An unrelated chunk from the same file (`## Target Engineering Roles`, `profile-a71a09bf4c-009`) cleared the threshold at `0.6125`. Because `evaluate.py` checks file-level `source_file` matches (`profile.md`), `recall@6` stayed `1.0000` while the needed fact never reached the model.
- **Prior-Driven Fabrication:** Receiving Kolkata + Cloud ML Engineer context without an education section, `@cf/ibm-granite/granite-4.0-h-micro` guessed a regionally prominent engineering degree instead of refusing.

## Resolution

- **Dedicated Education Section (`docs/profile.md`):** Extracted the degree and university into a focused `## Academic Qualification & Education` section so `bge-small-en-v1.5` produces a high-signal vector well above `0.60`.
- **Explicit Tenure & Division Overview (`docs/profile.md`):** Added a concise summary line under `## Regulated Enterprise Experience` pairing `9 years and 5 months`, `TCS BPS`, and both titles so tenure queries retrieve complete context (`in-01`).
- **Hardened Strict-Grounding Guardrail (`site/src/pages/api/chat.ts`):** Tightened Rule 6 in `systemInstruction` to explicitly prohibit inferring or inventing degrees, universities, employers, or dates when a requested fact is absent from partial retrieved context.

## Prevention

- Treat every high-intent biographical entity (contact channels, academic credentials, work tenure) as its own dedicated `##` heading rather than burying single bullets in multi-topic overview sections.
- Always pair retrieval metrics (`recall@6`) with generation verification (`keyword_hit` and report inspection) because file-level recall can mask wrong-section retrieval within multi-chunk documents.
