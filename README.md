# Cadence — AI-Powered Adaptive Learning & Study Management Platform

Cadence is a document-aware adaptive learning platform built with **Python/Flask**, **Supabase (PostgreSQL + pgvector + Storage + Auth/RLS)**, **Groq (`llama-3.3-70b-versatile`) / Google Gemini**, and **Chart.js**.

Its visual language pairs soft pastel cyan, sky blue, peach, and off-white atmospheric surfaces with minimalist black typography, pill-shaped controls, hairline borders, and generous whitespace.

---

## Core Modules

1. **Study Material Upload & RAG Indexing** (`/materials`)
   - Upload **PDF**, **DOCX**, and **TXT** files or paste study text directly.
   - Validation (extension, MIME/magic-byte signatures, upload size limit, minimum text checks).
   - Text extraction via `pypdf` (with `PyPDF2` import fallback) and `python-docx`.
   - Cleaning, de-hyphenation, topic tag extraction, and structure-aware overlapping chunking.
   - Vector embeddings (`gemini-embedding-001` at 768 dims, optional local `sentence-transformers`, or deterministic local hashing fallback when offline).
   - Private file storage + metadata + vector chunks isolated per user.

2. **AI Summaries & Flashcard Studio** (`/studio`)
   - Grounded structured academic summaries: overview, key concepts with source citations, definitions, fundamental principles, and quick revision points.
   - Interactive flip Q&A flashcards across **easy**, **medium**, and **hard** levels with mastery tracking (`new` / `review` / `mastered`).

3. **AI Quiz Generation & Automated Assessment** (`/quizzes`)
   - Configurable **MCQ**, **True / False**, and **Short Answer** quizzes grounded via semantic retrieval.
   - Answer keys remain server-side until submission.
   - Exact grading for MCQ & True/False; LLM semantic rubric grading (with rubric heuristic fallback) for Short Answer.
   - Persistent quiz history and automatic **strong / weak topic detection** feeding directly into Module 4.

4. **Adaptive 7-Day Study Schedule & Analytics Dashboard** (`/schedule`, `/analytics`)
   - Generates a personalised 7-day study plan prioritising weak topics, uploaded materials, daily study budget, and optional exam date.
   - Flags plans for re-adaptation whenever new quiz results are submitted.
   - Interactive **Chart.js** visualisations: Score Trend, Topic Mastery, Question Format Accuracy, 7-Day Activity, and Flashcard Mastery Breakdown.

---

## Quick Start (Local Development)

```powershell
# 1. Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Copy environment template
Copy-Item .env.example .env

# 4. Run the Flask app
python app.py
```

Open `http://127.0.0.1:5000`.

> **Out-of-the-box fallback mode:** When `SUPABASE_URL`/`SUPABASE_ANON_KEY` are omitted, Cadence runs against a local SQLite database (`data/cadence.db`) and local upload directory (`data/uploads`) with real multi-user salted-hash accounts plus a one-click Demo Student option. When `GROQ_API_KEY`/`GEMINI_API_KEY` are omitted, an extractive fallback keeps every workflow functional on your uploaded text and clearly displays a banner in the workspace.

---

## Connecting Supabase (PostgreSQL + pgvector + Storage + Auth)

1. Create a new Supabase project.
2. Open the **SQL Editor** and execute [`supabase/schema.sql`](supabase/schema.sql).
   This enables `pgvector`, creates all 9 tables, HNSW cosine index, Row-Level Security policies, the `match_document_chunks` RPC, and the private `study-materials` Storage bucket with per-user folder policies.
3. Add your project values and API key(s) to `.env`:
   ```env
   STORAGE_BACKEND=supabase
   SUPABASE_URL=https://YOUR_PROJECT.supabase.co
   SUPABASE_ANON_KEY=your-anon-key

   # Choose Groq, Gemini, or both:
   LLM_PROVIDER=auto
   GROQ_API_KEY=your-groq-key
   GROQ_MODEL=llama-3.3-70b-versatile

   GEMINI_API_KEY=your-gemini-key
   GEMINI_MODEL=gemini-2.5-flash
   GEMINI_EMBEDDING_MODEL=gemini-embedding-001
   EMBEDDING_PROVIDER=auto
   ```
   > **Note on Groq + Embeddings:** Groq provides fast LLM inference (`llama-3.3-70b-versatile`) but does not expose a native text embeddings API. Pairing `GROQ_API_KEY` with `GEMINI_API_KEY` gives you Groq generation + 768-d Gemini neural embeddings (matching `vector(768)` in `pgvector`), or set `EMBEDDING_PROVIDER=local` after installing `sentence-transformers`.

---

## Running Tests

```powershell
.\.venv\Scripts\pytest -v
```
