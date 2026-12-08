# job-copilot-mcp

![CI](https://github.com/MLwithDyy/job-copilot-mcp/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
![License](https://img.shields.io/badge/license-MIT-green)

Local-first **Model Context Protocol (MCP) Server** and **Human-in-the-Loop (HITL) Job Application Copilot** for automating job discovery, semantic ranking, and tailored application drafting across four Indonesian job portals (JobStreet, Glints, LinkedIn Guest, and Kalibrr).

Designed with a **zero-API-cost, hardware-aware architecture** that combines local CPU semantic filtering with a timeout-bounded LLM cascade router (Cloud Free-Tier APIs with automatic fallback to quantized local models on 4GB VRAM GPUs).

---

## System Architecture

```mermaid
flowchart TD
    A[Playwright Scraper<br/>4 Portals] -->|Filter & Extract| B[(SQLite + SHA-256 Dedup)]
    B -->|Filter NEW Jobs| C[CPU Semantic Ranker<br/>multilingual-e5-small]
    C -->|Top-K Relevant Jobs| D[Pydantic AI Cascade Router]
    D -->|Primary| E[Cloud Free-Tier LLMs]
    D -->|Fallback on 503 / 429 / >25s| F[Local Ollama qwen2.5:3b<br/>4GB VRAM]
    E & F -->|Structured ApplicationKit| B
    B -->|Expose 6 Bounded MCP Tools| G[FastMCP Server]
    B -->|Visual Pipeline Tracker| H[Streamlit Dashboard]
    G -->|Platform-Aware HITL| A
```

---

## Key Engineering Highlights

* **Pre-LLM Filtering Funnel:** Eliminates duplicate postings via deterministic `SHA-256` content hashing (`company | title | description[:500]`), excludes senior/managerial roles via regex rules in `src/browser/selectors.py`, and scores entry/mid-level listings locally on CPU using `intfloat/multilingual-e5-small` before invoking any generative model.
* **Fact-Constrained Prompting & Schema Validation:** Enforces strict structured outputs (`ApplicationKit` via **Pydantic AI**) anchored to verified candidate facts in `data/profile_facts.json`, while wrapping untrusted external job descriptions inside `<job_description>` tags to resist prompt injection.
* **Timeout-Bounded Cascade Router:** Caps each provider request at 25 seconds, skips unavailable endpoints (`503`/`429`) for the remainder of a batch run, and falls back to a quantized local `qwen2.5:3b` model via **Ollama** (`http://localhost:11434/v1`).
* **Multi-Source Extraction & Decoupled Selectors:** Combines authenticated Playwright sessions (JobStreet, Glints) with headless public endpoints and `schema.org` JSON-LD parsing (LinkedIn Guest, Kalibrr), centralizing all portal locators in `src/browser/selectors.py`.
* **Platform-Aware Human-in-the-Loop (HITL) Safety:** Preserves authenticated sessions via `launch_persistent_context`, auto-fills cover letters on JobStreet, copies tailored cover letters to the system clipboard for LinkedIn/Kalibrr/Glints external flows, and always pauses before employer screening questions and final submission.

---

## Measured Benchmarks & Evaluation

Measured locally on **AMD Ryzen 5 5600H (CPU), 16 GB RAM, NVIDIA RTX 3050 (4 GB VRAM)** across deduplicated postings stored in SQLite:

| Component / Test Suite | Workload | Measured Result |
| :--- | :--- | :--- |
| **CPU Semantic Ranker** (`multilingual-e5-small`) | Cold model load + cosine scoring on 29 `NEW` jobs | **30.54 s** total (~1.05 s/job incl. startup) |
| **Grounding & Injection Eval** (`tests/eval_grounding.py`) | 5 structured cases (ID/EN roles, missing-skill honesty, prompt injection & system prompt exfiltration) | **5 / 5 passed (100%)** in 76.78 s (incl. 3 upstream `503`/25s timeout fallbacks) |
| **Unit & MCP Handshake Suite** (`pytest`) | SHA-256 dedup, SQLite upsert, schema validation, multi-platform routing, `.gitignore` guard, and MCP `stdio` tool registration | **12 / 12 passed** in 21.44 s |
| **API Cost** | Scraping, deduplication, semantic ranking, and free-tier / local fallback drafting | **$0.00** |

---

## Dashboard Preview

![Job Copilot MCP Dashboard](assets/dashboard.png)

---

## Project Structure

```text
job-copilot-mcp/
├── .github/
│   └── workflows/
│       └── ci.yml                 # Matrix CI testing across Python 3.11–3.13
├── pyproject.toml                 # Dependencies (uv) and pytest configuration
├── README.md                      # Architecture, benchmarks, and setup documentation
├── LICENSE                        # MIT License
├── assets/
│   └── dashboard.png              # Streamlit application tracker preview
├── data/
│   └── profile_facts.example.json # Public candidate profile template
├── src/
│   ├── server.py                  # FastMCP Server exposing 6 bounded pipeline tools
│   ├── dashboard.py               # Streamlit pipeline tracker & draft inspector
│   ├── browser/
│   │   ├── session.py             # Persistent Playwright browser context
│   │   ├── selectors.py           # Centralized DOM locators & negative title filters
│   │   ├── scraper.py             # JobStreet & Glints job extractor
│   │   └── prefill.py             # HITL cover letter auto-filler
│   ├── intelligence/
│   │   ├── ranker.py              # Local CPU cosine-similarity ranker
│   │   └── agent.py               # Pydantic AI structured drafting & timeout cascade router
│   └── storage/
│       └── db.py                  # SQLite schema and SHA-256 deduplication
└── tests/
    ├── eval_grounding.py          # Fact-grounding & prompt-injection evaluation script
    ├── test_pipeline.py           # Unit tests for hashing, DB deduplication, and schemas
    └── test_mcp_and_security.py   # MCP stdio handshake & gitignore privacy guard tests
```

---

## Setup & Installation

### 1. Clone & Install Dependencies
Requires Python 3.11+ and [`uv`](https://docs.astral.sh/uv/):

```bash
git clone https://github.com/MLwithDyy/job-copilot-mcp.git
cd job-copilot-mcp

uv venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1

uv sync --locked
uv run playwright install chromium
```

### 2. Configure Profile Ground Truth & Environment
1. Copy the profile template and fill in your verified CV facts (including `target_roles` used automatically by the scraper):
   ```bash
   cp data/profile_facts.example.json data/profile_facts.json
   ```
2. *(Optional)* Create a `.env` file if you want to prioritize cloud free-tier LLMs before falling back to local Ollama:
   ```env
   GEMINI_API_KEY=your_gemini_api_key
   GROQ_API_KEY=your_groq_api_key
   ```
3. *(Optional)* Pull the local fallback model via [Ollama](https://ollama.com/):
   ```bash
   ollama pull qwen2.5:3b
   ```

---

## Usage

### Step 1: Authenticate Portal Sessions Once *(Optional for LinkedIn & Kalibrr)*
LinkedIn Guest and Kalibrr run headlessly without account login. To include JobStreet and Glints, launch the persistent browser context and log in once (cookies are saved locally in `data/browser_profile/`):

```bash
uv run python -m src.browser.session login
```

### Step 2: Run the Discovery & Drafting Pipeline
```bash
# 1. Scrape latest postings across all 4 portals based on target_roles in profile_facts.json
uv run python -m src.browser.scraper

# 2. Score all NEW jobs locally on CPU
uv run python -m src.intelligence.ranker

# 3. Generate tailored cover letters & screening Q&A for Top-K matches
uv run python -m src.intelligence.agent
```

### Step 3: Review & Apply (HITL) or Open Dashboard
* **Launch the Streamlit Pipeline Tracker:**
  ```bash
  uv run streamlit run src/dashboard.py
  ```
* **Open a prepared job (`job_id=24`) in browser (auto-fills JobStreet or copies cover letter to clipboard for LinkedIn/Kalibrr/Glints):**
  ```bash
  uv run python -m src.browser.prefill 24
  ```

### Step 4: Connect as an MCP Server
Add the following entry to your MCP client configuration (VS Code GitHub Copilot / Claude Desktop):

```json
{
  "mcpServers": {
    "job-copilot": {
      "command": "uv",
      "args": [
        "--directory",
        "/path/to/job-copilot-mcp",
        "run",
        "python",
        "-m",
        "src.server"
      ]
    }
  }
}
```

#### Exposed MCP Tools
| Tool | Description |
| :--- | :--- |
| `scrape_jobs` | Scrapes JobStreet, Glints, LinkedIn, and Kalibrr postings (optional `platforms` filter, capped at 25/source). |
| `rank_jobs` | Computes CPU semantic similarity scores for all `NEW` listings. |
| `generate_application_kits` | Runs the Pydantic AI cascade router to draft cover letters & screening answers (capped at top 10). |
| `list_jobs` | Lists stored jobs filtered by pipeline status (`NEW`, `RANKED`, `PREPARED`, `APPLIED`, `SKIPPED`) and optional `platform`. |
| `get_job_kit` | Retrieves full job details, match reasoning, cover letter, and screening Q&A. |
| `update_job_status` | Updates the tracking status of a job posting. |

---

## Testing & Evaluation

```bash
# Run unit tests & MCP stdio handshake verification
uv run pytest -v

# Run fact-grounding & prompt-injection evaluation suite
uv run python -m tests.eval_grounding
```

---

## Limitations & Failure Modes

* **Portal DOM & Rate-Limit Sensitivity:** JobStreet and Glints periodically update front-end attributes (requiring locator updates in `src/browser/selectors.py`), while LinkedIn's unauthenticated guest endpoint may rate-limit bursts of requests with HTTP `429`.
* **Small Local Model Variance:** When all cloud providers are unavailable and the router falls back to `qwen2.5:3b`, occasional Indonesian/English code-switching or stricter schema retries may occur compared to larger cloud models.
* **Manual Screening Questions:** Employer-specific knockout questions (e.g., radio buttons, custom dropdowns, or numeric salary inputs) are intentionally left for manual completion during the HITL checkpoint.

---

## Responsible Automation & Privacy

* **Human-in-the-Loop Enforcement:** Never performs unattended mass submissions; every application requires explicit human review of employer screening questions and final submission.
* **Conservative Rate Limiting:** Uses randomized human-like navigation delays, bounded MCP tool parameters, and local deduplication to minimize portal requests.
* **Local-First Data Isolation:** Browser sessions (`data/browser_profile/`), SQLite records (`data/jobs.db`), API keys (`.env`), and personal CV facts (`data/profile_facts.json`) remain strictly local and excluded from version control.

---

## License

MIT License — Copyright (c) 2026 Mahdy Firmansyah.