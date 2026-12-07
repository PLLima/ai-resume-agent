# AI Resume & Cover Letter Architect

**AI Resume & Cover Letter Architect** is a privacy-first, automated career document generator. Instead of manually editing CVs, this system treats a professional's career history as a centralized NoSQL database (MongoDB).

By running a sequential dual-LLM pipeline locally via Ollama, professional data remains within your local environment.

## 🧠 Architecture

The system uses two specialized models operating in sequence:

1. **The Reasoner (Llama 3.1):**
   Analyzes the target Job Description and cross-references it with your MongoDB career database to select the relevant experiences, skills, and projects. It outputs a structured blueprint tagging each entry as either `[TARGET MATCH]` or `[SECONDARY ENTRY]`, enforcing strategy-specific cardinality limits (e.g., Continental 1-flagship budgets).

2. **The Coder (Qwen 2.5 Coder):**
   Consumes the Reasoner's tagged blueprint and filtered JSON data to generate compilable LaTeX code based on dynamic strategy rules, standardized black candidate-name header styling, PDF metadata hygiene directives, and configurable profile photo assets (`{profile_photo_filename}`).

## 📑 5-Tier Document Ecosystem

The architecture supports five distinct document strategies:

1. **Master CV (`master_cv`):** Comprehensive reference containing all career data without omissions. Unconstrained by page limits; uses anti-chronological sorting (including `achievements` by `dateIssued` descending), page-break controls (`\needspace`), `ProfilePhoto.jpg`, and singleton-per-language retention in MongoDB (`en`, `fr`, `pt-br`).
2. **Targeted Resume (`targeted_resume`):** Strict 1-page ATS-optimized resume tailored to a job posting. Adheres to geographical standard budgets (Continental 1-flagship entry vs. Anglo-Saxon metric density), defaults to `ProfilePhoto_light.jpg`, and persists append-only in MongoDB.
3. **Networking Resume (`networking_resume`):** Strict 1-page condensed resume designed for in-person events and career fairs. Employs modular en-dash summaries, single-bullet STAR descriptions (`briefDescription`), excludes achievements to preserve vertical space, and persists append-only in MongoDB.
4. **Generalist Online Resume (`generalist_online_resume`):** Privacy-hardened, strict 1-page baseline for public portfolio downloads. Selects exactly 3 experiences, 3 projects (rendered with `briefDescription`), and up to 3 non-redundant achievements (excluding awards already stated in Education's `resumeDescription`, such as the BRAFITEC scholarship); omits `contact.phone` at both the data-sanitization and prompt layers; restricts contact channels to public aliases (`contact@pllima.com`, website, LinkedIn, GitHub); generalizes locations to metropolitan/country granularity; defaults to EXIF-stripped `ProfilePhoto_light.jpg`; and enforces singleton-per-language retention in MongoDB (`en`, `fr`, `pt-br`).
5. **Cover Letter (`cover_letter`):** Tailored 1-page cover letter matching job requirements and company profile, with digital signature integration (`Signature.pdf`) and append-only persistence in MongoDB.

## ✨ Features

- **Privacy-First & Defense-in-Depth Sanitization:** Local execution via Ollama by default. For `generalist_online_resume`, `src/utils/data_sanitizer.py` strips `contact["phone"]` and generalizes granular French communes before the Reasoner or Coder ever sees the payload.
- **Target-Language Alphabetical Sorting:** `src/utils/skill_sorter.py` and strategy directives enforce strict case-insensitive, accent-aware (NFKD) alphabetical sorting in the target language (`en`, `fr`, `pt-br`) across all skill categories, `techStackRefs`, and Spoken Languages.
- **MongoDB Baseline Singleton Retention:** `src/db/client.py` guarantees strictly 1 `master_cv` and 1 `generalist_online_resume` per `(professionalId, targetLanguage)` by replacing prior modern (`templateUsed`) and legacy (`targetRole`) baseline records and logging or cleaning up superseded PDF URLs, while keeping `targeted_resume`, `networking_resume`, and `cover_letter` strictly append-only.
- **Standardized Header Styling:** Across all resume strategies, the candidate's full name in the header is rendered strictly in standard black (`\textbf{...}`), reserving `primary` exclusively for section headings, section rules, and the circular profile photo border.
- **Deterministic PDF Metadata Stripping:** `src/utils/pdf_compiler.py` (`strip_latex_metadata`) automatically and idempotently injects `\pdfinfoomitdate=1`, `\pdfsuppressptexinfo=-1`, `\ifdefined\pdftrailerid\pdftrailerid{}\fi`, and `\AtBeginDocument{\ifdefined\hypersetup\hypersetup{pdfcreator={},pdfproducer={}}\fi}` before `\begin{document}` to prevent leaking build timestamps, OS details, filesystem paths, or TeX toolchain versions.
- **Config-Driven Strategy:** AI models are decoupled from agent logic via the `BaseAgent` interface, allowing provider transitions (e.g., Ollama, Gemini) via `.env`. The prompt engine dynamically applies linguistic, typographical, and structural rules per document type and strategy.
- **Configurable Photo Assets:** Strategy-aware profile image selection between high-resolution `ProfilePhoto.jpg` (archival/print) and compressed, EXIF-stripped `ProfilePhoto_light.jpg` (ATS portals and public web downloads).
- **Geographical Standard Adaptation:** Dynamic switching between Anglo-Saxon Standard (no photograph, no personal details, no interests, metric focus) and Continental Standard (circular photo, FontAwesome icons, mandatory interests section, compact spacing).
- **Database-Driven & Multilingual (i18n):** Career records are stored as localized MongoDB documents (English, French, Portuguese) read via environment-configured credentials (`src/config.py`).

## 🛠️ Installation & Usage

### Prerequisites
- [Ollama](https://ollama.com/) installed and running locally.
- Models downloaded: `llama3.1` and `qwen2.5-coder:14b` (or `7b`).
- Python 3.10+
- MongoDB instance running (local or cloud).
- `pdflatex` installed (e.g., TeX Live or MacTeX).

### Setup
```bash
# Clone the repository and setup virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install project dependencies
pip install -r requirements.txt

# Set up your environment variables
cp .env.example .env
# Edit .env to add your MongoDB URI and set your preferred AI models.
# You can also configure OLLAMA_NUM_CTX in .env to balance memory usage
# with context limits (e.g., set to 8192 or 4096).
```

### Run the CLI
Generate resumes or cover letters with optional target parameters, strategies, and profile photo assets:
```bash
python src/main.py [document_type] [language] --role [role] --company [company] --country [country] --strategy [strategy] --profile-photo [asset]

# Examples:
# Targeted ATS Resume (Default strategy)
python src/main.py resume en --role software-engineer --company amazon --country germany --strategy targeted_resume

# Networking In-Person Resume
python src/main.py resume en --strategy networking_resume

# Master Reference CV
python src/main.py resume en --strategy master_cv --profile-photo ProfilePhoto.jpg

# Privacy-Hardened Generalist Online Resume (Public Web Download)
python src/main.py resume en --strategy generalist_online_resume --profile-photo ProfilePhoto_light.jpg

# Tailored Cover Letter
python src/main.py cover_letter fr --role data-scientist --company google --country france
```

The generated LaTeX source and compiled PDF are saved in a Cloudinary-compatible, language-aware folder structure inside `output/` (e.g., `output/resumes/en/2026-09-04_14-30-00_software-engineer_amazon_germany_en_resume.pdf`).

### Running Tests
```bash
python -m unittest discover -s tests -v
# Or with pytest installed:
pytest -v
```

## 🐛 Troubleshooting

### VS Code Pyrefly / Pylance Missing Imports
If VS Code displays import errors for `ollama`, `pymongo`, or `dotenv`, verify that the editor uses the virtual environment interpreter:
1. Ensure `.venv` exists in the repository root.
2. Open the Command Palette (`Ctrl+Shift+P`).
3. Select **Python: Select Interpreter** and point to `./.venv/bin/python`.
4. Reload the window (**Developer: Reload Window**).
