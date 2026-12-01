# Technical architecture

## Design principles

- **Independent of Claude.** Scheduling, scanning, extraction, publishing and reporting are ordinary Python running on GitHub Actions (or any POHF computer). Claude was used to build it; it is not needed to run it.
- **POHF owns the data.** The master database is a single SQLite file in the POHF repository, exported every week to Excel and backed up (12 weekly snapshots). It can be loaded into Microsoft Lists, SharePoint or Power BI at any time.
- **Rules first, AI optional.** Extraction is rule-based (DPSA post-block parser, structured portal pages). An optional AI provider can be switched on in `settings.yaml` for badly formatted PDFs; every AI-extracted record is withheld until a person checks it.
- **Official sources decide.** Aggregators (GovPage) are used for discovery only. Nothing is published unless it is linked to an official source, has a closing date and has no risk flags.
- **Never bypass access controls.** The fetcher obeys robots.txt, stops at logins, CAPTCHAs and bot challenges (`FetchBlocked`), and records the source for a manual check instead.

## Data flow

```
sources.yaml ──► adapters (per source type) ──► Vacancy records
                     │                              │
                     │  archive original PDFs        ▼
                     ▼                         classify → normalise → validate → de-duplicate/upsert
          03_Original_Vacancy_Circulars              │                         (audit log on every change)
                                                     ▼
                                           data/observatory.sqlite
                                                     │
        ┌───────────────┬───────────────┬────────────┼──────────────┬──────────────┬─────────────┐
        ▼               ▼               ▼            ▼              ▼              ▼             ▼
   Excel master    Public dashboard  Internal +   Posters (PNG)  PDF + Excel   Exceptions    Exec report
   (04)            (GitHub Pages)    history (05) + X thread (07) bulletin (06) register (11) (10)
                                                     │
                                         approval gate (Mode A) ──► X API ──► publication register (08)
```

## Adapters (config `adapter:` value)

| Adapter | Used for | How it works |
|---|---|---|
| `dpsa_circular` | DPSA Public Service Vacancy Circular | Finds the latest circular page, downloads every national and provincial section PDF, extracts text (OCR fallback), parses `POST nn/nnn :` blocks |
| `gauteng_jobcentre` | Gauteng Professional Job Centre | Reads the server-rendered table of all live jobs, opens each oral health job page, reads labelled fields |
| `kzn_index` | KZN Department of Health | Reads the circular index tables; downloads PDFs whose titles mention oral health posts |
| `html_title_table` | National Department of Health | Post titles linked to PDF adverts |
| `pdf_listing` | Eastern Cape Health (jDownloads) | Downloads listed PDFs and parses posts |
| `govpage` | GovPage (discovery only) | Health tag pages → articles reproducing circular text → same post parser; records marked `secondary_aggregator` |
| `keyword_page` | Universities, provinces without a mapped vacancy page | Raises *leads* for manual capture; never auto-published |
| `manual_csv` | Anything captured by hand | Rows in `config/manual_intake.csv` |

Adding a source: add an entry to `sources.yaml`. If the page structure is new, add one function to `observatory/adapters.py` and register it in `ADAPTERS`.

## Classification

`taxonomy.yaml` maps post **titles** to 12 categories (dentists, specialists, registrars, therapists, hygienists, assistants, technicians, technologists, managers, researchers, community service, academic). Directorate/facility text is used only as context for generic titles such as "Head Clinical Unit" at an Oral Health Centre; those are flagged for review. Requirements text is never used for inclusion (it often contains "oral and written communication"). Flags `is_academic` (teaching setting) and `is_management` are recorded separately so a post can be both "Dentist" and "teaching setting".

## Data quality rules (`core.validate`)

Blocking flags (record withheld from public outputs): missing source URL, missing closing date, aggregator-only, fraud/unusual signals (fees, personal email domains, WhatsApp-only), AI-extracted, conflicting closing dates, category inferred from context. Non-blocking: posts not stated (never assumed to be 1), missing reference, closing date amended.

## Database tables

`vacancies` (all fields in the brief plus `official_source_ref`, `also_seen_at`, `review_flags`, `is_academic`, `is_management`), `scan_log` (per-source, per-run result), `audit_log` (every create/update/expire/approve), `publications` (weekly publication ID = duplicate-posting guard), `runs`.

## Microsoft 365 integration (when POHF confirms its tenant)

The design does not depend on Microsoft 365, but connects to it cleanly:

| M365 component | Integration route | Status |
|---|---|---|
| OneDrive / SharePoint document library | Add an `rclone` step to the workflow (OneDrive remote, app registration) to copy `output/` into the Observatory folder | Not configured - tenant not confirmed |
| Microsoft Lists | Import `POHF_OHJobs_MasterVacancyDatabase.xlsx` (Active sheet) as a List; or Graph API upsert step | Not configured |
| Power BI | Connect to the weekly Excel master in SharePoint; refresh weekly | Licence to be confirmed |
| Outlook | jobs@pohf.org.za shared mailbox (created 1 Dec 2026). Emailed report needs SMTP AUTH or a Power Automate flow | Mailbox live; email sending not configured |
| Planner | Exceptions CSV → Power Automate flow "When a file is created" → create tasks | Not configured |
| Microsoft Forms | Public "report an error / missing vacancy" form https://forms.cloud.microsoft/r/9NbwDjMs68 | Live |

## Roadmap: national oral health workforce observatory

The Jobs Observatory is the first data stream of a planned observatory that maps where oral health workers are employed in the public and private sectors and compares this with council registration numbers. The current design supports that growth:

| Future component | How it fits |
|---|---|
| Registration data (HPCSA, SADTC) by profession and province | New table `registrations` (source, date, profession, province, count, register category); joined to `vacancies` by profession and province |
| Public sector establishment (PERSAL/provincial HR data, if shared) | New table `establishment` (funded posts, filled posts) |
| Private sector employment | Survey or practice-registry table; POPIA review required before collecting any personal information |
| Unemployment and under-employment gap | Indicator = registered professionals minus estimated employed (public + private), by province; always shown with data-source dates and limitations |
| Geographic access | Join to district population and facility data to show professionals per 10 000 population |

Prerequisites: data-sharing requests to HPCSA and SADTC, an ethics and POPIA assessment, and agreed definitions of "employed" and "unemployed".
