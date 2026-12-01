@echo off
REM Fallback: run the full Friday cycle on a POHF Windows PC. Schedule with Task Scheduler (Fridays 06:00).
cd /d %~dp0\..
python -m observatory friday >> output\run_log.txt 2>&1
