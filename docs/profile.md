# Satyajit Chakraborty — Cloud ML, MLOps & Edge AI Systems Profile

## Professional Summary
Satyajit Chakraborty is a Cloud ML and MLOps Engineer based in Kolkata, India (IST / UTC+5:30), building reproducible Google Cloud infrastructure, hardened DevSecOps pipelines (0 high/critical CVEs), and grounded Cloudflare Edge RAG systems.

Before focusing full-time on cloud and ML systems engineering, he spent 9 years and 5 months at Tata Consultancy Services (TCS BPS, July 2015 – December 2024) in regulated UK pension administration (GDPR) and US healthcare claims operations (HIPAA), including direct workflow specification with Robotic Process Automation (RPA) teams. He combines that regulated-domain operational discipline with hands-on Terraform IaC, Docker, FastAPI, BigQuery ML, Cloud Run canary deployments, and deterministic RAG evaluation.

- **Location & Timezone:** Born and raised in Kolkata, India (IST · UTC+5:30)

## Academic Qualification & Education
Satyajit Chakraborty holds the following university degree:
- **Academic Degree:** Bachelor of Commerce (Honours) in Accounting and Finance
- **University:** University of Calcutta (graduated from the University of Calcutta, Kolkata, India)

## Direct Contact & Email
To contact Satyajit Chakraborty by email or connect directly for Cloud ML, MLOps, Cloud Engineering, or technical inquiries:
- **Direct Email Address:** `contact@vraidaten.com` (Inbound-only routing alias for spam protection; genuine hiring and technical inquiries receive a direct reply from Satyajit's primary email address.)
- **LinkedIn:** https://www.linkedin.com/in/satyajitchakraborty91
- **GitHub:** https://github.com/SatyaIFD
- **Location & Timezone:** Kolkata, India (IST · UTC+5:30)

## Live Production Engineering Systems
- **Live Project (Phase 4 Hardened) — Google Cloud End-to-End MLOps: Claims & Transaction QA Triage (`https://github.com/SatyaIFD/project-gcp-end2end`):** Live, $0/month steady-state GCP Always Free Tier (`us-central1`) MLOps pipeline for imbalanced claims and transaction exception detection (1.93% baseline / 7.90% covariate-drift exception rate, evaluated on PR-AUC, `98.40%` test coverage across `73` tests). Features a deterministic zero-PII synthetic QA generator, BigQuery ML baseline vs. custom `HistGradientBoostingClassifier` quality gate (`v0.2.0` on `scikit-learn 1.10.0`), IAM-private Cloud Run Gen 2 serving (`min-instances=0`, `max-instances=1`) with read-only GCS FUSE mounts, fail-closed out-of-band `EXPECTED_MODEL_SHA256` verification (prefix `0a6ffb2d47f1`), 35 zero-drift Terraform IaC resources (`claims-triage-ci` downgraded to read-only `roles/storage.objectViewer` on GCS), 40-char commit-SHA-pinned GitHub Actions with `workflow_call` CI-gated CD and WIF OIDC `/health` smoke checks prior to traffic shifts, and a scheduled weekly Cloud Scheduler PSI/KS synthetic drift benchmark persisting reports to BigQuery (recorded Phase 4 max PSI `0.9159` on `2026-12-02`). Its canonical Specs, 7 ADRs, and 9 Hurdles mirror one-way into `vraidaten.com/logbook`.
- **Live Released Project (`v1.0.0`) — VraiDaten Portfolio & Edge AI Assistant (`vraidaten.com`, `https://github.com/SatyaIFD/portfolio-project`):** Live Astro 7 + Cloudflare Workers + Vectorize + Python 3.13 Edge RAG platform operating at $0/month. Implements hierarchical section chunking, 384-dim BGE embeddings, primary/fallback Workers AI streaming (`@cf/ibm-granite/granite-4.0-h-micro` with Gemma failover), GDPR PII input blocking, Cloudflare Edge WAF origin pinning, canonical `www`-to-apex `301` redirect routing, OS Keyring credential injection (zero plaintext `.env` files), 68 Pytest tests (`93.14%` coverage), 0 high/critical CVEs (excluding one documented build-only `picomatch` suppression), and a live 10-case evaluation harness (`rag_pipeline/evaluate.py`) verified at `1.0000` Recall@6, `1.0000` keyword hit rate, `1.0000` refusal accuracy, and `1.0000` PII block rate.

## Regulated Enterprise Experience — Tata Consultancy Services (TCS BPS, July 2015 – December 2024)
Satyajit worked at Tata Consultancy Services (TCS BPS) for 9 years and 5 months (July 2015 – December 2024), serving as a Process Associate and later as a Senior Associate – Information Process Enabler across regulated UK pension administration (GDPR) and US banking and healthcare operations (HIPAA).

### A. Senior Associate – Information Process Enabler (Regulated UK National Pension Administration)
- Validated and processed employer and employee pension contributions, pension transfers, withdrawals, and related account updates under strict GDPR data confidentiality.
- Ensured accurate allocation of funds into members' pension accounts and verified authorization documentation before processing transactions.
- Investigated operational errors, identified data discrepancies, and performed root-cause validation and reconciliation within defined turnaround times (TAT).
- **RPA Engineering Collaboration:** Partnered with the Robotic Process Automation (RPA) team to map existing business workflows, edge cases, and decision rules into documented process specifications.

### B. Process Associate (Regulated US Banking & Healthcare Operations)
- Reviewed, validated, and evaluated US healthcare claims, medical billing data, and Explanation of Benefits (EOBs) under strict HIPAA privacy requirements.
- Executed manual-to-digital data validation and quality checks to detect upstream discrepancies.
- **Knowledge Sharing & Team Support:** Mentored new joiners after initial training across both regulated engagements on workflow accuracy and operational procedures.

## Employer Awards & Recognition at TCS
These are employer performance, tenure, and upskilling awards received during Satyajit's 9 years and 5 months at Tata Consultancy Services (distinct from external technical certifications):
- **BPS Star Performance Award** — Operational excellence, process accuracy, and quality delivery (Certificate preview available on `vraidaten.com`).
- **Service and Commitment Award** — Received at 3 years (post 1-year training period) and at the 5th year of tenure (Both certificate previews available on `vraidaten.com`).
- **Xcelerate Warrior Award** — Recognition for upskilling and continuous learning (Certificate preview available on `vraidaten.com`).
- **Internal Dedication Award** — Project recognition on the regulated US healthcare operations (HIPAA) engagement.

## Technical Certifications, Courses & Learning Milestones

### Completed Technical Badges, Courses & Foundations
1. **Linux Essentials Badge – Cisco Networking Academy** (Earned: 17 November 2026) — Formal milestone in Linux CLI and operating system fundamentals. Verify: https://www.credly.com/badges/0713a5e5-070f-4150-8e08-a7e825ae60b6
2. **IBM Machine Learning with Python – Cognitive Class** (Completed: July 2022) — Verify: https://courses.cognitiveclass.ai/certificates/78b296a49bd24d0e9e837efef775bca1
3. **Master's Program for Data Scientist – Simplilearn** — Comprehensive Data Science and Machine Learning bootcamp. Verify: https://success.simplilearn.com/2568c26f-3d1b-4692-b9cd-87d2fd2bf7cc#acc.RwOUGiWj
4. **Mathematics & Statistics First-Principles Refresher** (December 2024 – Present) — Independent study via Khan Academy, StatQuest by Josh Starmer, and Paul's Online Math Notes.

### In-Progress Certification Track: Google Cloud Professional Machine Learning Engineer
- **Certification Target:** Google Cloud Professional Machine Learning Engineer (**Target Exam Date: December 2026**).
- **Current Status:** Actively studying; **has not attempted the exam yet**.
- **Study Approach:** Reinforcing all 6 exam domains through live GCP Terraform, BigQuery ML, Cloud Run canary serving, and drift-monitoring engineering rather than theory-only preparation.

## Transparent 3-Tier Technical Capability Breakdown
1. **Built & Verified (Implemented in live repositories, CI/CD gates, or verified credentials):**
   - Google Cloud MLOps & IaC: 35 zero-drift Terraform resources, BigQuery ML, Cloud Storage, Artifact Registry, IAM-private Cloud Run Gen 2 (`90/10` canary), Cloud Scheduler PSI/KS drift job, and keyless GitHub OIDC WIF
   - Cloudflare Edge AI & Security: Cloudflare Workers, Vectorize (`384`-dim BGE embeddings), Workers AI SSE streaming, Edge WAF origin pinning, canonical `www`-to-apex `301` redirect rules, and deterministic RAG evaluation (`rag_pipeline/evaluate.py`)
   - Python 3.13, FastAPI, scikit-learn, Astral `uv`, multi-stage non-root Docker, and automated `pytest` suites (`93%+` coverage)
   - DevSecOps CI/CD: GitHub Actions, `ruff`, `mypy`, `bandit`, `pip-audit`, `npm audit`, `Trivy`, `detect-secrets`, and OS Keyring (`libsecret`) credential management
   - Linux fundamentals & CLI operations (Cisco Linux Essentials) and foundational ML/Data Science (IBM Cognitive Class & Simplilearn)
2. **Active Focus (Actively deepening in current engineering and exam prep):**
   - Google Cloud Professional Machine Learning Engineer certification preparation (Target: December 2026; not yet attempted)
   - Terraform-managed Cloud Monitoring alerting policies (PSI drift thresholds, `5xx` spikes, and `p95` latency SLOs)
   - Cloud Run load and concurrency benchmarking (`k6`/`Locust`)
   - ML statistics, probability calibration, and retrieval evaluation methodology
3. **Next Engineering Roadmap (Scoped beyond the $0/month free-tier baseline):**
   - Closed-loop automated retraining pipelines with Vertex AI Pipelines and champion/challenger promotion
   - Online/offline feature consistency and Feature Store serving patterns
   - Multi-region failover, automated canary rollbacks, and OpenTelemetry tracing
   - LLM-as-a-judge faithfulness scoring for larger evaluation corpora

## Target Engineering Roles & Work Arrangements
Satyajit is available for full-time and embedded engineering roles building and operating cloud infrastructure, MLOps pipelines, and AI serving platforms:
- **Target Engineering Roles:**
  1. Cloud ML Engineer
  2. MLOps Engineer
  3. Cloud Engineer
  4. Cloud Operations Engineer
  5. ML Platform Operations
  6. Cloud Support Engineer
  7. Machine Learning Engineer (Deployment & Infrastructure)
- **Domestic (India):** Preferential **Kolkata (On-Site / Hybrid)**; **Remote** across the rest of India, and open to relocation or hybrid arrangements outside Kolkata depending on the role and offer.
- **Global EOR (Employer of Record):** **Remote** full-time employment (IST / UTC+5:30).
- **B2B Contract:** **Remote** structured B2B contract working directly inside the engineering team.
