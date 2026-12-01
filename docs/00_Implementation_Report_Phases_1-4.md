# POHF Oral Health Jobs Observatory: implementation report, phases 1 to 5

**Initiative:** Employment and Service Delivery Capacitation Support · **Administrator:** Bulela Vava · **Version:** v02, 1 December 2026 (v01 was 30 November 2026) · **Status:** Decisions recorded; deployment steps outstanding

## Summary

A working minimum viable Observatory has been built and tested. It scans official recruitment sources, extracts and verifies oral health vacancies, and produces a public dashboard, internal and workforce-intelligence dashboards, branded X posters and captions, a PDF and Excel bulletin, an exceptions register and a weekly administrator report. It runs on its own weekly schedule and does not need Claude.

A live check on 30 November 2026 found **17 oral health advertisements on the Gauteng Professional Job Centre (28 posts where stated)**, closing between 4 and 11 December 2026, and **5 Western Cape Health posts** through GovPage (1 still open). 16 Gauteng adverts passed verification; two records are withheld pending checks, as designed.

## 1. Positioning (decided 1 December 2026)

The Jobs Observatory sits **alongside the HROH Observatory plan** as part of POHF's **Employment and Service Delivery Capacitation Support** initiative. It is the first data stream of a planned **national oral health workforce observatory** that will:

- map where oral health workers are employed in the public and private sectors across the country;
- compare employment with official registration numbers (HPCSA, SADTC) to show unemployment and under-employment gaps;
- show geographic gaps between where professionals are registered and where services are needed.

This resolves the inconsistency noted in v01 (the three-year plan defers D1, a *bespoke* observatory platform). The Jobs Observatory uses free infrastructure and can grow into the full observatory without a bespoke build. The three-year plan should be updated at its next version to record this initiative and its link to H1 Workstream A.

## 2. Decisions recorded

| # | Decision | Status |
|---|---|---|
| 1 | Positioning and administrator (Bulela Vava) | Recorded |
| 2 | Option 1 (zero additional cost) approved: GitHub Actions + GitHub Pages | Approved. Setup steps in section 4 |
| 3 | Public address **jobs.pohf.org.za** | Chosen. Needs one DNS record |
| 4 | Error and missing-vacancy report form | **Created** (Microsoft Forms, anyone can respond, no sign-in, name not recorded): https://forms.cloud.microsoft/r/9NbwDjMs68 |
| 5 | Jobs inbox **jobs@pohf.org.za** | **Created** as a Microsoft 365 shared mailbox (no licence needed). Member: Bulela Vava (read and manage, send as) |
| 6 | Automatic X posting | **Declined.** Posts are made manually each Friday from the ready-made thread, posters and alt text. No X API account or credits needed. Cost: R0 |
| 7 | Microsoft 365 | Confirmed: POHF has a tenant. Used for the form and inbox; SharePoint/Lists/Power BI remain optional |

## 3. Phase status

| Phase | Completed | Outstanding |
|---|---|---|
| 1 Discovery | 21 sources registered; 11 verified by browser on 30 Nov 2026 | Official vacancy pages for FS, LP, MP, NW, NC health and UP, UKZN, CPUT, DUT; UWC is bot-protected (manual check) |
| 2 Database and dashboards | SQLite master, Excel export, three dashboards, audit and scan logs; 5 automated tests pass | Facility rurality lookup |
| 3 Communications | Posters, captions, bulletin, report; manual posting workflow | None for Option 1 |
| 4 Testing | Live-data build; failure handling tested | First scheduled run on GitHub |
| 5 Deployment | Workflow, form, inbox, settings, SOPs, continuity and handover guides | GitHub organisation, DNS record (section 4) |

## 4. Remaining setup (about one hour, administrator)

These steps need POHF's own accounts, so Claude did not do them:

1. **Create a free GitHub organisation** for POHF (for example `pohf-za`) using jobs@pohf.org.za as the contact, with two owners. Create a public repository `oral-health-jobs` and upload folder `09_Automation_and_Source_Code/oral-health-jobs`.
2. **Settings → Pages → Source: GitHub Actions.** Under *Custom domain* enter `jobs.pohf.org.za` and tick *Enforce HTTPS* once available.
3. **Add one DNS record** with whoever manages pohf.org.za: `CNAME  jobs  →  pohf-za.github.io` (use the organisation name you chose). DNS changes can take a few hours.
4. **Actions → Oral Health Jobs Observatory → Run workflow → `friday`.** Confirm the run is green and https://jobs.pohf.org.za shows the dashboard.
5. Optional: emailed weekly report. Microsoft 365 disables SMTP sending for new tenants by default, so this needs either SMTP AUTH enabled for one licensed account or a Power Automate flow. Until then the report is saved to folder 10 and to each run's downloads.

## 5. Early workforce observations (organisational observation, one week of data)

- 16 of 17 Gauteng adverts are in teaching settings (UP and SMU Oral Health Centres). Only one district service post (an oral hygienist in Ekurhuleni) was found.
- Several adverts recruit more than one post (up to four), so counting adverts understates posts.
- No oral health adverts were found in the KZN Health or NDoH indexes on 30 Nov 2026.
- These are advertised posts only, from one week of monitoring. They are not evidence of funded vacancies or shortages.

## 6. Next steps

| When | Action |
|---|---|
| This week | Complete section 4; post the Week 49 pack manually (Gauteng posts close 4, 7 and 11 December) |
| December | DPSA does not publish circulars in December; Gauteng, KZN and other portals continue |
| January 2027 | First full DPSA-based Friday cycle; verify missing provincial URLs |
| Q1 2027 | Design the national workforce observatory: data-sharing requests to HPCSA and SADTC, private-sector data sources, ethics and POPIA review |
