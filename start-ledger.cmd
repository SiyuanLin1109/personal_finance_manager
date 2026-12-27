@echo off
setlocal
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0start-ledger.ps1" %*
set "launcher_status=%errorlevel%"
if not "%launcher_status%"=="0" pause
exit /b %launcher_status%
