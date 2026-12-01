# SOP 01-03: Weekly operations, verification and publication approval

**Owner:** Observatory administrator (Bulela Vava), Employment and Service Delivery Capacitation Support · **Approver:** Executive Director · **Version:** 0.1 draft, 30 November 2026

## Roles

| Role | Responsibility |
|---|---|
| Executive Director (ED) | Approves weekly publication in Mode A; authorises Mode B in writing; approves any expenditure; decides on escalations |
| Observatory administrator (HROH staff member or volunteer) | Clears the exceptions register, captures manual sources, keeps the source register current |
| Communications lead | Checks posters and captions; posts manually while X integration is not enabled |
| Backup administrator | Named second person who can run the system if the administrator is unavailable |

## SOP 01 - Friday cycle

1. **06:00-11:00 (automatic).** Scan, build, retry. Nothing to do unless the internal dashboard shows a failed priority source.
2. **By 12:00 - administrator (about 30-60 minutes).**
   1. Open the internal dashboard (`internal.html` from the latest run artifact or the digital office folder 05).
   2. Work through *Awaiting verification* and the exceptions file in folder 11 (each row has a recommended action).
   3. For aggregator-only records: find the post in the official DPSA or departmental circular. If found, add the official URL and details to `config/manual_intake.csv` (the official record then replaces the aggregator one). If not found, leave it withheld.
   4. Manual-check sources (UWC and any source marked `bot_protected` / `unverified`): visit, and capture any oral health post in `manual_intake.csv`.
   5. Re-run `build` if records were added.
3. **By 13:30 - ED (Mode A).** Review `x_thread_preview.txt`, the posters and the PDF bulletin in folder 07/06. Approve with GitHub → Actions → Run workflow → `approve` + your name (or tell the administrator to run `approve`).
4. **From 14:00 - manual posting.** Automatic X posting is switched off by decision (1 Dec 2026). The administrator or communications lead posts the thread from `x_thread_preview.txt` and the posters, pasting the alt text from `x_thread.json`, and records the post link in the publication register.
5. **15:00 (automatic).** Executive report.

If a priority source was unavailable, the bulletin and the lead post must say so. Never state "no vacancies" when a source could not be checked.

## SOP 02 - Verification standard

A record may be published only when **all** of the following hold:

- it links to an official source (government/university page or official circular PDF);
- the closing date is stated and in the future;
- the title clearly belongs to an oral health category (or the administrator has confirmed it);
- no fraud or unusual-instruction signal is present.

The number of posts is recorded only when the advert states it. Do not assume one post. Salary is reproduced exactly as advertised.

**Escalate to the ED** (same day): suspected fraudulent adverts; adverts asking for payment; conflicting closing dates that cannot be resolved from the official advert; unusual recruitment instructions; any request from a department to remove or correct a listing.

**Corrections:** when the public reports an error (form: https://forms.cloud.microsoft/r/9NbwDjMs68, or email jobs@pohf.org.za), check the official advert, correct via `manual_intake.csv` or mark the record withdrawn, and note the correction in the audit log. Target: within one working day.

## SOP 03 - Publication modes

- **Mode A (supervised) - current.** Each weekly package needs ED approval. Run at least four consecutive supervised Fridays with zero material errors before considering Mode B.
- **Mode B (automated).** Requires a written ED authorisation (email or memo filed in folder 01), then `publication.mode: "B"` in `settings.yaml`. Records with any blocking flag are still never published. Template changes, cost changes and escalations still go to the ED.

## Records and data protection

The Observatory processes only information already published in official adverts. It never collects CVs, ID documents or applications. Enquiry contact names are reproduced as published and are not used for any other purpose. Closed vacancies are kept for workforce research; review the retention period annually under POHF's POPIA policy.
