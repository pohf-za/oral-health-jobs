# Administrator training and handover guide

## 1. One-off setup (about 1 hour, needs a laptop and the POHF GitHub login)

1. Create a free GitHub organisation (e.g. `pohf-za`) with jobs@pohf.org.za as contact; add a second owner.
2. Create repository `oral-health-jobs` (public for Option 1). Upload the contents of digital office folder `09_Automation_and_Source_Code`.
3. Settings → Pages → Build and deployment → Source: **GitHub Actions**. Custom domain: `jobs.pohf.org.za`.
4. Ask whoever manages the pohf.org.za DNS to add `CNAME jobs → <organisation>.github.io`. The workflow already publishes the matching CNAME file. Settings in `config/settings.yaml` are already filled in: dashboard https://jobs.pohf.org.za, error form https://forms.cloud.microsoft/r/9NbwDjMs68, inbox jobs@pohf.org.za.
5. Actions tab → enable workflows → "Oral Health Jobs Observatory" → Run workflow → command `friday`. Check the run turns green and the Pages URL shows the dashboard.
6. Optional: emailed report. Microsoft 365 blocks SMTP sending by default; enable SMTP AUTH for one licensed account (or build a Power Automate flow), add the `OBS_SMTP_*` secrets and set `email_report.enabled: true`.
7. X posting is manual by decision (1 Dec 2026). Leave `x_enabled: false`.

## 2. Weekly tasks (Friday, 30-60 minutes)

Follow SOP 01. Typical actions:

- **Add a vacancy found by hand:** add a row to `config/manual_intake.csv` (job title, employer, province, facility, reference, number of posts only if stated, salary text exactly as advertised, closing date as YYYY-MM-DD, official source URL, application link, your initials in `checked_by`). Commit. Run `build`.
- **Approve:** Actions → Run workflow → `approve`, approver "Name, role". This records who checked the pack before posting.
- **Post manually (standard practice):** open `output/07_Social_Media_Assets/<year>/<week>/x_thread_preview.txt`; post the first text with the overview image, then reply with each next post and its images; paste the alt text from `x_thread.json`.

## 3. Changing things

| Change | Where |
|---|---|
| Add or fix a source | `config/sources.yaml` (copy an entry; set `adapter`) |
| Missed job title or false match | `config/taxonomy.yaml` (`title_patterns` or `exclusions`) then run tests |
| Schedule | `.github/workflows/observatory.yml` (cron in UTC = SAST minus 2 hours) |
| Wording on the public page, posters, bulletin | `templates/*.html` (brand tokens in `_brand.css`) |
| Switch to Mode B | `settings.yaml` → `publication.mode: "B"` (only with written ED authorisation) |

Run `python tests/test_pipeline.py` after any change to code or taxonomy.

## 4. Reading the internal dashboard

- **Verified and publishable** is what the public sees. **Active (all)** includes withheld records.
- **Sources checked successfully** below the total means some sources failed. Look at the source table for the reason.
- **Teaching setting** marks posts in academic oral health centres (e.g. UP, SMU, Tygerberg). These often dominate Gauteng and Western Cape recruitment; report them separately in advocacy outputs.
- Never present counts as "vacancies in the public sector" or "shortages". They are *advertised* posts found by the Observatory.

## 5. Managing the inbox and form

- **jobs@pohf.org.za** is a shared mailbox. It appears in Outlook under your account automatically (or add it via *Add shared folder or mailbox*). To give a colleague access: Microsoft 365 admin centre → Teams & groups → Shared mailboxes → POHF Oral Health Jobs → Members.
- **Error form responses** arrive in Microsoft Forms (forms.cloud.microsoft → the form → Responses). Turn on email notifications for new responses in the form's settings. Respond to reports within one working day (SOP 02).

## 6. Digital office folder map

`01` SOPs and governance · `02` source register · `03` archived circulars · `04` master database (Excel) · `05` dashboards · `06` bulletins (PDF/Excel by year) · `07` posters and X threads (by year/ISO week) · `08` publication register · `09` source code · `10` ED reports · `11` exceptions · `12` backups.
