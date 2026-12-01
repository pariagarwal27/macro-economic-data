@echo off
REM Registers daily consensus collection tasks in Windows Task Scheduler
REM Run this script once as Administrator

set SCRIPT_DIR=%~dp0..
cd /d "%SCRIPT_DIR%"

echo ===================================================
echo Registering Daily Investing.com Consensus Schedules
echo Working directory: %CD%
echo ===================================================

REM 1. Morning task (06:00 UTC / local morning): captures pre-release consensus forecasts
schtasks /create /tn "InvestingConsensus-Morning" /tr "cmd.exe /c cd /d \"%CD%\" && npm run consensus:daily -- --mode=forecast" /sc daily /st 06:00 /f /ru "%USERNAME%"

REM 2. Evening task (22:00 UTC / local evening): captures actual releases and revisions
schtasks /create /tn "InvestingConsensus-Evening" /tr "cmd.exe /c cd /d \"%CD%\" && npm run consensus:daily -- --mode=actuals" /sc daily /st 22:00 /f /ru "%USERNAME%"

echo.
echo Tasks registered successfully:
schtasks /query /tn "InvestingConsensus-Morning"
schtasks /query /tn "InvestingConsensus-Evening"
echo ===================================================
pause
