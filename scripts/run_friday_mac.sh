#!/bin/bash
# Fallback: run the full Friday cycle on a POHF Mac (e.g. if GitHub is unavailable).
# Schedule with launchd (see docs/02_SOP_Weekly_Operations_and_Verification.md) or run manually.
cd "$(dirname "$0")/.." || exit 1
python3 -m observatory friday >> output/run_log.txt 2>&1
