# POHF Oral Health Jobs Observatory

Automated monitoring, verification and publication of public sector oral health vacancies in South Africa, run by the Public Oral Health Forum (POHF) Human Resources for Oral Health (HROH) Programme.

The system runs on its own schedule (GitHub Actions), stores all data in POHF-controlled files, and does **not** need Claude or any AI service to operate.

## What it does every week

| Time (SAST, Friday) | Step | Command |
|---|---|---|
| 06:00 | Scan every source in the register, extract oral health posts, classify, de-duplicate, validate | `python -m observatory scan` |
| 06:00 (same run) | Build Excel master, public/internal/history dashboards, posters, PDF + Excel bulletin, exceptions register, backup | `python -m observatory build` |
| 10:30 | Retry scan (DPSA circular is sometimes posted late) and rebuild | same |
| Any time before 14:00 | ED reviews and approves (Mode A) | `python -m observatory approve --by "Name, ED"` or GitHub "Run workflow → approve" |
| From 14:00 | Post the X thread manually from the weekly pack (automatic posting is off by decision) | - |
| 15:00 | Executive report to the ED | `python -m observatory report` |
| Daily 05:00 | Expire closed vacancies, rebuild dashboards | `python -m observatory maintain` |

Manual full run: `python -m observatory friday` (or `scripts/run_friday_mac.sh` / `scripts/run_friday_windows.bat`).

## Repository layout

```
config/settings.yaml      operating settings (mode, URLs, schedule-related options) - no secrets
config/sources.yaml       source monitoring register (add a source here)
config/taxonomy.yaml      professional categories, matching rules, exclusions, fraud signals
config/manual_intake.csv  vacancies captured by hand from sources without an adapter
observatory/              Python package (core, fetch, adapters, outputs, publish, report, pipeline)
templates/                POHF-branded HTML templates (dashboards, posters, bulletin)
assets/                   POHF fonts and approved logo lockups (from the POHF Design System)
data/observatory.sqlite   master vacancy database (exported to Excel weekly)
output/                   weekly outputs, mirroring the digital-office folder numbers 03-12
tests/                    offline tests (python tests/test_pipeline.py)
.github/workflows/        the scheduler
docs/                     SOPs, architecture, continuity, costs, handover
```

## Setup (one-off, about 1 hour)

1. Create a GitHub organisation account for POHF (free) and a repository `oral-health-jobs`. Upload this folder.
2. Settings → Pages → Source: GitHub Actions. The public dashboard will be at `https://<org>.github.io/oral-health-jobs/` (or map `jobs.pohf.org.za` via DNS).
3. Put that URL in `config/settings.yaml` → `public_dashboard_url`, plus the error-report form link and the jobs inbox.
4. Optional secrets (Settings → Secrets → Actions): `X_API_KEY`, `X_API_SECRET`, `X_ACCESS_TOKEN`, `X_ACCESS_TOKEN_SECRET`; `OBS_SMTP_HOST/PORT/USER/PASSWORD` for the emailed ED report.
5. Actions → "Oral Health Jobs Observatory" → Run workflow → `friday` to test.

Full instructions: `docs/05_Administrator_Handover_Guide.md`.
