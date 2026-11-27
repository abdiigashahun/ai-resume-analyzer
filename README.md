# AI Resume Analyzer

A full-stack Django web application that evaluates PDF resumes using Google Gemini and returns structured, actionable feedback: an overall score out of 100, key strengths, weaknesses, missing job-description keywords, ATS-friendliness recommendations, and rewritten bullet-point suggestions.

**Live Demo:** `[Live Demo Link Placeholder — e.g. https://ai-resume-analyzer.onrender.com]`

## Screenshots

> Add screenshots of the landing page and analysis report here after deployment.
>
> - `docs/screenshots/landing.png` — Drag-and-drop upload page and job description input
> - `docs/screenshots/results.png` — Score gauge, keyword gaps, and rewritten bullet suggestions

## Features

- **In-Memory PDF Processing:** Uploaded PDFs (max 5 MB) are validated and parsed in memory via `pypdf` and immediately discarded without ever touching disk storage.
- **Server-Side Content Validation:** Checks PDF magic bytes, file size, page count, encryption, empty PDFs, and scanned/image-only PDFs rather than trusting file extensions alone.
- **Structured AI Evaluation:** Sends extracted resume text and an optional job description to Google Gemini (`gemini-2.5-flash`) with a strict Pydantic response schema (`overall_score`, `summary`, `strengths`, `weaknesses`, `missing_keywords`, `ats_tips`, and `bullet_suggestions`).
- **One-Click Demo Mode:** Includes a **Try demo** option that runs a built-in sample resume and job description through the full analysis pipeline.
- **Per-IP Daily Rate Limiting:** Database-backed daily quota (default: 5 analyses per IP per day) to protect free-tier API limits, with automatic quota refunds if an upstream API error occurs.
- **Responsive UI:** Built with Django templates, Tailwind CSS, and lightweight vanilla JavaScript for drag-and-drop uploads, client-side pre-checks, loading states, animated SVG score gauge, and one-click bullet copying.

## Tech Stack

- **Backend:** Python 3.12, Django 5.2
- **AI SDK:** `google-genai` (`gemini-2.5-flash`) + `pydantic`
- **PDF Extraction:** `pypdf`
- **Frontend:** Django Templates, Tailwind CSS (CDN), Vanilla JavaScript
- **Database:** SQLite (local development), PostgreSQL via `dj-database-url` + `psycopg` (production)
- **Production Serving:** `gunicorn` + `whitenoise`
- **Deployment:** Render (`render.yaml`)

## Project Structure

```text
ai-resume-analyzer/
├── analyzer/
│   ├── migrations/
│   ├── static/analyzer/js/upload.js
│   ├── templates/analyzer/
│   │   ├── base.html
│   │   ├── index.html
│   │   └── results.html
│   ├── admin.py
│   ├── models.py
│   ├── sample_resume.py
│   ├── services.py
│   ├── tests.py
│   ├── urls.py
│   └── views.py
├── config/
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
├── .env.example
├── .gitignore
├── manage.py
├── render.yaml
└── requirements.txt
```

## Local Setup

1. **Clone the repository:**

   ```bash
   git clone https://github.com/abdiigashahun/ai-resume-analyzer.git
   cd ai-resume-analyzer
   ```

2. **Create and activate a virtual environment:**

   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```

3. **Install dependencies:**

   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables:**

   ```bash
   cp .env.example .env
   ```

   Edit `.env` and add your `GEMINI_API_KEY` (get a free key from [Google AI Studio](https://aistudio.google.com/apikey)) and a local `SECRET_KEY`.

5. **Run database migrations:**

   ```bash
   python manage.py migrate
   ```

6. **Start the development server:**

   ```bash
   python manage.py runserver
   ```

   Open `http://127.0.0.1:8000` in your browser.

7. **Run unit tests:**

   ```bash
   python manage.py test
   ```

## Environment Variables

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `SECRET_KEY` | Yes (Prod) | Dev fallback | Django cryptographic signing key |
| `DEBUG` | No | `False` | Set `True` locally, `False` in production |
| `ALLOWED_HOSTS` | Yes (Prod) | `localhost,127.0.0.1` | Comma-separated allowed hostnames (`RENDER_EXTERNAL_HOSTNAME` is added automatically) |
| `GEMINI_API_KEY` | Yes | `""` | Google Gemini API key (server-side only) |
| `GEMINI_MODEL` | No | `gemini-2.5-flash` | Gemini model identifier |
| `DATABASE_URL` | No | `""` (SQLite) | PostgreSQL connection URI (e.g., Neon or Supabase) |
| `DAILY_ANALYSIS_LIMIT` | No | `5` | Max analyses allowed per client IP per day |
| `CSRF_TRUSTED_ORIGINS` | No | `""` | Comma-separated trusted HTTPS origins |

## Deployment on Render

This repository includes a `render.yaml` Blueprint for Render's free tier.

1. Create a free PostgreSQL database on [Neon](https://neon.tech) or [Supabase](https://supabase.com) and copy its connection string (`DATABASE_URL`).
2. Push this repository to GitHub.
3. In the [Render Dashboard](https://dashboard.render.com), click **New +** → **Blueprint** (or **Web Service**), connect your GitHub repository, and select `render.yaml`.
4. Set the required secret environment variables in Render:
   - `GEMINI_API_KEY` — your Google AI Studio API key
   - `DATABASE_URL` — your Neon/Supabase PostgreSQL URI
5. Render will automatically run:
   - **Build Command:** `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate`
   - **Start Command:** `gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 60`
   - **Health Check:** `/health/`
6. Once deployed, update the live demo link and screenshots in this README.
