# OpenData Hub — AI-Based Public Data Analytics Platform

OpenData Hub lets you **find, import, clean, analyze, visualize, compare and export** public or user-uploaded datasets — driven by a natural-language **AI Data Assistant** that invokes real backend actions (not just descriptions).

---

## Tech Stack
* **Frontend:** React (Vite, glassmorphism UI, Recharts)
* **Backend:** Python, FastAPI, Uvicorn, SQLAlchemy
* **Database:** PostgreSQL (metadata + a dynamic `data.dataset_<id>` table per dataset)
* **Data engineering:** Pandas / NumPy (auto type-detection, cleaning, quality scoring)
* **AI:** Google Gemini via **tool/function calling** (falls back to a deterministic rule-based engine with no key)
* **File storage:** Supabase Storage with transparent local-disk fallback
* **Containers:** Docker + Docker Compose

---

## Quickstart
```sh
cp .env.example .env            # set JWT_SECRET before starting
# Generate a value with: openssl rand -hex 32
docker compose up -d --build    # starts PostgreSQL + FastAPI + React
```
* **App:** http://localhost:3000
* **API docs:** http://localhost:8000/docs
* **Admin login:** `admin@opendatahub.ai` / `admin123`

> Bring the stack down with `docker compose stop` (keeps data) or `docker compose down` (keeps the named volume).

---

## How it works (current UX)

Everything happens in the **AI Assistant**:

* **Left — "Ingest & Upload" column (the single home for data):**
  * **Upload your own file** (CSV / Excel / PDF-with-tables / ZIP) — auto-cleaned & structured.
  * Datasets you **Collect** from the chat land here automatically.
  * Tick **up to 10** datasets to **Compare** (side-by-side stats + combined chart + AI summary).
* **Right — the chat:**
  * Ask for data (e.g. *"population of Nigeria"*, *"GDP of Japan"*) → it searches **trusted sources** and shows precise, country-specific results → click **Collect & Ingest** → the dataset drops into the left column.
  * Select one dataset and ask questions: *"which country has the highest value"*, *"show a bar chart"*, *"summarize this"*, *"export to Excel"* — answers (with charts/tables) render inline.

Other pages: **Data Explorer** (browse), **Exports Manager** (PDF/Excel/ZIP), **API Connections** (per-source API keys + live status lights), **Admin Dashboard**.

---

## Configuration (`.env`)
| Variable | Purpose |
|---|---|
| `AI_PROVIDER` | `gemini` (recommended) · `openai` · `mock` (no key, rule-based) |
| `AI_API_KEY` | Gemini/OpenAI key — enables smart tool-calling |
| `AI_MODEL` | default `gemini-flash-lite-latest` (overridable) |
| `DATABASE_URL` | Postgres URL (driver pinned to psycopg2) |
| `SUPABASE_URL` / `SUPABASE_SERVICE_KEY` | optional; blank → local-disk storage |
| `MAX_UPLOAD_SIZE_MB` | upload cap (default 100) |

Per-source data API keys (Kaggle, Data.gov.in, NASA, NOAA, Hugging Face) are added in the app under **API Connections** (stored per-user).

---

## Data sources
Search returns only **real, verifiable** data:
* **World Bank** — country-specific or all-countries indicators (population, GDP, CO₂, life expectancy, literacy, unemployment, health, trade, internet, electricity, fertility, birth/death rate, …). No key required.
* **Data.gov.in** — real resources (e.g. mandi prices, Air Quality Index) via the unified `/resource/{id}` API. Requires a free data.gov.in key; note the server currently throttles datacenter IPs.

> Other collectors (WHO/NASA/Wikipedia/Kaggle/Hugging Face) exist in code but are **not surfaced in search** because they fall back to sample data; they can be wired to real APIs later.

---

## Security
JWT auth · password hashing · per-dataset access control (owner/public/admin) · AI runs **read-only, validated SQL only** (no INSERT/UPDATE/DELETE/DROP) · uploaded files validated, ZIP path-traversal-guarded, never executed · secrets via env vars.

---

## Status

### Done
* AI Data Assistant with **Gemini tool-calling** (search, query, chart, summarize, export) + rule-based fallback.
* Unified **Ingest & Upload** column: upload your own files **and** collect public data from chat, in one place.
* **Country-specific** public-data search (precise results, no random matches).
* **Multi-dataset comparison** (up to 10): stats + chart + AI summary.
* Robust auto-structuring of messy CSV/Excel/**PDF tables**/ZIP (types, dates incl. mixed formats, currency/%, dedup, quality score).
* Exports to **Excel / PDF / ZIP**; per-source **live status lights**.
* Hardened: validated inputs, enforced permissions, honest failures (no fabricated data).

### Roadmap / next
* Option to render results in a **dedicated panel** instead of inline in chat.
* Nicer **large-number axis formatting** (K/M/B/T) on comparison charts.
* Wire more sources (WHO/NASA/…) to their **real** APIs and re-enable in search.
* Optional Supabase Storage for exports/originals (needs service-role key + bucket).
* Scheduled/refreshable public-source ingestion.

---

*Project notes & handoff details for contributors live in `context.txt`.*
