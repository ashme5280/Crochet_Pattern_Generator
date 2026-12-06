# Crochet Pattern Customizer & Generator

A full-stack FastAPI and PostgreSQL web application that parses crochet PDFs—including multi-color tapestry graphgans—into a structured Abstract Syntax Tree (AST) and dynamically recompiles them for custom terminology, handedness, yarn weights, hook sizes, personal gauge swatches, and color palettes.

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

```text
Crochet_Pattern_Generator/
├── alembic/                  # Database migration environment and versions
├── models/
│   └── pattern.py            # SQLAlchemy ORM models (Pattern, Supply, Section, Row)
├── schemas/
│   └── pattern_ast.py        # Pydantic canonical AST & color specification models
├── services/
│   ├── pdf_parser.py         # PyMuPDF extraction, deterministic tapestry parser, & LLM metadata parser
│   ├── pattern_compiler.py   # Terminology, handedness, gauge, & supply scaling engine
│   └── repository.py         # Async PostgreSQL persistence and AST reconstruction
├── templates/
│   ├── index.html            # Pattern library & PDF upload UI
│   └── pattern_view.html     # Interactive customized pattern & row tracker view
├── database.py               # Async SQLAlchemy engine & session setup
├── main.py                   # FastAPI routes and server entrypoint
├── alembic.ini               # Alembic configuration
└── pyproject.toml            # Project dependencies managed by uv
└── requirements.txt          # Python dependencies exported via uv
