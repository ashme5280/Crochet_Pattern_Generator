# Crochet Pattern Customizer & Generator (`patterns.ashme5280.com`)

A FastAPI + PostgreSQL web application for parsing, customizing, and tracking crochet patterns—built for **ashme5280** members working through detailed graphgan and multi-color projects with account-synced stitch-by-stitch progress tracking, custom yarn palette previews, an interactive tapestry color chart, JSON progress backups, and printer-friendly PDF exports.

## Features

- **Shopify Customer Account Auth & Appstle Membership Sync (`routers/shopify_auth.py`):**
  - Authenticates customers via **Shopify Customer Account OAuth 2.0 / OIDC** (`authlib`) with server-side **Redis** session storage (sliding 7-day TTL).
  - Queries the **Shopify Admin GraphQL API** on sign-in and listens to HMAC-SHA256 verified **`POST /webhooks/shopify/customers-update`** webhooks to sync Appstle membership tags (`is_active_member`, `membership_tier`) immediately across PostgreSQL and active Redis sessions.
  - Enforces Admin-only upload/catalog management and tier-gated pattern access.
- **Hybrid PDF-to-AST Ingestion (`services/pdf_parser.py`):**
  - Uses **PyMuPDF** (`fitz`) to extract clean, column-ordered text while stripping repeating page headers and footers.
  - Deterministically parses row-by-row tapestry color runs and repeat blocks (`[1 Lt Green, 2 Neon] × 2`) in Python for zero-token row accuracy, paired with OpenRouter structured outputs (`gpt-4o-mini`) to extract supplies, yarn brands, skein counts, gauge, and per-pattern colorway aliases.
  - Caches parsed AST JSON files locally under `.cache/parsed_patterns/` to avoid duplicate API calls.
- **Dynamic Pattern Compiler (`services/pattern_compiler.py`):**
  - **US ↔ UK Terminology:** Converts stitch codes seamlessly (`sc` ↔ `dc`, `hdc` ↔ `htr`, `dc` ↔ `tr`, etc.).
  - **Right-Handed / Left-Handed Mirroring:** Reverses worked stitch sequences on flat/tapestry rows for left-handed crocheters while preserving stitch counts.
  - **Yarn Weight, Hook & Gauge Scaling:** Recalculates yardage/skein requirements and finished dimensions using Craft Yarn Council (CYC) defaults or custom user swatch measurements.
  - **Per-Pattern Color Pill Mapping:** Links yarn brands and colorway names (e.g., `ANTIQUETEAL` → `Teal`) directly to high-contrast color badges across both the supplies list and row instructions.
- **Account-Synced Interactive Tracker & Customizer (`templates/pattern_view.html`):**
  - Persists completed rows, per-row stitch counts, and custom yarn palette overrides directly to PostgreSQL (`PatternProgress`) per signed-in customer, with `localStorage` fallback and JSON backup export/import.
  - Includes an HTML5 canvas tapestry chart renderer, per-section jump-to-row and color/text filters, live shade contrast picker, and printer-friendly PDF export (`services/pdf_exporter.py`).
- **Shared Member Pattern Catalog (`templates/index.html`):**
  - Admin PDF upload (`/patterns/upload`), publish/tier visibility controls, live search, sorting (**Default Order**, **Title A → Z / Z → A**, **Designer A → Z**), and saved progress badges.

## Tech Stack

- **Backend:** Python 3.13, FastAPI, Uvicorn, Pydantic v2
- **Database & Migrations:** PostgreSQL, SQLAlchemy (asyncpg), Alembic
- **Sessions & Auth:** Redis (`redis.asyncio`), Authlib (Shopify OIDC), Shopify Admin GraphQL & Webhooks
- **PDF & AI Parsing:** PyMuPDF (`fitz`), `fpdf2`, OpenAI SDK via OpenRouter
- **Frontend:** Jinja2 HTML templates, vanilla CSS/JS
- **Package Management:** `uv`

## Project Structure

```text
Pattern_Generator/
├── alembic/
│   ├── versions/             # Database schema migrations
│   ├── env.py
│   ├── README
│   └── script.py.mako
├── app/
│   ├── models/
│   │   └── customer_pattern.py # Customer pattern ownership/progress models
│   └── routers/
│       └── customer_patterns.py # Customer pattern & progress API endpoints
├── models/
│   ├── customer.py           # ShopifyCustomer & PatternProgress ORM models
│   └── pattern.py            # Shared catalog Pattern, Supply, Section, & Row ORM models
├── routers/
│   └── shopify_auth.py       # Shopify OIDC login/callback, Redis sessions, Admin & webhook sync
├── schemas/
│   └── pattern_ast.py        # Pydantic canonical AST & color specification models
├── services/
│   ├── pattern_compiler.py   # Terminology, handedness, gauge, & supply scaling engine
│   ├── pdf_exporter.py       # Printer-friendly PDF generation for customized patterns
│   ├── pdf_parser.py         # PyMuPDF extraction, deterministic tapestry parser, & metadata parser
│   └── repository.py         # Async PostgreSQL persistence and AST reconstruction
├── src/
│   └── pattern_generator/
│       └── __init__.py       # Package metadata
├── static/
│   ├── css/
│   │   └── pattern_view.css  # Styles for pattern customizer, palette editor, chart preview, & tracker
│   └── js/
│       ├── pattern_chart.js    # Interactive HTML5 canvas tapestry chart renderer & row jump
│       ├── pattern_filters.js  # Per-section jump-to-row, text/color filter, & hide-completed controls
│       ├── pattern_palette.js  # Live yarn shade picker, contrast calculation, & palette persistence
│       └── pattern_progress.js # Row/stitch progress tracking, overall progress bar, & JSON export/import
├── templates/
│   ├── index.html            # Pattern catalog, search/sort toolbar, progress badges, & Admin PDF upload UI
│   └── pattern_view.html     # Interactive customized pattern & row tracker view
├── alembic.ini               # Alembic migration configuration
├── database.py               # Async SQLAlchemy engine & session setup
├── main.py                   # FastAPI routes, static mount, and server entrypoint
├── pyproject.toml            # Project configuration and dependencies managed by uv
├── README.md                 # Project documentation
├── requirements.txt          # Pinned Python dependencies
└── uv.lock                   # Locked dependency graph
