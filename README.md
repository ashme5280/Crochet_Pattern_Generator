# Crochet Pattern Customizer & Generator (`patterns.ashme5280.com`)

A FastAPI + PostgreSQL web application for parsing, customizing, and tracking crochet patterns—built for **ashme5280** members and buyers working through detailed graphgan and multi-color projects with account-synced stitch-by-stitch progress tracking, custom yarn palette previews, an interactive tapestry color chart, progress photos, community gallery sharing, JSON progress backups, and printer-friendly PDF exports.

## Features

- **Shopify Customer Account Auth, Tier Gating & SKU Tag Sync (`routers/shopify_app.py` / `routers/shopify_auth.py`):**
  - Authenticates customers via **Shopify Customer Account OAuth 2.0 / OIDC** (`authlib`) with server-side **Redis** session storage (sliding 7-day TTL).
  - Queries the **Shopify Admin GraphQL API** for customer tags (`membership_tier`, `is_active_member`, and full normalized tag sets cached in Redis sessions) and supports HMAC-SHA256 verified **`POST /webhooks/shopify/customers-update`** webhooks where configured.
  - Enforces three-tier pattern visibility in `can_access_pattern()`:
    - **Blank tag:** Free patterns accessible to all signed-in accounts.
    - **`sku-<sku>` tag:** Paid individual patterns unlocked for buyers whose Shopify account carries that tag (automated via Shopify Flow using `sku-{{ item.sku | downcase | strip }}` inside a loop over `order.lineItems` on paid orders).
    - **Membership tags (e.g., `the-knotty-club`, `appstle_member`):** Member-exclusive patterns and features gated to active Appstle subscribers.
  - Enforces Admin-only upload, override, and media management controls.
- **YarnAPI Saved Palette Proxy & Handoff Auth (`app/routers/yarn_proxy.py`, `app/routers/palettes.py`, `handoff.py`):**
  - Proxies palette import requests from `Pattern_Generator` to `YarnAPI` (`/apps/yarn/api/palettes/saved`, supporting `scope=all|mine` and `pinned` filtering) using short-lived HMAC-SHA256 `X-Handoff-Token` headers signed and verified via stdlib-only `handoff.py` (`sign_handoff_token` / `verify_handoff_token`).
  - Exposes `/api/palettes/saved` routes in `app/routers/palettes.py` with handoff verification and forwards `ETag`, `Cache-Control`, and `304 Not Modified` responses cleanly.
- **Hybrid PDF-to-AST Ingestion (`services/pdf_parser.py`):**
  - Uses **PyMuPDF** (`fitz`) to extract clean, column-ordered text while stripping repeating page headers and footers.
  - Deterministically parses row-by-row tapestry color runs and repeat blocks (`[1 Lt Green, 2 Neon] × 2`) in Python for zero-token row accuracy, paired with OpenRouter structured outputs (`gpt-4o-mini`) to extract supplies, yarn brands, skein counts, gauge, and per-pattern colorway aliases.
  - Caches parsed AST JSON files locally under `.cache/parsed_patterns/` to avoid duplicate API calls.
- **Dynamic Pattern Compiler (`services/pattern_compiler.py`):**
  - **US ↔ UK Terminology:** Converts stitch codes seamlessly (`sc` ↔ `dc`, `hdc` ↔ `htr`, `dc` ↔ `tr`, etc.).
  - **Right-Handed / Left-Handed Mirroring:** Reverses worked stitch sequences on flat/tapestry rows for left-handed crocheters while preserving stitch counts.
  - **Yarn Weight, Hook & Gauge Scaling:** Recalculates yardage/skein requirements and finished dimensions using Craft Yarn Council (CYC) defaults or custom user swatch measurements.
  - **Per-Pattern Color Pill Mapping:** Links yarn brands and colorway names (e.g., `ANTIQUETEAL` → `Teal`) directly to high-contrast color badges across both the supplies list and row instructions.
- **Account-Synced Interactive Tracker & Customizer (`templates/pattern_view.html` + `templates/partials/pattern_view/`):**
  - Persists completed rows, per-row stitch counts, and custom yarn palette overrides directly to PostgreSQL (`PatternProgress`) per signed-in customer, with `localStorage` fallback and JSON backup export/import.
  - Includes an HTML5 canvas tapestry chart renderer, per-section jump-to-row and color/text filters, live shade contrast picker, and printer-friendly PDF export (`services/pdf_exporter.py`).
  - Provides a shared lightbox modal (`#ashme-lightbox`) with zoom controls (**+ / − / 100%**, click-to-zoom, wheel zoom) and **← / →** arrow navigation scoped per photo group (profile photo, additional pattern photos, collapsible **My Uploaded Photos**, and collapsible **Community WIP & Finished Photos for This Pattern**).
- **Progress Photos, Community Gallery & Moderation (`routers/progress_photos.py`, `services/progress_photo_storage.py`):**
  - Lets members upload private WIP photos or submit public photos to the community gallery (`/community/photos`), stripping EXIF/GPS metadata and encoding images to WebP via local or S3-compatible storage backends.
  - Supports customizable gallery display attribution (`By Admin`, `By <nickname>`, or `By member`) via `/api/me/gallery-nickname`, plus an admin moderation queue and audit log (`/admin/moderation/photos`).
- **Admin Pattern Overrides & Pattern Media (`routers/pattern_admin.py`):**
  - Enables admins to edit pattern titles, designers, pattern notes, color label pills, and supplies lists, as well as set a pattern's profile photo and additional gallery photos via upload or existing customer gallery photos.
- **Shared Member Pattern Catalog (`templates/index.html`):**
  - Admin PDF upload (`/patterns/upload`), publish/tier visibility controls, live search, sorting (**Default Order**, **Title A → Z / Z → A**, **Designer A → Z**), and saved progress badges.

## Tech Stack

- **Backend:** Python 3.13, FastAPI, Uvicorn, Pydantic v2
- **Database & Migrations:** PostgreSQL, SQLAlchemy (asyncpg), Alembic
- **Sessions & Auth:** Redis (`redis.asyncio`), Authlib (Shopify OIDC), Shopify Admin GraphQL & Webhooks
- **PDF, Image & AI Parsing:** PyMuPDF (`fitz`), `fpdf2`, Pillow, OpenAI SDK via OpenRouter
- **Frontend:** Jinja2 HTML templates + partials, vanilla CSS/JS
- **Package Management:** `uv`

## Access Control & Shopify Flow Tagging

1. Configure `APPSTLE_MEMBER_TAGS` (for example, `appstle_member,the-knotty-club`) so active subscribers unlock member-exclusive patterns and features.
2. In **Shopify Flow** on **Order paid**, iterate over `order.lineItems` for paid patterns and add customer tag `sku-{{ item.sku | downcase | strip }}`.
3. On the pattern upload/override form (**Optional Appstle tag (blank = all)**):
   - Leave **blank** for free patterns.
   - Enter `sku-<sku>` (e.g., `sku-67.01`) for individual paid patterns.
   - Enter `the-knotty-club` (or another Appstle tag) for member-exclusive patterns.

## Project Structure

```text
Pattern_Generator/
├── alembic/
│   ├── versions/               # Database schema migrations
│   ├── env.py
│   ├── README
│   └── script.py.mako
├── app/
│   ├── models/
│   │   └── customer_pattern.py # Customer pattern ownership/progress models
│   └── routers/
│       ├── customer_patterns.py # Customer pattern & progress API endpoints
│       ├── palettes.py          # Saved palette endpoints with handoff verification
│       └── yarn_proxy.py        # Proxy to YarnAPI with ETag / 304 forwarding
├── models/
│   ├── customer.py             # ShopifyCustomer, PatternProgress, & ProgressPhoto ORM models
│   └── pattern.py              # Shared catalog Pattern, Supply, Section, & Row ORM models
├── routers/
│   ├── pattern_admin.py        # Admin pattern override & pattern profile/gallery media endpoints
│   ├── progress_photos.py      # Progress photo upload, gallery nickname, & moderation routes
│   ├── proxy_guards.py         # Direct-admin & Shopify App Proxy guards
│   ├── shopify_app.py          # Shopify OIDC auth, Redis tag sessions, & tier/SKU access checks
│   └── shopify_auth.py         # Shopify OIDC login/callback, Redis sessions, Admin & webhook sync
├── schemas/
│   └── pattern_ast.py          # Pydantic canonical AST & color specification models
├── services/
│   ├── pattern_compiler.py     # Terminology, handedness, gauge, & supply scaling engine
│   ├── pdf_exporter.py         # Printer-friendly PDF generation for customized patterns
│   ├── pdf_parser.py           # PyMuPDF extraction, deterministic tapestry parser, & metadata parser
│   ├── progress_photo_storage.py # Photo EXIF sanitization, WebP encoding, & local/S3 storage
│   └── repository.py           # Async PostgreSQL persistence and AST reconstruction
├── src/
│   └── pattern_generator/
│       └── __init__.py         # Package metadata
├── static/
│   ├── css/
│   │   ├── pattern_lightbox.css # Lightbox overlay, zoom toolbar, & navigation styles
│   │   └── pattern_view.css    # Styles for pattern customizer, palette editor, chart preview, & tracker
│   └── js/
│       ├── pattern_admin_edit.js  # Admin modal editor for pattern overrides
│       ├── pattern_admin_media.js # Admin PDF/profile/gallery upload & customer gallery picker
│       ├── pattern_chart.js       # Interactive HTML5 canvas tapestry chart renderer & row jump
│       ├── pattern_filters.js     # Per-section jump-to-row, text/color filter, & hide-completed controls
│       ├── pattern_lightbox.js    # Grouped image lightbox with zoom & keyboard navigation
│       ├── pattern_palette.js     # Live yarn shade picker, YarnAPI import/mapper, & persistence
│       ├── pattern_photo_form.js  # Progress photo upload form & row-field state sync
│       ├── pattern_photos.js      # Progress photo listing, visibility toggle, & deletion UI
│       ├── pattern_progress.js    # Row/stitch progress tracking, overall progress bar, & JSON export/import
│       └── pattern_tutorials.js   # Tutorial video selector & lazy iframe loader
├── templates/
│   ├── partials/
│   │   └── pattern_view/
│   │       ├── _dialogs.html         # Lightbox, YarnAPI pickers, & admin gallery modal
│   │       ├── _header.html          # Account bar, View-as switcher, & preview banner
│   │       ├── _hero.html            # Title, profile photo, progress bar, & gauge form
│   │       ├── _macros.html          # Color pill badge macro
│   │       ├── _progress_photos.html # Progress photo upload & collapsible WIP/FO grids
│   │       ├── _sections.html        # Graphgan row sections & stitch-click trackers
│   │       ├── _supplies_palette.html # Supplies list, palette editor, admin modal, & chart preview
│   │       └── _tutorials.html       # Video tutorials selector & player
│   ├── admin_photo_moderation.html # Admin pending queue & upload audit UI
│   ├── community_photos.html   # Member community photo gallery & nickname attribution settings
│   ├── index.html              # Pattern catalog, search/sort toolbar, progress badges, & Admin PDF upload UI
│   └── pattern_view.html       # Interactive customized pattern shell assembling partials & scripts
├── alembic.ini                 # Alembic migration configuration
├── database.py                 # Async SQLAlchemy engine & session setup
├── handoff.py                  # Stdlib HMAC-SHA256 handoff token signing & verification
├── main.py                     # FastAPI routes, static mount, and server entrypoint
├── pyproject.toml              # Project configuration and dependencies managed by uv
├── README.md                   # Project documentation
├── requirements.txt            # Pinned Python dependencies
└── uv.lock                     # Locked dependency graph
