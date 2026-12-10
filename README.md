# AI Resume & Cover Letter Architect

**AI Resume & Cover Letter Architect** is a privacy-first, automated career document generator. Instead of manually editing CVs, this system treats a professional's career history as a centralized NoSQL database (MongoDB).

By running a sequential dual-LLM pipeline locally via Ollama, professional data remains within your local environment.

## 🧠 Architecture

The system runs a hybrid two-stage pipeline supporting **Cloud Gemini (`gemini-4-hydrogen`)** as the fast default (paired with reversible local PII masking) and **Local Ollama (`qwen3.5:4b`, `OLLAMA_NUM_CTX=4096`, `OLLAMA_KEEP_ALIVE=0`, `OLLAMA_NUM_THREADS=4`)** as a freeze-safe offline fallback:

1. **The Reasoner (`think=True` → `ThinkingLevel.HIGH` on Gemini / `think=True` on Ollama):**
   Analyzes the target Job Description and employer web brief against your target-language-pruned MongoDB career database strictly in the target language. For resumes, it outputs a structured tagged Markdown blueprint (`[TARGET MATCH]` / `[SECONDARY ENTRY]`) enforcing strategy cardinality limits (including latest/highest education level only on 1-page resumes). For cover letters, it uses a dedicated narrative strategy prompt (`<reasoner_cover_letter_prompt>`) producing a recipient block, employer hooks, and a paragraph-by-paragraph story/proof-point plan (never mimicking resume sections or tags), attaching inline `[Why?](#why "...")` hover-tooltip rationales to every choice.

2. **The Coder (`think=False` → `ThinkingLevel.LOW` on Gemini / `think=False` on Ollama):**
   Consumes the Reasoner's tagged blueprint and dynamic strategy rules to generate compilable LaTeX code strictly in the target language with standardized black candidate-name header styling, PDF metadata hygiene directives, and configurable profile photo assets (`{profile_photo_filename}`).

## 📑 5-Tier Document Ecosystem

The architecture supports five distinct document strategies:

1. **Master CV (`master_cv`):** Comprehensive reference containing all career data without omissions. Unconstrained by page limits; uses anti-chronological sorting (including `achievements` by `dateIssued` descending), page-break controls (`\needspace`), `ProfilePhoto.jpg`, and singleton-per-language retention in MongoDB (`en`, `fr`, `pt-br`).
2. **Targeted Resume (`targeted_resume`):** Strict 1-page ATS-optimized resume tailored to a job posting. Adheres to geographical standard budgets (Continental 1-flagship entry vs. Anglo-Saxon metric density), defaults to `ProfilePhoto_light.jpg`, and persists append-only in MongoDB.
3. **Networking Resume (`networking_resume`):** Strict 1-page condensed resume designed for in-person events and career fairs. Employs modular en-dash summaries, single-bullet STAR descriptions (`briefDescription`), excludes achievements to preserve vertical space, and persists append-only in MongoDB.
4. **Generalist Online Resume (`generalist_online_resume`):** Privacy-hardened, strict 1-page baseline for public portfolio downloads. Selects exactly 3 experiences, 3 projects (rendered with `briefDescription`), and up to 3 non-redundant achievements (excluding awards already stated in Education's `resumeDescription`, such as the BRAFITEC scholarship); omits `contact.phone` at both the data-sanitization and prompt layers; restricts contact channels to public aliases (`contact@pllima.com`, website, LinkedIn, GitHub); generalizes locations to metropolitan/country granularity; defaults to EXIF-stripped `ProfilePhoto_light.jpg`; and enforces singleton-per-language retention in MongoDB (`en`, `fr`, `pt-br`).
5. **Cover Letter (`cover_letter`):** Tailored 1-page cover letter matching job requirements and company profile; never includes a profile photo, uses digital signature integration (`Signature.pdf`), and persists append-only in MongoDB.

## ✨ Features

- **Privacy-First & Defense-in-Depth Sanitization:** Local execution via Ollama or cloud execution with reversible PII masking (`src/utils/pii_shield.py`, replacing `contact.phone`, `contact.email`, and optional `contact.address` with pure alphanumeric LaTeX-safe tokens before transmission and restoring locally prior to `pdflatex`/MongoDB persistence). Before LLM invocation, `src/utils/data_sanitizer.py` prunes non-target language translations from `LocalizedString`/`LocalizedArray` fields, normalizes MongoDB single-asterisk `*bold*` markers (including `i18n_strings.about`) to standard Markdown `**bold**` (`normalize_emphasis_markers`), compacts strategy-scoped JSON payloads (`compact_professional_data_for_llm`, stripping website-only `focusAreas`, `i18n_strings.tagline`, `education[*].timeline.startDate`, and `achievements[*].metadata.displayTitle`, resolving opaque skill ObjectIds in `techStackRefs`, preserving verified entry URLs across all resume tiers, sorting achievements anti-chronologically, and pre-formatting multi-date `achievements.dateIssued` as year-only `'YYYY & YYYY'`), strips `contact["phone"]` and generalizes granular French communes for `generalist_online_resume`, while `format_verified_header_block` injects verified candidate contact metadata (`mailto:` email, `https://` links, and localized Cover Letter date) directly into Stage 2 so the Coder never hallucinates contact URLs.
- **Explicit Target-Language Propagation & Thinking Controls:** Both Reasoner and Coder prompts explicitly inject the formatted target language (`en`, `fr`, `pt-br`), serialize professional data as valid UTF-8 JSON, control Ollama `think` mode per stage (`REASONER_THINK=true`, `CODER_THINK=false`), keep shared weights warm across stages (`OLLAMA_KEEP_ALIVE`), and defensively strip any inline `<think>...</think>` blocks before LaTeX compilation.
- **Target-Language Alphabetical Sorting:** `src/utils/skill_sorter.py` and strategy directives enforce strict case-insensitive, accent-aware (NFKD) alphabetical sorting in the target language (`en`, `fr`, `pt-br`) across all skill categories, `techStackRefs`, and Spoken Languages.
- **MongoDB Baseline Singleton Retention:** `src/db/client.py` guarantees strictly 1 `master_cv` and 1 `generalist_online_resume` per `(professionalId, targetLanguage)` by replacing prior modern (`templateUsed`) and legacy (`targetRole`) baseline records and logging or cleaning up superseded PDF URLs, while keeping `targeted_resume`, `networking_resume`, and `cover_letter` strictly append-only.
- **Standardized Crimson Visual Identity & Gold-Standard Formatting:** Across all resume and cover-letter strategies, `src/prompts/coder_prompts.py`, `src/prompts/strategy_rules.py`, and `agent-system-prompts.md` enforce the candidate's canonical crimson visual identity (`\definecolor{primary}{RGB}{165, 39, 51}`, `secondary = RGB(211, 69, 83)`, `darkgray = RGB(85, 85, 85)`), clean 2-line centered headers with mandatory `\href{mailto:...}` and `https://` links (no FontAwesome icons on Anglo-Saxon resumes or Cover Letters), fixed-argument `\resumeExperience` macros, canonical 1-page section ordering (`Professional Summary` → `Education` → `Technical & Language Skills` → `Technical Projects` with right-aligned GitHub note → `Experience` → `Achievements`), `Professional Summary` titling on every tier (including `master_cv`) with a `\hspace*{1.2em}` first-line tab (flush-left `SEEKING ...` headline reserved strictly for `networking_resume`), no `focusAreas` blocks, `\quad \textbar \quad` contact separators on every header language, black clickable topic hyperlinks (`\href{...}{\textcolor{black}{\textbf{...}}}`) across all tiers and languages, unbreakable `\mbox{}` right-aligned dates, Education without start dates, year-only `YYYY \& YYYY` multi-date achievements, French `\frenchbsetup{StandardItemLabels=true}` with explicit `label=\textbullet` nested lists, abbreviated month dates (`Expected: Jun 2027`, `Oct 2024 -- Jan 2025`), unabridged bullet text with standard Markdown `**bold**` → `\textbf{}` emphasis, 5-paragraph Cover Letters with 1-line bold recipient team + `Signature.pdf`, TikZ circular clipped photos on Continental/Master CVs, and standard black (`\textbf{...}`) candidate full names.
- **Deterministic PDF Metadata Stripping, Diagnostics & Page-Count Guard:** `src/utils/pdf_compiler.py` (`strip_latex_metadata`, `compile_detailed`) idempotently injects `\pdfinfoomitdate=1`, `\pdfsuppressptexinfo=-1`, `\ifdefined\pdftrailerid\pdftrailerid{}\fi`, and `\AtBeginDocument{\ifdefined\hypersetup\hypersetup{pdfcreator={},pdfproducer={}}\fi}` before `\begin{document}`, parses `pdflatex` error line diagnostics, counts compiled pages (flagging 1-page overflows), and supports AI-assisted LaTeX repair (`CoderAgent.fix_latex`).
- **Cloudinary Raw PDF Publishing, Profile Asset Sync & Cleanup:** `src/utils/cloudinary_client.py` uploads compiled PDFs using `resource_type="raw"` with both `asset_folder` (Dynamic Folder Mode) and `public_id` under `portfolio/{resumes|cover-letters}/{lang}/`, strips version numbers from delivery URLs, deletes and CDN-invalidates (`invalidate=true`) superseded baseline singletons, and automatically syncs `portfolio/images/profile` assets (`profile-photo-default` → `ProfilePhoto.jpg`, `profile-photo-default-light` → `ProfilePhoto_light.jpg`, `signature` → `Signature.pdf`) into the local gitignored cache (`assets/latex/`) exposed to `pdflatex` via `TEXINPUTS`.
- **Automatic Portfolio Redeploy (`pllima.com`):** `src/utils/github_deploy.py` triggers `PLL-Portfolio`'s GitHub Actions `deploy.yml` (`workflow_dispatch`) whenever a Cloudinary-hosted `generalist_online_resume` is saved so `pllima.com` fetches the newest resume URLs directly from MongoDB with zero `.env` commits.
- **Provider-Aware Company Web Research, Language & Strategy Classification:** When using Cloud Gemini (`GEMINI_USE_GOOGLE_SEARCH=true`), `src/utils/gemini_research.py` runs native Google Search Grounding on `gemini-4-hydrogen` to synthesize fresh employer profiles, engineering stacks, verified citations, language inference, and CV standards — with automatic fallback to `src/utils/company_research.py` (Wikipedia / DuckDuckGo Instant Answer / DuckDuckGo Lite dual-query research, used directly in local Ollama mode) covering 9 employer archetypes (`startup`, `scaleup`, `midsize`, `multinational`, `quant_ib`, `consulting`, `research_lab`, `public_institution`, `local_corporate`) and per-archetype evaluation rubrics.
- **Post-Web Historical Corpus Calibration & Exemplars:** After fresh web research completes, `src/utils/document_corpus.py` inspects previously approved MongoDB `resumes` and `coverLetters` (`DatabaseClient.get_historical_documents`) using resume-only cultural-standard voting (so photo-less cover letters never skew CV standards) to calibrate weak web hits or strong same-company historical resume consensus (`>= 2` docs, `>= 75%` agreement outside strict Anglo-Saxon markets) and inject a compact, token-budgeted style exemplar in the resolved language.
- **FastAPI REST & SSE Backend:** `src/api/` exposes typed endpoints for concurrent live component health diagnostics (`/api/health?probe=true` probing MongoDB, Gemini API, `Local Ollama` `/api/tags` for both configured local stage models, `pdflatex`, Tesseract OCR, Cloudinary `/ping`, and GitHub Actions workflow access with transient connection retry), repository-anchored `.env` loading (`override=True` so stale IDE terminal exports never shadow `.env`), auto-strategy resolution (`/api/strategy/resolve`), hybrid screenshot/image JD transcription (`/api/jd/extract-image` routing Cloud Gemini to native `gemini-4-hydrogen` vision and Local Ollama to lightweight CPU-only Tesseract OCR so no local vision projector ever loads into RAM), Stage 1 blueprint editing, Stage 2 LaTeX generation and SSE streaming (`/api/pipeline/latex/stream`), simultaneous `resume` + `cover_letter` (`document_mode="both"`) and multi-language baseline (`languages=["en", "fr", "pt-br"]`) real-time SSE streaming (`/api/pipeline/stream`) with periodic `: keepalive` heartbeats, CORS-safe JSON error diagnostics, ASCII-slugified output filenames (`slugify_filename_segment`), local recompilation, AI error/overflow repair, opaque artifact PDF streaming, and MongoDB/Cloudinary persistence.
- **Native Desktop Studio (Tauri 2 + React 19):** Cross-platform desktop app (`src-tauri/` + `frontend/`) with a vectorized brand icon (`StudioBrandIcon` / `favicon.svg`), an implementation-agnostic header **Execution Mode** switcher (`Cloud` vs. `Local`), quiet-when-healthy diagnostics (component status and Recheck button appear only when a live probe detects an issue, opening an interactive **System Diagnostics** breakdown), consistent disabled/blocked visual language across all controls, minimalist empty and in-flight blueprint states (hiding the Reasoner viewer until output exists), strict in-flight workspace locking (hiding unfinished document tabs and interactive controls until processing finishes or is aborted), unrestricted OS window tiling (no fixed minimum window dimensions), responsive compact-window `Configure` / `Workspace` pane switching for half/quarter-screen tiles, automatic OS light/dark theme syncing, dev-mode FastAPI `--reload`, required-field validation guards, streamlined **Job Application** workflow (multi-select `Resume` / `Cover Letter` toggles, in-person `Networking Handout` switch, automatic language and 9-archetype employer strategy inference, plus `.txt`/`.md`/image file picker, OS drag-and-drop, clipboard screenshot paste, and file-explorer path paste for job postings, company pages, or recruiter messages), minimal **Baseline CVs** workflow (`Generalist Online Resume` and `Master Reference CV` with multi-select `EN` / `FR` / `PT-BR` defaulting to all three languages at once and single-deploy **Save All** batch publishing), isolated per-slot and whole-batch `StrategyBanner` summaries, an integrated Stage 1 Markdown blueprint renderer (`Formatted` / `Edit Raw`) with `[TARGET MATCH]` / `[SECONDARY ENTRY]` badges, inline LaTeX math symbol rendering, interactive hoverable `? Why` rationale tooltips, and batch **Generate Both LaTeX** / **Generate All LaTeX (N)** conversion straight from drafted blueprints, CodeMirror 6 LaTeX editor with inline diagnostics, and embedded `pdf.js` canvas preview with clickable hyperlink annotation overlays (`https://`, `mailto:`, `tel:` opened natively via Tauri across Linux/macOS/Windows).
- **Config-Driven Strategy:** AI models are decoupled from agent logic via the `BaseAgent` interface, allowing provider transitions (e.g., Ollama, Gemini) via `.env`. The prompt engine dynamically applies linguistic, typographical, and structural rules per document type and strategy.
- **Configurable Photo Assets:** Strategy-aware profile image selection between high-resolution `ProfilePhoto.jpg` (archival/print) and compressed, EXIF-stripped `ProfilePhoto_light.jpg` (ATS portals and public web downloads).
- **Geographical Standard Adaptation:** Dynamic switching between Anglo-Saxon Standard (no photograph, no personal details, no interests, metric focus) and Continental Standard (circular photo, FontAwesome icons, mandatory interests section, compact spacing).
- **Database-Driven & Multilingual (i18n):** Career records are stored as localized MongoDB documents (English, French, Portuguese) read via environment-configured credentials (`src/config.py`).

## 🛠️ Installation & Usage

### Prerequisites
- Either a **Google Gemini API key** (`GEMINI_API_KEY`, recommended default with `gemini-4-hydrogen`) OR [Ollama](https://ollama.com/) installed locally with `qwen3.5:4b` (`ollama pull qwen3.5:4b`).
- Python 3.10+
- Node.js 20+ (for the Studio frontend).
- Rust toolchain (`rustup` / `cargo`) + OS WebView libraries (`libwebkit2gtk-4.1-dev`, `libayatana-appindicator3-dev`, `librsvg2-dev`, `patchelf` on Linux) for the native Tauri 2 desktop app.
- MongoDB instance running (local or cloud).
- `pdflatex` installed (e.g., TeX Live or MacTeX).
- Optional (for offline screenshot OCR when using Local Ollama): `tesseract-ocr` (`sudo apt install -y tesseract-ocr tesseract-ocr-fra tesseract-ocr-por` on Ubuntu/Debian).

### Setup
```bash
# Clone the repository and setup virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install project dependencies
pip install -r requirements.txt

# Set up your environment variables in .env:
# - MongoDB: MONGODB_URI, DB_NAME=portfolio
# - Hybrid LLM Providers:
#   LLM_PROVIDER=gemini (or ollama)
#   GEMINI_API_KEY=<your_google_ai_studio_key>
#   GEMINI_REASONER_MODEL=gemini-4-hydrogen, GEMINI_CODER_MODEL=gemini-4-hydrogen,
#   GEMINI_RESEARCH_MODEL=gemini-4-hydrogen, GEMINI_USE_GOOGLE_SEARCH=true
#   REASONER_MODEL=qwen3.5:4b, CODER_MODEL=qwen3.5:4b,
#   REASONER_THINK=true, CODER_THINK=false,
#   OLLAMA_KEEP_ALIVE=0, OLLAMA_NUM_CTX=4096, OLLAMA_NUM_THREADS=4
# - Cloudinary (optional, enables raw PDF publishing & baseline cleanup):
#   CLOUDINARY_URL=cloudinary://<api_key>:<api_secret>@<cloud_name>
#   (or split: CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, CLOUDINARY_API_SECRET)
# - GitHub Portfolio Redeploy (optional, triggers workflow_dispatch on public CV save):
#   GITHUB_DEPLOY_TOKEN, GITHUB_PORTFOLIO_REPO, GITHUB_PORTFOLIO_WORKFLOW=deploy.yml
```

### Run the CLI
Generate resumes or cover letters with optional target parameters, full job description text/files, strategies, and profile photo assets:
```bash
python src/main.py [document_type] [language] --role [role] --company [company] --country [country] --strategy [strategy] --profile-photo [asset] --jd-file [path/to/jd.txt]

# Examples:
# Targeted ATS Resume with a real job description file (Default strategy)
python src/main.py resume en --role software-engineer --company amazon --country germany --strategy targeted_resume --jd-file job_posting.txt

# Networking In-Person Resume
python src/main.py resume en --strategy networking_resume

# Master Reference CV
python src/main.py resume en --strategy master_cv --profile-photo ProfilePhoto.jpg

# Privacy-Hardened Generalist Online Resume (Public Web Download)
python src/main.py resume en --strategy generalist_online_resume --profile-photo ProfilePhoto_light.jpg

# Tailored Cover Letter
python src/main.py cover_letter fr --role data-scientist --company google --country france
```

### Run as a Native Desktop App (Tauri 2 — Linux / macOS / Windows)
The Tauri 2 shell (`src-tauri/`) automatically starts your local Python FastAPI server (`127.0.0.1:8000`) on launch and terminates it cleanly on exit (or reuses it if already running):
```bash
# Development desktop window (launches Vite + FastAPI automatically)
npm --prefix frontend run tauri:dev

# Build native installers (.AppImage/.deb on Linux, .dmg on macOS, .msi/.exe on Windows)
npm --prefix frontend run tauri:build
```

### Run the Visual Studio in a Browser (FastAPI + Vite Dev)
Open two terminals:
```bash
# Terminal 1 — Local FastAPI backend (Swagger docs at http://127.0.0.1:8000/docs)
uvicorn src.api.app:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — React + TypeScript + CodeMirror 6 + pdf.js frontend (http://127.0.0.1:5173)
npm --prefix frontend install
npm --prefix frontend run dev
```

The generated LaTeX source and compiled PDF are saved in a Cloudinary-compatible, language-aware folder structure inside `output/` (e.g., `output/resumes/en/2026-09-04_14-30-00_software-engineer_amazon_germany_en_resume.pdf`).

### Running Tests
```bash
# Backend tests (zero warnings enforced)
python -W error -m unittest discover -s tests -v

# Frontend tests, typecheck, lint (0 warnings), and production build
npm --prefix frontend run test
npm --prefix frontend run typecheck
npm --prefix frontend run lint
npm --prefix frontend run build

# Tauri 2 Rust tests and strict Clippy
cargo test --manifest-path src-tauri/Cargo.toml
cargo clippy --manifest-path src-tauri/Cargo.toml --all-targets -- -D warnings
```

## 🗺️ Roadmap

See [ROADMAP.md](ROADMAP.md) for the 4-phase product vision and desktop platform architecture (Phase 1 Document Studio, Phase 2 Career CMS & Multimodal Intake, Phase 3 Job Discovery / Assisted Applications / Multi-Machine Sync, and Phase 4 Multi-User Platform Support), and [BACKLOG_FIXES.md](BACKLOG_FIXES.md) for screenshot-verified QA issues, cursor/UI polish items, LaTeX formatting audits, and Cloud API cost telemetry queued for upcoming commits.

## 🐛 Troubleshooting

### VS Code Pyrefly / Pylance Missing Imports
If VS Code displays import errors for `ollama`, `pymongo`, or `dotenv`, verify that the editor uses the virtual environment interpreter:
1. Ensure `.venv` exists in the repository root.
2. Open the Command Palette (`Ctrl+Shift+P`).
3. Select **Python: Select Interpreter** and point to `./.venv/bin/python`.
4. Reload the window (**Developer: Reload Window**).
