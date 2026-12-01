# Business continuity and recovery guide

## What keeps the Observatory running without Claude

| Dependency | If it fails | Recovery |
|---|---|---|
| Claude | No effect. Claude is not used at run time. | - |
| GitHub Actions | Weekly run does not start | Run `scripts/run_friday_mac.sh` or `scripts/run_friday_windows.bat` on any POHF computer with Python 3.10+ (`pip install -r requirements.txt` and `python -m playwright install chromium` once) |
| GitHub account lost | Code and data unavailable online | Restore from the digital-office copy (folder 09 source code, folder 12 database backups). Create a new repository and upload |
| A government site changes layout | That source returns 0 items or fails | The internal dashboard and ED report flag it. Use manual capture for that source that week; a developer updates one adapter function |
| A source adds CAPTCHA or login | Source shows `blocked` | Never bypass. Change the register entry to `adapter: manual` and check by hand weekly |
| X API unavailable or credits exhausted | Publication fails (recorded, ED notified) | Post manually from `x_thread.json`; top up credits after ED approval |
| Administrator unavailable | Exceptions not cleared | Backup administrator follows SOP 01; in the worst case only verified records publish, withheld ones wait |
| Database corrupted | Pipeline errors | Copy the latest `observatory_YYYY-MM-DD.sqlite` from folder 12 to `data/observatory.sqlite` |

## Replacing or adding an AI provider

AI is off by default (`ai_extraction.enabled: false`). To use one for difficult PDFs, set `provider`, `model` and the API key environment variable name in `settings.yaml`, store the key as a GitHub secret, and implement the provider call in a single function. Switching provider is a settings change. AI-extracted records are always withheld until checked.

## Monthly and quarterly checks

- Monthly: download the Excel master into the digital office (folder 04); confirm backups exist (folder 12).
- Quarterly: re-verify every URL in the source register; review unverified/bot-protected sources; review taxonomy exclusions against false matches; check X and GitHub pricing pages.
- Annually: review data retention and the SOP; refresh the DPSA year programme (December has no circulars).

## Credentials

Credentials live only in GitHub Actions secrets (or a POHF password manager). Never in spreadsheets, prompts, documents or the repository. Two POHF people should hold admin rights on the GitHub organisation and the X developer account.
