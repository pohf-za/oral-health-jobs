# Cost and licensing register and implementation options

Prices checked on 30 November 2026 from official documentation pages where marked **verified**. Rand values use an illustrative R18/US$; confirm the exchange rate at purchase. No subscription has been purchased or activated. All expenditure requires ED approval.

## Verified price points

| Item | Price / condition | Source and status |
|---|---|---|
| GitHub Actions, standard runners, **public** repository | Free (does not draw on included minutes) | docs.github.com, *GitHub Actions billing* - **verified** |
| GitHub Actions, private repository | Draws on the plan's included minutes; Linux overage US$0.006/min | docs.github.com - **verified** (included minutes per plan not confirmed) |
| GitHub Pages | Free for public repositories on GitHub Free; private repositories need a paid plan. 1 GB site, 100 GB/month soft bandwidth | docs.github.com, *GitHub Pages limits* - **verified** |
| X API, create post | US$0.015 per post; **US$0.200 per post containing a URL** | docs.x.com, *pay-per-usage pricing* - **verified**; no subscription, credits bought upfront |
| X API, media metadata (alt text) | US$0.005 per request | docs.x.com - **verified** |
| Microsoft 365 nonprofit, Power BI Pro, Power Automate Premium, Power Pages | Not verified in this session (web search disabled for the organisation) | **To confirm** with the M365 admin / Microsoft nonprofit portal |
| Optional AI extraction provider | Pay-per-use; not required | **To confirm** if enabled |

## Weekly X cost (estimate from verified rates)

Default design: the lead post carries the dashboard link; replies refer back to it.
1 × $0.200 + 4 × $0.015 + 8 × $0.005 = **about US$0.30 per week, about US$1.30 per month (about R25)**.
If every post carried a link: about US$1.10 per week. Check current rates in the X Developer Console before buying credits.

## Implementation options

| | Option 1: Zero additional cost | Option 2: Low-cost automated (recommended) | Option 3: Enhanced |
|---|---|---|---|
| Scheduler | GitHub Actions (public repo) | Same | Same, plus Power Automate flows |
| Database | SQLite + weekly Excel | Same | Plus Microsoft Lists / SharePoint sync |
| Public dashboard | GitHub Pages (or link from pohf.org.za) | Same, on `jobs.pohf.org.za` (DNS only) | Power Pages or website integration |
| Analytics | Built-in internal + history dashboards | Same | Power BI workspace |
| X publishing | Manual: captions, posters, alt text ready each Friday (about 10 min) | Automatic via X API after approval | Same |
| ED report | HTML file in digital office | Emailed via existing mailbox (SMTP) | Plus Planner tasks from exceptions |
| Extra cost | **R0** | **≈ US$1.30/month X credits** (+ US$0 hosting) | Licences to be confirmed |
| Limits | A person posts to X weekly; repository and data are public (they contain only published advert information plus internal QA flags) | Needs an X developer account and stored credits | Licence cost and admin effort |
| Maintenance | ≈1 hour/week verification; quarterly source review | Same | Plus M365 admin time |

**Decision (1 December 2026):** Option 1 approved. Automatic X posting (Option 2) declined: posts are made manually from the weekly pack. Microsoft 365 is confirmed and already used at no extra cost for the error-report form (Microsoft Forms) and the jobs@pohf.org.za shared mailbox (shared mailboxes need no licence). Option 3 components remain optional.

**Privacy note on Option 1:** a public repository exposes the database and the internal QA flags (not the internal dashboards, which are not deployed). If the ED prefers privacy, use a private repository and check the current included minutes on POHF's GitHub plan; GitHub Pages then needs a paid plan or the public dashboard is hosted on the POHF website instead.
