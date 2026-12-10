# Product Vision, Roadmap & Long-Term Architecture

This document captures the full multi-phase product vision for **AI Resume & Cover Letter Architect** and defines the architectural boundaries required so short-term implementation choices scale cleanly into the long-term platform without rewrites.

---

## 1. Architectural Assessment & Stack Verdict

### Target Stack
- **Desktop Shell:** **Tauri 2** (native OS WebView: WebKitGTK on Linux, WKWebView on macOS, WebView2 on Windows; ~50–120 MB RAM footprint, native system tray, file dialogs, and OS installers).
- **Frontend UI:** **React + TypeScript + Vite + Tailwind CSS + shadcn/ui (Radix) + Lucide Icons**.
- **Specialized Frontend Components:** **CodeMirror 6** (LaTeX editor with syntax highlighting and inline compiler diagnostics) + **`pdf.js` (`react-pdf`)** (consistent canvas PDF rendering, zoom, and exact page-count validation across all OSes).
- **Backend Core:** **Python + FastAPI** (REST + Server-Sent Events for streaming LLM/compiler progress), wrapping existing modules in `src/` (`pymongo`, `ollama`, `pdflatex`, `data_sanitizer`, `skill_sorter`, `pdf_compiler`, `strategy_rules`).
- **Data & Assets:** **MongoDB Atlas** (structured career history, generated documents, job postings, application tracker, user sessions) + **Cloudinary** (`resource_type="raw"` for PDFs, image assets for profile photos and project media).

### Long-Term Fitness Judgment
The **Tauri 2 + React/TypeScript + FastAPI + MongoDB + Cloudinary** architecture **can support the entire vision**, provided four architectural boundaries are enforced from Phase 1:

1. **Strict UI-to-API Separation:** The React/Tauri frontend never connects directly to MongoDB, Cloudinary, Ollama, or `pdflatex`. Every operation passes through typed FastAPI contracts (OpenAPI schema → TypeScript client). This allows splitting **local compute** (Ollama, `pdflatex`, Playwright) from **cloud sync/auth/scheduling** (hosted FastAPI + MongoDB + Cloudinary) in Phase 3 without rewriting the UI.
2. **Memory-Aware Local Execution:** On 14–16 GiB RAM machines running a local 6.4 GB LLM (`qwen3.5:9b`), Tauri's low memory footprint prevents UI overhead from starving Ollama. Heavy local processes (Ollama inference vs. Playwright browser automation) must remain mutually exclusive (`keep_alive=0` before launching browser sessions).
3. **Multi-Provider LLM Routing (`BaseAgent`):** Keep local Ollama as the privacy-first default for personal career data, while extending `BaseAgent` to support optional smaller local models (e.g., `qwen3.5:4b`) or cloud LLM APIs for latency-sensitive interactive Q&A and public company research.
4. **Honest Platform & Security Boundaries:**
   - **LinkedIn profile writes:** LinkedIn provides no public API to edit profile sections (Experience, Projects, Education, Skills), and unofficial scraping/write automation risks permanent account bans. Support LinkedIn through structured, character-limit-validated, one-click-copy localized export blocks rather than risky write bots.
   - **Job scraping & application automation:** Favor official ATS/aggregator APIs (Greenhouse, Lever, Ashby, etc.) and visible, human-in-the-loop **Playwright** browser sessions where the user handles logins, MFA, CAPTCHAs, ambiguous questions, and final submission confirmation. Never attempt to bypass CAPTCHAs or anti-bot controls.
   - **Multi-machine authentication:** Never ship raw MongoDB credentials inside a distributed desktop binary. Phase 1 uses local `.env` credentials for single-user operation; Phase 3 introduces a hosted FastAPI auth/sync tier issuing short-lived JWT/session tokens with strict `userId` data isolation.

---

## 2. Multi-Phase Product Roadmap

### Phase 1 — Short-Term: Visual Document Studio & Full Asset Pipeline
**Goal:** Replace single-line CLI runs with a modern cross-platform desktop studio for end-to-end document generation, inspection, editing, and persistence.

#### Core Features
- **Real Job Description Ingestion:** Paste full job descriptions, import `.txt`/`.md` files, or parse job URLs alongside structured metadata (`document_type`, `language`, `strategy`, `role`, `company`, `country`, `profile_photo`).
- **Two-Stage Interactive Pipeline (FastAPI SSE):**
  - Stream Stage 1 (Reasoner, `think=True`) status and expose the tagged `[TARGET MATCH]` / `[SECONDARY ENTRY]` blueprint for optional human inspection or adjustment before Stage 2.
  - Stream Stage 2 (Coder, `think=False`, reusing warm weights) LaTeX generation.
- **LaTeX Editor & Live PDF Preview:**
  - Split-pane workspace with CodeMirror 6 (LaTeX highlighting + parsed `pdflatex` error line markers) on the left and `pdf.js` preview on the right.
  - Automatic PDF page-count detection warning immediately whenever a 1-page strategy (`targeted_resume`, `networking_resume`, `generalist_online_resume`, `cover_letter`) overflows onto Page 2.
  - **Recompile & AI Retry Loop:** Manual LaTeX editing + instant local `pdflatex` recompilation, plus a "Fix with AI" retry action that feeds exact `pdflatex` error logs or page-overflow feedback back to the Coder.
- **Automatic Persistence (MongoDB + Cloudinary):**
  - Wire Cloudinary uploads (`resource_type="raw"`, matching `def-cloudinary-structure.md` paths without version segments) and `cloudinary_cleanup` callbacks for superseded baseline singletons (`master_cv`, `generalist_online_resume`).
  - Persist `rawLatexCode`, `latexPromptContext`, `contentRefs`, and Cloudinary `pdfUrl` to MongoDB (`resumes` / `coverLetters`).
- **Cross-Platform Packaging:** Wrap the React + Vite frontend and FastAPI sidecar inside **Tauri 2** for Linux, macOS, and Windows.

#### Backlog (Near-Term UX, Prompt/LaTeX Fixes & Interactive Clarification)
See [BACKLOG_FIXES.md](BACKLOG_FIXES.md) for screenshot-verified root causes and granular acceptance criteria across all items below:
- **Pre-Generation Gap-Detection & Candidate Clarification:** Before or during Stage 1 (Reasoner), detect required or high-impact details that cannot be reliably inferred from the job description, company research, or the MongoDB `professionals` database alone, and ask the candidate targeted, skippable follow-up questions in the UI:
  - *Availability & Logistics:* Preferred start date, internship/contract duration (when applicable or left open in the posting), and location/relocation or work-authorization edge cases.
  - *Subjective Fit & Motivation:* Role- or company-specific motivation (especially for Cover Letters or Networking Handouts when the candidate's database has no prior tie to the employer's domain), preferred emphasis/angle when multiple candidate tracks fit equally well, and optional salary/compensation expectations if requested.
  - *Context Injection:* Feed the candidate's answers directly into the Stage 1 Reasoner blueprint and Stage 2 Cover Letter / Summary generation without persisting one-off job preferences into the permanent `professionals` profile (storing them only per application record in Phase 3's `applications` collection).
- **Batch AI Repair Action (`Fix All with AI` / `Fix Both with AI`):** Add a batch repair action alongside the single-slot compiler repair button to resolve LaTeX errors and 1-page overflows across all failed/overflowing documents in a multi-document batch in one step.
- **Safe Read-Only In-Flight Inspection & Progress States:**
  - Allow switching safely (read-only blueprint, read-only LaTeX, and PDF preview zoom/links) to already-finished documents while remaining documents in a batch are still generating, keeping all mutating and pipeline-interrupting actions disabled until completion or abort.
  - Hide empty `CodeMirror 6`, `PDF Preview`, and `Compiler & AI Repair` boxes during active Stage 1/2 pipeline runs before output exists (showing a focused progressing status view), and clear stale PDF canvases immediately whenever `pdfUrl` resets to `null`.
- **Application-Wide Mouse Cursor Audit:** Ensure copyable `StrategyBanner` prose uses `cursor-text`, locked/non-interactive batch status badges use `cursor-not-allowed`, clickable finished badges use `cursor-pointer`, and every interactive control across Linux/macOS/Windows carries the right semantic cursor.
- **LaTeX Prompt, Strategy Routing & Sanitizer Polish Audit:**
  - Standardize `\section{Professional Summary}` on `master_cv` (replacing `Summary`), normalize MongoDB `i18n_strings.about`/`tagline` `*bold*` markers so summaries render bold rather than italic, add a first-line paragraph tab indent on summaries for all resumes/Master CV except `networking_resume`, and strip `focusAreas` so no resume/CV prints unsolicited focus-area blocks.
  - Omit Education start dates on `master_cv`, enforce uniform `\quad \textbar \quad` header separators on French Master CVs, keep clickable `\href` links consistently across all topics/languages/resumes, format multi-date achievements strictly as year-only `YYYY \& YYYY` with unbreakable `\mbox{...}` dates and escaped titles, prevent `targeted_resume` from auto-emitting `SEEKING ...` networking headlines, and audit bullet symbols across all strategies/languages (`\frenchbsetup{StandardItemLabels=true}` to eliminate French `--` bullets and enforce uniform nested bullets on PT-BR/FR/EN entries).

---

### Phase 2 — Medium-Term: Career Knowledge Base CMS, Multimodal Intake & Profile Sync
**Goal:** Turn the desktop app into the single control center for maintaining career history, media assets, and external developer profiles.

#### Core Features
- **Structured Career Database Manager (CRUD UI):**
  - Full create/edit/reorder/archive interface for all `professionals` sub-collections (`experiences`, `education`, `projects`, `skills`, `languages`, `volunteering`, `achievements`, `interests`, `focusAreas`) with side-by-side `en` / `fr` / `pt-br` editing and live validation against `def-database-structure.md`.
  - Visual Cloudinary asset manager for profile photos (including automatic EXIF stripping and `ProfilePhoto_light.jpg` compression), signature PDFs, and portfolio media.
- **Cost-Efficient Baseline Regeneration (Observed Cost Telemetry — December 10, 2026):**
  - Observed live Cloud Gemini (`gemini-4-hydrogen`) session costs:
    - `master_cv` × 3 languages (`en`, `fr`, `pt-br`): **~€1.00** (~€0.33/language) because Master CV serializes the full career database without omissions.
    - `generalist_online_resume` × 3 languages (`en`, `fr`, `pt-br`): **~€0.36** (~€0.12/language).
    - `targeted_resume` / `networking_resume` + `cover_letter` pair: **~€0.20** total (~€0.10/document).
  - Because `master_cv` omits nothing and only changes when MongoDB career entries are modified, Phase 2 will introduce a deterministic Python-to-LaTeX / low-thinking (`ThinkingLevel.LOW`) Master CV builder (optionally paired with Gemini implicit/explicit context caching) triggered automatically on DB edits, cutting multi-language Master CV regeneration cost by ~90%+.
- **Multimodal Chat-Based Career Intake:**
  - Open-text, chat-style intake panel accepting raw notes, project READMEs, certificates, screenshots, or photos.
  - Uses `qwen3.5:9b`'s native vision capability (`clip` projector) + structured JSON extraction to draft localized (`en`, `fr`, `pt-br`) `briefDescription`, `detailedDescription`, `techStackRefs`, and metadata proposals for user review and one-click commit to MongoDB + Cloudinary.
- **External Profile Synchronization:**
  - **GitHub Integration (Official REST/GraphQL API):** Import repositories and `README.md` files into draft `projects`, and push updates to repository descriptions, topics, or the GitHub profile README.
  - **LinkedIn Export Assistant (Policy-Safe):** Generate localized, character-limit-checked LinkedIn profile blocks (Headline, About, Experience, Projects, Skills) with diff highlights against previously exported versions and one-click copy into LinkedIn edit pages.

---

### Phase 3 — Long-Term: Job Discovery, Assisted Applications, Tracker & Multi-Machine Sync
**Goal:** Evolve from a document generator into a human-in-the-loop career operations platform synchronized across machines.

#### Core Features
- **Periodic Job Discovery Engine:**
  - User-defined search profiles (target roles, tech stack keywords, seniority, locations/remote policy, languages, excluded companies).
  - Pluggable discovery connectors prioritizing official ATS/public job APIs (Greenhouse, Lever, Ashby, aggregator APIs, RSS/company feeds) plus manual URL ingestion.
  - Deduplicated job feed with relevance scoring against the candidate's MongoDB profile, full JD viewer, and one-click "Generate Resume / Cover Letter" actions.
  - Runs on app startup / Tauri background tray timer locally, with optional migration to a hosted scheduled worker for 24/7 polling.
- **Company Research & Live Application Copilot:**
  - Pluggable web-search and page-extraction pipeline gathering company overview, product/tech stack signals, recent news, and cultural standard (Anglo-Saxon vs. Continental) to enrich cover letters and tailored resumes.
  - Interactive Q&A side panel available during manual or assisted applications to answer open-ended screening questions ("Why this company?", project deep-dives, motivation prompts) grounded in the candidate's database and company research.
- **Human-in-the-Loop Application Assistant (Visible Playwright Browser):**
  - Launches a visible, persistent Chromium session managed by the Python backend (after ensuring Ollama weights are unloaded to protect RAM).
  - Pre-fills high-confidence deterministic fields (name, email, links, work authorization, education dates) and attaches generated PDFs.
  - Pauses whenever encountering logins/MFA/CAPTCHAs, missing information, or ambiguous essay questions—prompting the user in the desktop UI for answers and **always stopping before final submission** for explicit user confirmation.
  - Graceful fallback when a portal blocks automation: switches cleanly to Company Research + Generated Documents + Live Q&A Copilot + quick-copy field panel.
- **Application Tracker (CRM View):**
  - Dedicated MongoDB collections (`jobPostings`, `applications`) tracking status (`saved`, `drafting`, `applied`, `interviewing`, `offer`, `rejected`, `withdrawn`), dates, company notes, recruiter contacts, Q&A answers given, and exact links to the submitted resume and cover letter snapshots.
- **Multi-Machine Authentication & Cloud Sync:**
  - Move Data, Auth, and Scheduled Discovery endpoints from local FastAPI to a hosted FastAPI service while keeping Ollama, `pdflatex`, and Playwright in the local Tauri sidecar.
  - Account login (email/password or OAuth2 + encrypted local session token storage via OS keychain) enabling installation on any Linux, macOS, or Windows machine with automatic access to profile data, saved/applied postings, and Cloudinary-hosted documents.

---

### Phase 4 — Platform Expansion: Multi-User Resume & Cover Letter Generation
**Goal:** Open the Studio to other users so anyone can onboard their own career data, customize document templates, and generate resumes and cover letters with strict tenant isolation and privacy guarantees.

#### Core Features
- **Strict Multi-Tenant Data & Asset Isolation:**
  - Scope every MongoDB document (`professionals`, `resumes`, `coverLetters`, `jobPostings`, `applications`, `userSettings`) to an authenticated `ownerUserId` enforced server-side on every query and mutation.
  - Partition Cloudinary storage under per-user namespaces (`users/<userId>/resumes/<lang>/...`, `users/<userId>/cover-letters/<lang>/...`, `users/<userId>/assets/...`) with signed upload policies and strict cross-tenant access denial.
  - Scope post-web historical corpus calibration (`DocumentCorpusAdvisor`) exclusively to the authenticated user's own approved documents—never leaking another user's career data or cover-letter prose across accounts.
- **Zero-Database Self-Service Onboarding:**
  - Guided onboarding wizard allowing new users to upload existing PDF, DOCX, or LaTeX resumes (or LinkedIn PDF exports) and automatically parse them into a validated, editable `professionals` profile with optional multi-language localization.
  - User-specific profile photo (`ProfilePhoto.jpg` / EXIF-stripped `ProfilePhoto_light.jpg`), optional digital signature upload, custom target languages beyond `en`/`fr`/`pt-br`, and user-configurable default privacy rules (phone omission, location granularity, portfolio webhook/deploy opt-in).
- **Template & Style Customization Engine:**
  - Decouple candidate-specific prompt assumptions (e.g., university-specific scholarship rules or single-user portfolio URLs) into user-configurable template profiles (`templateProfiles` collection) supporting multiple LaTeX layouts (classic academic, compact ATS, Continental photo, modern engineering).
- **Flexible Inference & Compute Tiers:**
  - **Local-First Mode:** Users with capable hardware run local Ollama + `pdflatex` inside the Tauri desktop app while syncing only encrypted profile/document metadata to the hosted API.
  - **BYOK / Cloud Compute Mode:** Users without local GPUs or LaTeX toolchains can supply their own LLM API keys (encrypted at rest via KMS/envelope encryption) or use a metered hosted inference + sandboxed containerized `pdflatex` compilation worker with per-user quotas and strict LaTeX security flags (`-no-shell-escape`, isolated ephemeral containers).
- **Privacy Compliance & Account Lifecycle:**
  - Full GDPR/LGPD self-service JSON/LaTeX/PDF data export and atomic account deletion cascading across MongoDB collections and Cloudinary assets.

---

## 3. Target System Topology (Local-First Now, Hybrid & Multi-Tenant Ready)

```text
┌────────────────────────────────────────────────────────────────────┐
│                    Tauri 2 Desktop Application                     │
│  React + TypeScript + Tailwind + shadcn/ui + CodeMirror 6 + pdf.js │
└───────────────────────────────┬────────────────────────────────────┘
                                │ Typed HTTP + SSE (OpenAPI)
        ┌───────────────────────┴───────────────────────┐
        ▼                                               ▼
┌───────────────────────────────┐     ┌──────────────────────────────────┐
│  Local Python FastAPI Sidecar │     │  (Phase 3 Optional) Hosted API   │
│  - Ollama (qwen3.5:9b)        │     │  - Auth / Sessions (JWT/OAuth)   │
│  - pdflatex & PDF hygiene     │     │  - Multi-machine Sync            │
│  - Visible Playwright runner  │     │  - 24/7 Job Discovery Scheduler  │
│  - Phase 1–2 direct DB/CDN    │     │  - MongoDB Atlas & Cloudinary    │
└───────────────────────────────┘     └──────────────────────────────────┘
```

### Planned Repository Layout Evolution
- `src/` — Existing core Python domain logic (agents, prompts, sanitizer, skill sorter, DB client, PDF compiler), expanded into clean domain services.
- `src/api/` — FastAPI HTTP/SSE layer exposing typed contracts for the UI.
- `frontend/` — React + TypeScript + Vite + Tailwind CSS + CodeMirror 6 + `pdf.js` web app.
- `src-tauri/` — Minimal Rust Tauri 2 shell managing window lifecycle, OS keychain/dialogs, system tray, and the Python sidecar process.

---

## 4. Planned Database Additions (Future Phases)

All new collections will be documented in `def-database-structure.md` before implementation:
- `jobPostings`: Normalized discovered/imported jobs (`source`, `externalId`, `url`, `company`, `title`, `location`, `description`, `matchScore`, `fetchedAt`, `status`).
- `applications`: Application tracking records linking `professionalId`, `jobPostingId`, `resumeId`, `coverLetterId`, `status`, `appliedAt`, `companyResearchSummary`, `answeredQuestions[]`, and `notes`.
- `users` / `sessions` (Phase 3–4): Account identity, encrypted credentials/OAuth links, roles, and multi-device session tokens managed exclusively by the hosted auth API.
- `templateProfiles` / `userSettings` (Phase 4): Per-user LaTeX template presets, custom supported languages, privacy defaults, BYOK encrypted provider references, and optional external deploy hooks.

---

## 5. Known Hardware Bottleneck & Hybrid LLM Architecture (Resolved — Option C Implemented)

### Root Cause Observed (December 2026)
Running `qwen3.5:9b` locally on a 14 GiB usable RAM CPU-only laptop (Ryzen 7 5700U, 2 GiB swap) alongside Tauri (WebKitGTK), Vite, FastAPI, an IDE, and browser tabs caused a full OS memory/swap thrash freeze (~20 minutes, requiring a hard power-off). Specifically:
- Loading `qwen3.5:9b` (~6.4–7.5 GiB weights + `8192`-token KV cache) together with its 456M CLIP vision projector (`POST /api/jd/extract-image`) or holding weights pinned in RAM via `OLLAMA_KEEP_ALIVE="5m"` exhausts physical RAM + 2 GiB swap before the Linux OOM-killer can recover.
- Unbounded Ollama CPU thread contention can also starve the desktop compositor during long reasoning/vision passes.

### Implemented Solution: Option C — Hybrid Cloud Gemini + Freeze-Proof Local 4B Ollama (Completed)
1. **Reversible LaTeX-Safe PII Shield (`src/utils/pii_shield.py`):** Replaces `contact.phone` (formatted + compact `tel:` forms), `contact.email`, and optional `contact.address` with pure alphanumeric uppercase tokens before any cloud Gemini request and restores them locally prior to `pdflatex` compilation and MongoDB persistence.
2. **Cloud Gemini Provider (`src/agents/base.py`, `GeminiAgent`):** Uses the official `google-genai` SDK (`gemini-4-hydrogen` default, `ThinkingLevel.HIGH` for Stage 1 Reasoner, `ThinkingLevel.LOW` for Stage 2 Coder & Vision OCR) with ~0 MB local LLM RAM footprint and Paid Tier 1 zero-training privacy guarantees.
3. **Provider-Aware Employer Research (`src/utils/gemini_research.py`):** Uses native Google Search Grounding on Gemini with automatic fallback to `CompanyResearchClient` (Wikipedia/DuckDuckGo Lite, used directly in Local 4B mode), always followed by MongoDB historical corpus calibration.
4. **Freeze-Proof Local 4B + Tesseract OCR Fallback:** Replaced local `qwen3.5:9b` with `qwen3.5:4b`, enforced `OLLAMA_NUM_CTX=4096`, `OLLAMA_KEEP_ALIVE=0`, and `OLLAMA_NUM_THREADS=4`, and routed local Ollama screenshot extraction strictly to lightweight CPU-only Tesseract OCR (`src/utils/jd_image_extractor.py`, ~50 MB RAM — never loading a local CLIP vision projector).
5. **Live Studio Provider Switcher (`StudioHeader.tsx` + FastAPI per-request `provider`):** Switch directly between **`Cloud`** (Cloud AI + local PII Shield + web grounding) and **`Local`** (Offline Ollama + local OCR) in the desktop header, keeping model-specific identifiers out of general UI labels and inside diagnostics/tooltips.
6. **Optional Host OS Hardening:** Installing `zram` + `earlyoom` / `systemd-oomd` remains recommended on 14 GiB Linux machines as an extra OS-level safeguard during heavy multitasking.
