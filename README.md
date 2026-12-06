# Crochet Pattern Customizer & Generator

A FastAPI + PostgreSQL web application for parsing, customizing, and tracking crochet patterns—built for working through detailed graphgan and multi-color projects with stitch-by-stitch progress tracking, custom yarn palette previews, an interactive tapestry color chart, JSON progress backups, and printer-friendly PDF exports.

## Features

- **Hybrid PDF-to-AST Ingestion (`services/pdf_parser.py`):**
  - Uses **PyMuPDF** to extract clean, column-ordered text while stripping repeating page headers and footers.
  - Deterministically parses row-by-row tapestry color runs and repeat blocks (`[1 Lt Green, 2 Neon] × 2`) in Python for zero-token row accuracy, paired with OpenRouter structured outputs (`gpt-4o-mini`) to extract supplies, yarn brands, skein counts, gauge, and per-pattern colorway aliases.
  - Caches parsed AST JSON files locally under `.cache/parsed_patterns/` to avoid duplicate API calls.
- **Dynamic Pattern Compiler (`services/pattern_compiler.py`):**
  - **US ↔ UK Terminology:** Converts stitch codes seamlessly (`sc` ↔ `dc`, `hdc` ↔ `htr`, `dc` ↔ `tr`, etc.).
  - **Right-Handed / Left-Handed Mirroring:** Reverses worked stitch sequences on flat/tapestry rows for left-handed crocheters while preserving stitch counts.
  - **Yarn Weight, Hook & Gauge Scaling:** Recalculates yardage/skein requirements and finished dimensions using Craft Yarn Council (CYC) defaults or custom user swatch measurements.
  - **Custom Swatch Gauge:** Enter measured stitch and row counts over a custom swatch size to refine finished dimension and yardage calculations, or leave blank to use standard Craft Yarn Council defaults.
  - **Per-Pattern Color Pill Mapping:** Links yarn brands and colorway names (e.g., `ANTIQUETEAL` → `Teal`) directly to high-contrast color badges across both the supplies list and row instructions.
- **Interactive Row Tracker (`templates/pattern_view.html`):**
  - Clickable row checkboxes with `localStorage` progress persistence per pattern and section.

### Saved Pattern Library (`index.html`)
- **PDF Upload & Parsing:** Upload `.pdf` patterns via `/patterns/upload` and manage saved patterns (open customizer or delete patterns).
- **Live Search & Sorting:** Filter saved patterns by title, designer, yarn, or metadata, and sort by **Default Order**, **Title (A → Z)**, **Title (Z → A)**, or **Designer (A → Z)**.
- **Saved Progress Badges:** Automatically reads `localStorage` on load and after filtering/sorting to display completed row counts or in-progress stitch counts next to patterns with saved progress.

## Tech Stack

- **Backend:** Python 3.13, FastAPI, Uvicorn, Pydantic v2
- **Database & Migrations:** PostgreSQL, SQLAlchemy (asyncpg), Alembic
- **PDF & AI Parsing:** PyMuPDF (`fitz`), OpenAI SDK via OpenRouter
- **Frontend:** Jinja2 HTML templates, vanilla CSS/JS
- **Package Management:** `uv`

## Project Structure

Pattern_Generator/
├── alembic/                  # Database migration environment and versions
├── models/
│   └── pattern.py            # SQLAlchemy ORM models (Pattern, Supply, Section, Row)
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
│   ├── index.html            # Pattern library, search/sort toolbar, progress badges, & PDF upload UI
│   └── pattern_view.html     # Interactive customized pattern & row tracker view
├── alembic.ini               # Alembic migration configuration
├── database.py               # Async SQLAlchemy engine & session setup
├── main.py                   # FastAPI routes, static mount, and server entrypoint
├── pyproject.toml            # Project configuration and dependencies managed by uv
├── README.md                 # Project documentation
├── requirements.txt          # Pinned/minimum Python dependencies
└── uv.lock                   # Locked dependency graph
