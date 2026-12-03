# Deployment

**Status (2026-12-04):**
- Source: https://github.com/krishna26005-debug/CityPulse (pushed 2026-12-03).
- **Deployed on Streamlit Community Cloud:** https://citypulse-nyc.streamlit.app/ (deployed by the owner on 2026-12-03).
  Checked on 2026-12-04 with a Playwright browser: all seven pages loaded with no exceptions, and
  "Ingest next replay batch" moved the counters from 0 to 250.
- GitHub Actions: 3 runs on `main`, all successful (tests and docker jobs).
- A fresh clone of the repository, run without any local data directory, rendered all seven app
  pages with no exceptions (Streamlit AppTest, 2026-12-04).
- Docker was verified locally (see "Docker").

The public app needs only what is in the repo:
- `app/`, `src/`, `config/`, `.streamlit/`;
- `artifacts/` (about 49 MB);
- `data/sample/`;
- `requirements.txt`.

It does not download TLC data, train models or need secrets.

## Option A: Streamlit Community Cloud (free)

1. Push the repository to GitHub (public, or private with Community Cloud access):
   ```
   git remote add origin https://github.com/<your-account>/citypulse.git
   git push -u origin main
   ```
   The largest file is `artifacts/agg_hourly_zone_trips.parquet` (about 33 MB), below GitHub's
   100 MB per-file limit, so Git LFS is not needed.
2. At https://share.streamlit.io choose **Create app → Deploy a public app from GitHub**:
   - Repository: `krishna26005-debug/CityPulse`, branch `main`
   - Main file path: `app/app.py`
   - Advanced settings → Python version: **3.11**
   - No secrets are needed.
3. Wait for the build (it installs `requirements.txt`). Then open the URL and check:
   - every page in the sidebar opens;
   - the sidebar shows "Data current" with source month 2026-09 (or "stale" once that is more than
     four months old);
   - on **Incoming events**, "Ingest next replay batch" increases the counters.
4. Put the URL in `README.md`. (`GITHUB_URL` in `app/app.py` is already set.)

Notes:
- The event store is written to a temporary directory, so replay and sandbox state resets when
  Community Cloud restarts the app. That is intended for a demo.
- Free apps sleep after inactivity; the first visit then takes a short while to wake.

## Option B: Docker (any container host)

```
docker build -t citypulse .
docker run -p 8501:8501 citypulse
# open http://localhost:8501
```

The image:
- is based on `python:3.11-slim` and runs as a non-root user;
- exposes 8501;
- has a `HEALTHCHECK` on `/_stcore/health`;
- keeps the event store at `/tmp/citypulse/events.duckdb` (ephemeral);
- excludes `.venv`, raw data, tests, docs and Power BI via `.dockerignore`.

**Verified locally on 2026-12-03:**
- the image built (1.39 GB on disk);
- the container became healthy (`/_stcore/health` returned `ok` about 4 s after start);
- the app served its pages.

To host it, push the image to a registry and run it on any container service (for example Azure
Container Apps, Google Cloud Run or Fly.io). Point the platform's health check at
`/_stcore/health` on port 8501. Those services may cost money and need an account, so none was
used.

## Continuous integration

`.github/workflows/ci.yml` runs on every push to `main` and on pull requests:

1. **tests:** installs `requirements.txt` and pytest on Python 3.11, then runs the suite. Tests use
   synthetic fixtures and committed artifacts, with no network access.
2. **docker:** builds the image, starts a container and polls `/_stcore/health` for up to 60 s.

It has run on every push to `main` since 2026-12-03; all three runs so far passed both jobs
(https://github.com/krishna26005-debug/CityPulse/actions).

## Updating the deployed data (monthly)

The data refresh runs on a workstation, not in CI, because the raw data is about 1 GB:

```
python scripts/refresh_data.py --retrain      # new months, rebuild, reconcile, retrain
python -m pytest -q
git add artifacts reports && git commit -m "Data refresh: <month>" && git push
```

Community Cloud redeploys on push. If reconciliation fails, the refresh stops with an error and
the previous artifacts stay in place.
