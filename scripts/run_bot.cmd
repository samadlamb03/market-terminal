@echo off
rem Daily trend bot check (Alpaca PAPER). Windows Task Scheduler runs this on weekdays at 5:30 pm.
cd /d "%~dp0.."
if not exist storage\bot mkdir storage\bot
echo ==== %date% %time% >> storage\bot\task.log
".venv\Scripts\python.exe" scripts\bot.py run >> storage\bot\task.log 2>&1
